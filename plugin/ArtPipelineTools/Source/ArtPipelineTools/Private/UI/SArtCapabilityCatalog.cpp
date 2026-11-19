#include "UI/SArtCapabilityCatalog.h"

#include "AssetDefinitionRegistry.h"
#include "Rules/ArtRuleJson.h"
#include "Styling/AppStyle.h"
#include "UObject/UObjectIterator.h"
#include "Widgets/Input/SCheckBox.h"
#include "Widgets/Input/SSearchBox.h"
#include "Widgets/Layout/SSplitter.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/Text/STextBlock.h"
#include "Widgets/Views/STableRow.h"

#define LOCTEXT_NAMESPACE "SArtCapabilityCatalog"

namespace
{
const TCHAR* ValueTypeName(EArtValueType Type)
{
    switch (Type)
    {
    case EArtValueType::Bool:
        return TEXT("bool");
    case EArtValueType::Int:
        return TEXT("int");
    case EArtValueType::Float:
        return TEXT("float");
    case EArtValueType::Enum:
        return TEXT("enum");
    case EArtValueType::String:
        return TEXT("string");
    case EArtValueType::Name:
        return TEXT("name");
    case EArtValueType::Int2:
        return TEXT("int2");
    case EArtValueType::StringList:
        return TEXT("string_list");
    default:
        return TEXT("object");
    }
}
}

void SArtCapabilityCatalog::Construct(const FArguments& InArgs)
{
    OnCapabilityChosen = InArgs._OnCapabilityChosen;
    const UAssetDefinitionRegistry* Definitions = UAssetDefinitionRegistry::Get();
    for (TObjectIterator<UClass> It; It; ++It)
    {
        UClass* Class = *It;
        const FString Name = Class->GetName();
        if (Class->HasAnyClassFlags(CLASS_Abstract | CLASS_Deprecated | CLASS_NewerVersionExists)
            || Name.StartsWith(TEXT("SKEL_")) || Name.StartsWith(TEXT("REINST_")))
        {
            continue;
        }
        FClassItem Item;
        Item.Class = Class;
        Item.Name = Name;
        Item.Path = Class->GetPathName();
        Item.bAsset = Definitions && Definitions->GetAssetDefinitionForClass(Class);
        AllClasses.Add(MakeShared<FClassItem>(MoveTemp(Item)));
    }
    AllClasses.Sort([](const FClassPtr& A, const FClassPtr& B) { return A->Name < B->Name; });

    ChildSlot
    [
        SNew(SSplitter)
        .Orientation(Orient_Vertical)
        + SSplitter::Slot()
        .Value(0.45f)
        [
            SNew(SVerticalBox)
            + SVerticalBox::Slot()
            .AutoHeight()
            [
                SNew(SHorizontalBox)
                + SHorizontalBox::Slot()
                .FillWidth(1.0f)
                [
                    SNew(SSearchBox)
                    .HintText(LOCTEXT("SearchClass", "搜索资源类（类名或路径）"))
                    .OnTextChanged_Lambda([this](const FText& Text)
                    {
                        FilterText = Text.ToString();
                        RebuildClasses();
                    })
                ]
                + SHorizontalBox::Slot()
                .AutoWidth()
                .VAlign(VAlign_Center)
                .Padding(4.0f, 0.0f)
                [
                    SNew(SCheckBox)
                    .ToolTipText(LOCTEXT("ShowAllTip", "默认只列有资产定义的类"))
                    .IsChecked_Lambda([this] { return bShowAll ? ECheckBoxState::Checked : ECheckBoxState::Unchecked; })
                    .OnCheckStateChanged_Lambda([this](ECheckBoxState State)
                    {
                        bShowAll = State == ECheckBoxState::Checked;
                        RebuildClasses();
                    })
                    [
                        SNew(STextBlock).Text(LOCTEXT("ShowAll", "全部类"))
                    ]
                ]
            ]
            + SVerticalBox::Slot()
            .FillHeight(1.0f)
            [
                SAssignNew(ClassList, SListView<FClassPtr>)
                .ListItemsSource(&ShownClasses)
                .SelectionMode(ESelectionMode::Single)
                .OnGenerateRow(this, &SArtCapabilityCatalog::OnGenerateClassRow)
                .OnSelectionChanged_Lambda([this](FClassPtr Item, ESelectInfo::Type)
                {
                    if (Item.IsValid())
                    {
                        ShowCapabilities(Item->Class.Get());
                    }
                })
            ]
        ]
        + SSplitter::Slot()
        .Value(0.55f)
        [
            SAssignNew(CapList, SListView<FCapPtr>)
            .ListItemsSource(&Capabilities)
            .SelectionMode(ESelectionMode::Single)
            .OnGenerateRow(this, &SArtCapabilityCatalog::OnGenerateCapRow)
            .OnMouseButtonDoubleClick_Lambda([this](FCapPtr Item)
            {
                if (Item.IsValid() && !Item->Id.IsEmpty())
                {
                    OnCapabilityChosen.ExecuteIfBound(*Item);
                }
            })
        ]
    ];
    RebuildClasses();
}

