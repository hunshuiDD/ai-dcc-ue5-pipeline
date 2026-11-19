#pragma once

#include "Audit/ArtCapabilities.h"
#include "CoreMinimal.h"
#include "Widgets/SCompoundWidget.h"
#include "Widgets/Views/SListView.h"

class ITableRow;
class STableViewBase;

/** Right column of the audit tab (docs/UE_EDITOR_PANEL_SPEC.md 4.4): class list + capabilities of the chosen class. */
class SArtCapabilityCatalog : public SCompoundWidget
{
public:
    DECLARE_DELEGATE_OneParam(FOnCapabilityChosen, const FArtCapabilityDesc&);

    SLATE_BEGIN_ARGS(SArtCapabilityCatalog) {}
        /** Double-click on a capability. */
        SLATE_EVENT(FOnCapabilityChosen, OnCapabilityChosen)
    SLATE_END_ARGS()

    void Construct(const FArguments& InArgs);

    /** Shows this class's capabilities (the edited rule's asset class) and selects it in the list when shown. */
    void SetClass(UClass* Class);

private:
    struct FClassItem
    {
        TWeakObjectPtr<UClass> Class;
        FString Name;
        FString Path;
        bool bAsset = false;
    };
    using FClassPtr = TSharedPtr<FClassItem>;
    /** Id empty = the "属性" header row. */
    using FCapPtr = TSharedPtr<FArtCapabilityDesc>;

    void RebuildClasses();
    void ShowCapabilities(UClass* Class);
    TSharedRef<ITableRow> OnGenerateClassRow(FClassPtr Item, const TSharedRef<STableViewBase>& Owner);
    TSharedRef<ITableRow> OnGenerateCapRow(FCapPtr Item, const TSharedRef<STableViewBase>& Owner);

    TArray<FClassPtr> AllClasses;
    TArray<FClassPtr> ShownClasses;
    TArray<FCapPtr> Capabilities;
    TSharedPtr<SListView<FClassPtr>> ClassList;
    TSharedPtr<SListView<FCapPtr>> CapList;
    TWeakObjectPtr<UClass> CurrentClass;
    FString FilterText;
    bool bShowAll = false;
    FOnCapabilityChosen OnCapabilityChosen;
};
