#include "Audit/ArtCapabilities.h"

#include "Animation/MorphTarget.h"
#include "Animation/Skeleton.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/SkinnedAssetCommon.h"
#include "Engine/StaticMesh.h"
#include "Engine/Texture.h"
#include "PhysicsEngine/PhysicsAsset.h"
#include "Rendering/SkeletalMeshLODRenderData.h"
#include "Rendering/SkeletalMeshRenderData.h"
#include "UObject/UnrealType.h"

#define LOCTEXT_NAMESPACE "ArtCapabilities"

namespace
{
using FValuePtr = TSharedPtr<FJsonValue>;
using EOp = EArtCompareOp;

const TArray<EOp> NumberOps{EOp::Eq, EOp::Ne, EOp::Lt, EOp::Le, EOp::Gt, EOp::Ge, EOp::Between, EOp::In, EOp::NotIn, EOp::Exists};
const TArray<EOp> BoolOps{EOp::Eq, EOp::Ne, EOp::Exists};
const TArray<EOp> TextOps{EOp::Eq, EOp::Ne, EOp::In, EOp::NotIn, EOp::Wildcard, EOp::Exists};
const TArray<EOp> ListOps{EOp::ContainsAll, EOp::Eq, EOp::Exists};
const TArray<EOp> RefOps{EOp::Exists, EOp::Eq, EOp::Ne, EOp::Wildcard};
const TArray<FString> LodTargets{TEXT("LOD0"), TEXT("all_lods")};

FArtCapResult Ok(FValuePtr Value)
{
    return FArtCapResult{MoveTemp(Value), FString()};
}

FArtCapResult Fail(const FString& Error)
{
    return FArtCapResult{nullptr, Error};
}

FArtCapResult Number(double Value)
{
    return Ok(MakeShared<FJsonValueNumber>(Value));
}

FArtCapResult Bool(bool bValue)
{
    return Ok(MakeShared<FJsonValueBoolean>(bValue));
}

FArtCapResult ObjectPath(const UObject* Object)
{
    return Ok(Object ? FValuePtr(MakeShared<FJsonValueString>(Object->GetPathName())) : FValuePtr(MakeShared<FJsonValueNull>()));
}

/** LOD<n> -> n; INDEX_NONE otherwise. Callers only see LOD<n> (the engine expands all_lods). */
int32 ParseLod(const FString& Target)
{
    int32 Lod = 0;
    if (Target.StartsWith(TEXT("LOD")) && Target.Len() > 3 && Target.Mid(3).IsNumeric())
    {
        LexFromString(Lod, *Target.Mid(3));
        return Lod;
    }
    return INDEX_NONE;
}

EArtValueType PropertyValueType(const FProperty* Property)
{
    if (Property->IsA<FBoolProperty>())
    {
        return EArtValueType::Bool;
    }
    if (Property->IsA<FEnumProperty>() || (Property->IsA<FByteProperty>() && CastField<FByteProperty>(Property)->Enum))
    {
        return EArtValueType::Enum;
    }
    if (const FNumericProperty* Numeric = CastField<FNumericProperty>(Property))
    {
        return Numeric->IsFloatingPoint() ? EArtValueType::Float : EArtValueType::Int;
    }
    if (Property->IsA<FNameProperty>())
    {
        return EArtValueType::Name;
    }
    if (Property->IsA<FStrProperty>() || Property->IsA<FTextProperty>())
    {
        return EArtValueType::String;
    }
    return EArtValueType::ObjectRef;
}

bool IsSupportedProperty(const FProperty* Property)
{
    return Property->IsA<FBoolProperty>() || Property->IsA<FNumericProperty>() || Property->IsA<FEnumProperty>()
        || Property->IsA<FNameProperty>() || Property->IsA<FStrProperty>() || Property->IsA<FTextProperty>()
        || Property->IsA<FObjectPropertyBase>();
}

const TArray<EOp>& OpsFor(EArtValueType Type)
{
    switch (Type)
    {
    case EArtValueType::Bool:
        return BoolOps;
    case EArtValueType::Int:
    case EArtValueType::Float:
        return NumberOps;
    case EArtValueType::StringList:
        return ListOps;
    case EArtValueType::ObjectRef:
        return RefOps;
    default:
        return TextOps;
    }
}

FArtCapResult PropertyValue(const FProperty* Property, const void* Value)
{
    if (const FBoolProperty* BoolProperty = CastField<FBoolProperty>(Property))
    {
        return Bool(BoolProperty->GetPropertyValue(Value));
    }
    if (const FEnumProperty* EnumProperty = CastField<FEnumProperty>(Property))
    {
        const int64 Raw = EnumProperty->GetUnderlyingProperty()->GetSignedIntPropertyValue(Value);
        return Ok(MakeShared<FJsonValueString>(EnumProperty->GetEnum()->GetNameStringByValue(Raw)));
    }
    if (const FByteProperty* ByteProperty = CastField<FByteProperty>(Property); ByteProperty && ByteProperty->Enum)
    {
        // TEnumAsByte<...> such as Texture CompressionSettings: compared by enum item name (TC_Grayscale).
        return Ok(MakeShared<FJsonValueString>(ByteProperty->Enum->GetNameStringByValue(ByteProperty->GetPropertyValue(Value))));
    }
    if (const FNumericProperty* Numeric = CastField<FNumericProperty>(Property))
    {
        return Number(Numeric->IsFloatingPoint() ? Numeric->GetFloatingPointPropertyValue(Value)
                                                 : static_cast<double>(Numeric->GetSignedIntPropertyValue(Value)));
    }
    if (const FNameProperty* NameProperty = CastField<FNameProperty>(Property))
    {
        return Ok(MakeShared<FJsonValueString>(NameProperty->GetPropertyValue(Value).ToString()));
    }
    if (const FStrProperty* StrProperty = CastField<FStrProperty>(Property))
    {
        return Ok(MakeShared<FJsonValueString>(StrProperty->GetPropertyValue(Value)));
    }
    if (const FTextProperty* TextProperty = CastField<FTextProperty>(Property))
    {
        return Ok(MakeShared<FJsonValueString>(TextProperty->GetPropertyValue(Value).ToString()));
    }
    if (const FSoftObjectProperty* SoftProperty = CastField<FSoftObjectProperty>(Property))
    {
        const FSoftObjectPath Path = SoftProperty->GetPropertyValue(Value).ToSoftObjectPath();
        return Ok(Path.IsNull() ? FValuePtr(MakeShared<FJsonValueNull>()) : FValuePtr(MakeShared<FJsonValueString>(Path.ToString())));
    }
    if (const FObjectPropertyBase* ObjectProperty = CastField<FObjectPropertyBase>(Property))
    {
        return ObjectPath(ObjectProperty->GetObjectPropertyValue(Value));
    }
    if (const FArrayProperty* ArrayProperty = CastField<FArrayProperty>(Property))
    {
        FScriptArrayHelper Helper(ArrayProperty, Value);
        TArray<FValuePtr> Items;
        for (int32 Index = 0; Index < Helper.Num(); ++Index)
        {
            FArtCapResult Item = PropertyValue(ArrayProperty->Inner, Helper.GetRawPtr(Index));
            if (!Item.Error.IsEmpty())
            {
                return Item;
            }
            Items.Add(Item.Value);
        }
        return Ok(MakeShared<FJsonValueArray>(Items));
    }
    return Fail(FString::Printf(TEXT("property %s has unsupported type %s"), *Property->GetName(), *Property->GetCPPType()));
}

FArtCapabilityDesc Alias(const FString& Id, UClass* Class, const FString& Property, EArtValueType Type, const FText& Tooltip)
{
    FArtCapabilityDesc Desc;
    Desc.Id = Id;
    Desc.Class = Class;
    Desc.ValueType = Type;
    Desc.Ops = OpsFor(Type);
    Desc.Tooltip = Tooltip;
    Desc.Read = [Property](const FArtCapContext& Context)
    {
        return FArtCapabilityRegistry::ReadPropertyPath(Context.Object, Property);
    };
    return Desc;
}

FArtCapabilityDesc Special(const FString& Id, UClass* Class, EArtValueType Type, const FText& Tooltip,
                           TFunction<FArtCapResult(const FArtCapContext&)> Read)
{
    FArtCapabilityDesc Desc;
    Desc.Id = Id;
    Desc.Class = Class;
    Desc.ValueType = Type;
    Desc.Ops = OpsFor(Type);
    Desc.Tooltip = Tooltip;
    Desc.Read = MoveTemp(Read);
    return Desc;
}

/** Per-LOD capability: Read gets a valid LOD index, out-of-range LODs are reported as errors. */
template <typename TAsset>
FArtCapabilityDesc PerLod(const FString& Id, EArtValueType Type, const FText& Tooltip,
                          TFunction<int32(const TAsset&)> NumLods, TFunction<FArtCapResult(const TAsset&, int32)> Read)
{
    FArtCapabilityDesc Desc = Special(Id, TAsset::StaticClass(), Type, Tooltip,
        [NumLods, Read](const FArtCapContext& Context)
        {
            const TAsset* Asset = Cast<TAsset>(Context.Object);
            if (!Asset)
            {
                return Fail(TEXT("asset is not loaded"));
            }
            const int32 Lod = ParseLod(Context.Target);
            const int32 Count = NumLods(*Asset);
            if (Lod == INDEX_NONE || Lod >= Count)
            {
                return Fail(FString::Printf(TEXT("target %s is not a LOD of this asset (%d LODs)"), *Context.Target, Count));
            }
            return Read(*Asset, Lod);
        });
    Desc.Targets = LodTargets;
    Desc.NumLods = [NumLods](UObject* Object)
    {
        const TAsset* Asset = Cast<TAsset>(Object);
        return Asset ? NumLods(*Asset) : 0;
    };
    return Desc;
}

template <typename TAsset>
FArtCapabilityDesc Whole(const FString& Id, EArtValueType Type, const FText& Tooltip, TFunction<FArtCapResult(const TAsset&)> Read)
{
    return Special(Id, TAsset::StaticClass(), Type, Tooltip, [Read](const FArtCapContext& Context)
    {
        const TAsset* Asset = Cast<TAsset>(Context.Object);
        return Asset ? Read(*Asset) : Fail(TEXT("asset is not loaded"));
    });
}

UClass* FindClass(const FString& Path)
{
    return FSoftClassPath(Path).TryLoadClass<UObject>();
}

const FSkeletalMeshLODRenderData* SkeletalLod(const USkeletalMesh& Mesh, int32 Lod)
{
    const FSkeletalMeshRenderData* RenderData = Mesh.GetResourceForRendering();
    return RenderData && RenderData->LODRenderData.IsValidIndex(Lod) ? &RenderData->LODRenderData[Lod] : nullptr;
}

int32 SkeletalRenderLods(const USkeletalMesh& Mesh)
{
    const FSkeletalMeshRenderData* RenderData = Mesh.GetResourceForRendering();
    return RenderData ? RenderData->LODRenderData.Num() : 0;
}
}

