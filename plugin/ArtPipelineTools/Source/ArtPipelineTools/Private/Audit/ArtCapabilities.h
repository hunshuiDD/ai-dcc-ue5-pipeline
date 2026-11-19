#pragma once

#include "AssetRegistry/AssetData.h"
#include "CoreMinimal.h"
#include "Dom/JsonValue.h"
#include "Rules/ArtRuleTypes.h"

/** Value kinds a capability reports (docs/UE_EDITOR_PANEL_SPEC.md 3.4); values travel as JSON for ArtRuleJson::Compare. */
enum class EArtValueType : uint8
{
    Bool,
    Int,
    Float,
    Enum,
    String,
    Name,
    Int2,
    StringList,
    ObjectRef
};

struct FArtCapContext
{
    const FAssetData& Asset;
    /** Null for capabilities with bNeedsLoad = false. */
    UObject* Object = nullptr;
    /** Already resolved: LOD targets arrive as LOD<n>, never all_lods. */
    FString Target;
};

struct FArtCapResult
{
    /** Null (or a JSON null) = the value does not exist, which only `exists` can test. */
    TSharedPtr<FJsonValue> Value;
    /** Non-empty = the value could not be read; reported as an issue, never treated as a pass. */
    FString Error;
};

struct FArtCapabilityDesc
{
    FString Id;
    /** Most basic class the capability applies to; subclasses inherit it. */
    UClass* Class = nullptr;
    EArtValueType ValueType = EArtValueType::Int;
    TArray<EArtCompareOp> Ops;
    /** Allowed targets; empty = none. LOD capabilities list LOD0 and all_lods. */
    TArray<FString> Targets;
    bool bNeedsLoad = true;
    FText Tooltip;
    TFunction<FArtCapResult(const FArtCapContext&)> Read;
    /** Set for LOD capabilities: all_lods (and an empty target) expand over this many LODs. */
    TFunction<int32(UObject*)> NumLods;
};

/**
 * Registered capabilities (docs/UE_EDITOR_PANEL_SPEC.md 4.3) plus reflection capabilities
 * `Prop.<path>` (4.2) for any class. Game thread only.
 */
class FArtCapabilityRegistry
{
public:
    static const FArtCapabilityRegistry& Get();

    /** Registered capability by id; null for reflection ids (Prop.<path>), which ReadPropertyPath answers. */
    const FArtCapabilityDesc* Find(const FString& Id) const;
    static bool IsPropertyCapability(const FString& Id) { return Id.StartsWith(TEXT("Prop.")); }
    /** Registered capabilities that apply to Class, then its editable reflected properties. */
    TArray<FArtCapabilityDesc> ForClass(const UClass* Class) const;

    /** Reads a reflected property path: struct members with '.', array elements with [i]. */
    static FArtCapResult ReadPropertyPath(const UObject* Object, const FString& Path);

private:
    FArtCapabilityRegistry();
    void Register(FArtCapabilityDesc Desc);

    TArray<FArtCapabilityDesc> Registered;
};