void SArtCapabilityCatalog::SetClass(UClass* Class)
{
    if (!Class || Class == CurrentClass.Get())
    {
        return;
    }
    ShowCapabilities(Class);
    const FClassPtr* Found = ShownClasses.FindByPredicate([Class](const FClassPtr& Item) { return Item->Class.Get() == Class; });
    if (Found)
    {
        ClassList->SetSelection(*Found, ESelectInfo::Direct);
        ClassList->RequestScrollIntoView(*Found);
    }
    else
    {
        ClassList->ClearSelection();
    }
}

void SArtCapabilityCatalog::RebuildClasses()
{
    ShownClasses.Reset();
    for (const FClassPtr& Item : AllClasses)
    {
        if ((bShowAll || Item->bAsset) && Item->Class.IsValid()
            && (FilterText.IsEmpty() || Item->Name.Contains(FilterText) || Item->Path.Contains(FilterText)))
        {
            ShownClasses.Add(Item);
        }
    }
    ClassList->RequestListRefresh();
}

void SArtCapabilityCatalog::ShowCapabilities(UClass* Class)
{
    CurrentClass = Class;
    Capabilities.Reset();
    bool bHeader = false;
    for (FArtCapabilityDesc& Desc : FArtCapabilityRegistry::Get().ForClass(Class))
    {
        if (!bHeader && FArtCapabilityRegistry::IsPropertyCapability(Desc.Id))
        {
            Capabilities.Add(MakeShared<FArtCapabilityDesc>());
            bHeader = true;
        }
        Capabilities.Add(MakeShared<FArtCapabilityDesc>(MoveTemp(Desc)));
    }
    CapList->RequestListRefresh();
}

TSharedRef<ITableRow> SArtCapabilityCatalog::OnGenerateClassRow(FClassPtr Item, const TSharedRef<STableViewBase>& Owner)
{
    return SNew(STableRow<FClassPtr>, Owner)
        .ToolTipText(FText::FromString(Item->Path))
        [
            SNew(STextBlock)
            .Text(FText::FromString(Item->Name))
            .ColorAndOpacity(Item->bAsset ? FSlateColor::UseForeground() : FSlateColor::UseSubduedForeground())
        ];
}

TSharedRef<ITableRow> SArtCapabilityCatalog::OnGenerateCapRow(FCapPtr Item, const TSharedRef<STableViewBase>& Owner)
{
    if (Item->Id.IsEmpty())
    {
        return SNew(STableRow<FCapPtr>, Owner)
            .ShowSelection(false)
            [
                SNew(STextBlock)
                .Text(LOCTEXT("PropHeader", "── 属性（反射 Prop.*）──"))
                .ColorAndOpacity(FSlateColor::UseSubduedForeground())
            ];
    }
    TArray<FString> Ops;
    for (EArtCompareOp Op : Item->Ops)
    {
        Ops.Add(ArtRuleJson::OpToken(Op));
    }
    const FText Tooltip = FText::Format(LOCTEXT("CapTip", "{0}\n比较：{1}\n目标：{2}\n{3}\n双击 = 往当前规则加一个检查项"),
                                        Item->Tooltip, FText::FromString(FString::Join(Ops, TEXT(" "))),
                                        FText::FromString(Item->Targets.IsEmpty() ? TEXT("无") : FString::Join(Item->Targets, TEXT(" / "))),
                                        Item->bNeedsLoad ? LOCTEXT("NeedsLoad", "需要加载资源") : LOCTEXT("NoLoad", "只读注册表，不加载"));
    return SNew(STableRow<FCapPtr>, Owner)
        .ToolTipText(Tooltip)
        [
            SNew(SHorizontalBox)
            + SHorizontalBox::Slot()
            .FillWidth(1.0f)
            [
                SNew(STextBlock).Text(FText::FromString(Item->Id))
            ]
            + SHorizontalBox::Slot()
            .AutoWidth()
            .Padding(6.0f, 0.0f, 0.0f, 0.0f)
            [
                SNew(STextBlock)
                .Text(FText::FromString(ValueTypeName(Item->ValueType)))
                .ColorAndOpacity(FSlateColor::UseSubduedForeground())
            ]
        ];
}

#undef LOCTEXT_NAMESPACE