const FArtCapabilityRegistry& FArtCapabilityRegistry::Get()
{
    static const FArtCapabilityRegistry Registry;
    return Registry;
}

void FArtCapabilityRegistry::Register(FArtCapabilityDesc Desc)
{
    check(Desc.Class && Desc.Read);
    Registered.Add(MoveTemp(Desc));
}

FArtCapabilityRegistry::FArtCapabilityRegistry()
{
    using EType = EArtValueType;
    UClass* Object = UObject::StaticClass();

    // --- Core: answered from FAssetData, no load ---
    FArtCapabilityDesc Directory = Special(TEXT("Core.AssetDirectory"), Object, EType::String,
        LOCTEXT("CoreDir", "资源所在目录（/Game/...），不加载"),
        [](const FArtCapContext& Context) { return Ok(MakeShared<FJsonValueString>(Context.Asset.PackagePath.ToString())); });
    FArtCapabilityDesc Name = Special(TEXT("Core.AssetName"), Object, EType::String,
        LOCTEXT("CoreName", "资源名，常用 wildcard，不加载"),
        [](const FArtCapContext& Context) { return Ok(MakeShared<FJsonValueString>(Context.Asset.AssetName.ToString())); });
    FArtCapabilityDesc ChildOf = Special(TEXT("Core.ClassIsChildOf"), Object, EType::Bool,
        LOCTEXT("CoreChildOf", "目标填类路径（/Script/Engine.Texture2D）；值 = 资源类是否为它或其子类"),
        [](const FArtCapContext& Context)
        {
            UClass* AssetClass = Context.Asset.GetClass(EResolveClass::Yes);
            UClass* Base = Context.Target.IsEmpty() ? nullptr : FindClass(Context.Target);
            if (!AssetClass || !Base)
            {
                return Fail(FString::Printf(TEXT("class %s not found"), AssetClass ? *Context.Target : *Context.Asset.AssetClassPath.ToString()));
            }
            return Bool(AssetClass->IsChildOf(Base));
        });
    FArtCapabilityDesc Implements = Special(TEXT("Core.ImplementsInterface"), Object, EType::Bool,
        LOCTEXT("CoreInterface", "目标填接口类路径；值 = 资源类是否实现该接口"),
        [](const FArtCapContext& Context)
        {
            UClass* AssetClass = Context.Asset.GetClass(EResolveClass::Yes);
            UClass* Interface = Context.Target.IsEmpty() ? nullptr : FindClass(Context.Target);
            if (!AssetClass || !Interface || !Interface->HasAnyClassFlags(CLASS_Interface))
            {
                return Fail(FString::Printf(TEXT("interface %s not found"), *Context.Target));
            }
            return Bool(AssetClass->ImplementsInterface(Interface));
        });
    // The class capabilities take any class path as target; the list only seeds the editor.
    ChildOf.Targets = {TEXT("/Script/Engine.Texture2D")};
    Implements.Targets = {TEXT("/Script/Engine.Interface_AssetUserData")};
    for (FArtCapabilityDesc* Desc : {&Directory, &Name, &ChildOf, &Implements})
    {
        Desc->bNeedsLoad = false;
        Register(MoveTemp(*Desc));
    }

    // --- Texture: reflected properties under friendly names (4.2) ---
    UClass* Texture = UTexture::StaticClass();
    Register(Alias(TEXT("Texture.CompressionSettings"), Texture, TEXT("CompressionSettings"), EType::Enum, LOCTEXT("TexCompression", "压缩设置，如 TC_Default / TC_Masks")));
    Register(Alias(TEXT("Texture.Filter"), Texture, TEXT("Filter"), EType::Enum, LOCTEXT("TexFilter", "过滤，如 TF_Default / TF_Nearest")));
    Register(Alias(TEXT("Texture.LODGroup"), Texture, TEXT("LODGroup"), EType::Enum, LOCTEXT("TexGroup", "贴图组，如 TEXTUREGROUP_Character")));
    Register(Alias(TEXT("Texture.MaximumTextureSizeSetting"), Texture, TEXT("MaxTextureSize"), EType::Int, LOCTEXT("TexMaxSize", "最大贴图尺寸设置（0 = 不限制）")));
    Register(Alias(TEXT("Texture.MipGenSettings"), Texture, TEXT("MipGenSettings"), EType::Enum, LOCTEXT("TexMip", "Mip 生成，如 TMGS_NoMipmaps")));
    Register(Alias(TEXT("Texture.NeverStream"), Texture, TEXT("NeverStream"), EType::Bool, LOCTEXT("TexNeverStream", "不流送（定义在 UStreamableRenderAsset）")));
    Register(Alias(TEXT("Texture.SRGB"), Texture, TEXT("SRGB"), EType::Bool, LOCTEXT("TexSRGB", "sRGB；数据贴图应为 false")));
    Register(Alias(TEXT("Texture.VirtualTextureStreaming"), Texture, TEXT("VirtualTextureStreaming"), EType::Bool, LOCTEXT("TexVT", "虚拟贴图流送")));
    FArtCapabilityDesc Dimensions = Whole<UTexture>(TEXT("Texture.SourceDimensions"), EType::Int2,
        LOCTEXT("TexDims", "源图尺寸：无目标 = [宽, 高]；目标 width / height / max_side（int）、pow2（bool）"),
        [](const UTexture& Asset)
        {
#if WITH_EDITORONLY_DATA
            if (!Asset.Source.IsValid())
            {
                return Fail(TEXT("texture has no source data"));
            }
            return Ok(MakeShared<FJsonValueArray>(TArray<FValuePtr>{
                MakeShared<FJsonValueNumber>(static_cast<double>(Asset.Source.GetSizeX())),
                MakeShared<FJsonValueNumber>(static_cast<double>(Asset.Source.GetSizeY()))}));
#else
            return Fail(TEXT("texture source needs editor data"));
#endif
        });
    // The target picks one component of [width, height].
    Dimensions.Targets = {TEXT("max_side"), TEXT("width"), TEXT("height"), TEXT("pow2")};
    Dimensions.Read = [Read = Dimensions.Read](const FArtCapContext& Context)
    {
        FArtCapResult Result = Read(Context);
        if (!Result.Error.IsEmpty() || Context.Target.IsEmpty())
        {
            return Result;
        }
        const TArray<FValuePtr>& Size = Result.Value->AsArray();
        const int64 Width = static_cast<int64>(Size[0]->AsNumber());
        const int64 Height = static_cast<int64>(Size[1]->AsNumber());
        if (Context.Target == TEXT("width"))
        {
            return Number(static_cast<double>(Width));
        }
        if (Context.Target == TEXT("height"))
        {
            return Number(static_cast<double>(Height));
        }
        if (Context.Target == TEXT("max_side"))
        {
            return Number(static_cast<double>(FMath::Max(Width, Height)));
        }
        if (Context.Target == TEXT("pow2"))
        {
            return Bool(FMath::IsPowerOfTwo(Width) && FMath::IsPowerOfTwo(Height));
        }
        return Fail(FString::Printf(TEXT("unknown target %s"), *Context.Target));
    };
    Register(MoveTemp(Dimensions));

    // --- StaticMesh ---
    const auto StaticLods = [](const UStaticMesh& Mesh) { return Mesh.GetNumSourceModels(); };
    Register(PerLod<UStaticMesh>(TEXT("StaticMesh.Triangles"), EType::Int, LOCTEXT("SmTris", "三角面数（渲染数据）"), StaticLods,
        [](const UStaticMesh& Mesh, int32 Lod) { return Number(Mesh.GetNumTriangles(Lod)); }));
    Register(PerLod<UStaticMesh>(TEXT("StaticMesh.UVChannels"), EType::Int, LOCTEXT("SmUV", "UV 通道数"), StaticLods,
        [](const UStaticMesh& Mesh, int32 Lod) { return Number(Mesh.GetNumUVChannels(Lod)); }));
    Register(PerLod<UStaticMesh>(TEXT("StaticMesh.RecomputeNormals"), EType::Bool, LOCTEXT("SmNormals", "构建设置：重算法线"), StaticLods,
        [](const UStaticMesh& Mesh, int32 Lod) { return Bool(Mesh.GetSourceModel(Lod).BuildSettings.bRecomputeNormals); }));
    Register(PerLod<UStaticMesh>(TEXT("StaticMesh.RecomputeTangents"), EType::Bool, LOCTEXT("SmTangents", "构建设置：重算切线"), StaticLods,
        [](const UStaticMesh& Mesh, int32 Lod) { return Bool(Mesh.GetSourceModel(Lod).BuildSettings.bRecomputeTangents); }));
    Register(Whole<UStaticMesh>(TEXT("StaticMesh.MaterialSlots"), EType::Int, LOCTEXT("SmSlots", "材质槽数"),
        [](const UStaticMesh& Mesh) { return Number(Mesh.GetStaticMaterials().Num()); }));
    Register(Whole<UStaticMesh>(TEXT("StaticMesh.LODCount"), EType::Int, LOCTEXT("SmLods", "LOD 数（源模型）"),
        [](const UStaticMesh& Mesh) { return Number(Mesh.GetNumSourceModels()); }));

    // --- SkeletalMesh ---
    const auto RenderLods = [](const USkeletalMesh& Mesh) { return SkeletalRenderLods(Mesh); };
    const auto InfoLods = [](const USkeletalMesh& Mesh) { return Mesh.GetLODNum(); };
    Register(PerLod<USkeletalMesh>(TEXT("SkeletalMesh.Triangles"), EType::Int, LOCTEXT("SkTris", "三角面数（渲染数据）"), RenderLods,
        [](const USkeletalMesh& Mesh, int32 Lod) { return Number(SkeletalLod(Mesh, Lod)->GetTotalFaces()); }));
    Register(PerLod<USkeletalMesh>(TEXT("SkeletalMesh.UVChannels"), EType::Int, LOCTEXT("SkUV", "UV 通道数（渲染数据）"), RenderLods,
        [](const USkeletalMesh& Mesh, int32 Lod) { return Number(SkeletalLod(Mesh, Lod)->GetNumTexCoords()); }));
    Register(PerLod<USkeletalMesh>(TEXT("SkeletalMesh.MaxBoneInfluences"), EType::Int,
        LOCTEXT("SkInfluence", "实际最大骨骼影响数（渲染数据 SkinWeightVertexBuffer）"), RenderLods,
        [](const USkeletalMesh& Mesh, int32 Lod) { return Number(SkeletalLod(Mesh, Lod)->SkinWeightVertexBuffer.GetMaxBoneInfluences()); }));
    Register(PerLod<USkeletalMesh>(TEXT("SkeletalMesh.BoneInfluenceLimit"), EType::Int,
        LOCTEXT("SkInfluenceLimit", "构建设置的骨骼影响上限（0 = 用项目默认）"), InfoLods,
        [](const USkeletalMesh& Mesh, int32 Lod) { return Number(Mesh.GetLODInfo(Lod)->BuildSettings.BoneInfluenceLimit); }));
    Register(PerLod<USkeletalMesh>(TEXT("SkeletalMesh.RecomputeNormals"), EType::Bool, LOCTEXT("SkNormals", "构建设置：重算法线"), InfoLods,
        [](const USkeletalMesh& Mesh, int32 Lod) { return Bool(Mesh.GetLODInfo(Lod)->BuildSettings.bRecomputeNormals); }));
    Register(PerLod<USkeletalMesh>(TEXT("SkeletalMesh.RecomputeTangents"), EType::Bool, LOCTEXT("SkTangents", "构建设置：重算切线"), InfoLods,
        [](const USkeletalMesh& Mesh, int32 Lod) { return Bool(Mesh.GetLODInfo(Lod)->BuildSettings.bRecomputeTangents); }));
    Register(Whole<USkeletalMesh>(TEXT("SkeletalMesh.MaterialSlots"), EType::Int, LOCTEXT("SkSlots", "材质槽数"),
        [](const USkeletalMesh& Mesh) { return Number(Mesh.GetMaterials().Num()); }));
    Register(Whole<USkeletalMesh>(TEXT("SkeletalMesh.Bones"), EType::Int, LOCTEXT("SkBones", "参考骨架骨骼数"),
        [](const USkeletalMesh& Mesh) { return Number(Mesh.GetRefSkeleton().GetNum()); }));
    Register(Whole<USkeletalMesh>(TEXT("SkeletalMesh.MorphTargets"), EType::Int, LOCTEXT("SkMorphs", "Morph Target 数"),
        [](const USkeletalMesh& Mesh) { return Number(Mesh.GetMorphTargets().Num()); }));
    Register(Whole<USkeletalMesh>(TEXT("SkeletalMesh.MorphTargetNames"), EType::StringList, LOCTEXT("SkMorphNames", "Morph Target 名称列表（contains_all）"),
        [](const USkeletalMesh& Mesh)
        {
            TArray<FValuePtr> Names;
            for (const UMorphTarget* Morph : Mesh.GetMorphTargets())
            {
                if (Morph)
                {
                    Names.Add(MakeShared<FJsonValueString>(Morph->GetName()));
                }
            }
            return Ok(MakeShared<FJsonValueArray>(Names));
        }));
    Register(Whole<USkeletalMesh>(TEXT("SkeletalMesh.Skeleton"), EType::ObjectRef, LOCTEXT("SkSkeleton", "骨架引用（exists）"),
        [](const USkeletalMesh& Mesh) { return ObjectPath(Mesh.GetSkeleton()); }));
    Register(Whole<USkeletalMesh>(TEXT("SkeletalMesh.PhysicsAsset"), EType::ObjectRef, LOCTEXT("SkPhysics", "物理资产引用（exists）"),
        [](const USkeletalMesh& Mesh) { return ObjectPath(Mesh.GetPhysicsAsset()); }));
}

const FArtCapabilityDesc* FArtCapabilityRegistry::Find(const FString& Id) const
{
    return Registered.FindByPredicate([&Id](const FArtCapabilityDesc& Desc) { return Desc.Id == Id; });
}

TArray<FArtCapabilityDesc> FArtCapabilityRegistry::ForClass(const UClass* Class) const
{
    TArray<FArtCapabilityDesc> Out;
    if (!Class)
    {
        return Out;
    }
    for (const FArtCapabilityDesc& Desc : Registered)
    {
        if (Class->IsChildOf(Desc.Class))
        {
            Out.Add(Desc);
        }
    }
    for (TFieldIterator<FProperty> It(Class); It; ++It)
    {
        const FProperty* Property = *It;
        if (!Property->HasAnyPropertyFlags(CPF_Edit) || Property->HasAnyPropertyFlags(CPF_Deprecated) || !IsSupportedProperty(Property))
        {
            continue;
        }
        FArtCapabilityDesc Desc;
        Desc.Id = TEXT("Prop.") + Property->GetName();
        Desc.Class = Property->GetOwnerClass();
        Desc.ValueType = PropertyValueType(Property);
        Desc.Ops = OpsFor(Desc.ValueType);
        Desc.Tooltip = Property->GetToolTipText();
        Out.Add(MoveTemp(Desc));
    }
    return Out;
}

FArtCapResult FArtCapabilityRegistry::ReadPropertyPath(const UObject* Object, const FString& Path)
{
    if (!Object)
    {
        return Fail(TEXT("asset is not loaded"));
    }
    TArray<FString> Parts;
    Path.ParseIntoArray(Parts, TEXT("."));
    if (Parts.IsEmpty())
    {
        return Fail(TEXT("empty property path"));
    }

    const UStruct* Struct = Object->GetClass();
    const void* Container = Object;
    for (int32 Index = 0; Index < Parts.Num(); ++Index)
    {
        FString Part = Parts[Index];
        int32 Element = INDEX_NONE;
        int32 Bracket = INDEX_NONE;
        if (Part.FindChar(TEXT('['), Bracket))
        {
            if (!Part.EndsWith(TEXT("]")) || !Part.Mid(Bracket + 1, Part.Len() - Bracket - 2).IsNumeric())
            {
                return Fail(FString::Printf(TEXT("bad index in %s"), *Part));
            }
            LexFromString(Element, *Part.Mid(Bracket + 1, Part.Len() - Bracket - 2));
            Part.LeftInline(Bracket);
        }

        const FProperty* Property = FindFProperty<FProperty>(Struct, *Part);
        if (!Property || Property->HasAnyPropertyFlags(CPF_Deprecated))
        {
            return Fail(FString::Printf(TEXT("%s has no property %s"), *Struct->GetName(), *Part));
        }
        const void* Value = Property->ContainerPtrToValuePtr<void>(Container);
        if (Element != INDEX_NONE)
        {
            const FArrayProperty* ArrayProperty = CastField<FArrayProperty>(Property);
            if (!ArrayProperty)
            {
                return Fail(FString::Printf(TEXT("%s is not an array"), *Part));
            }
            FScriptArrayHelper Helper(ArrayProperty, Value);
            if (!Helper.IsValidIndex(Element))
            {
                // A missing element is a missing value: `exists` can test it.
                return Ok(MakeShared<FJsonValueNull>());
            }
            Value = Helper.GetRawPtr(Element);
            Property = ArrayProperty->Inner;
        }

        if (Index == Parts.Num() - 1)
        {
            return PropertyValue(Property, Value);
        }
        const FStructProperty* StructProperty = CastField<FStructProperty>(Property);
        if (!StructProperty)
        {
            return Fail(FString::Printf(TEXT("%s is not a struct"), *Part));
        }
        Struct = StructProperty->Struct;
        Container = Value;
    }
    return Fail(TEXT("unreachable"));
}

#undef LOCTEXT_NAMESPACE
