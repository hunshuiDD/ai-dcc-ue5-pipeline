#pragma once

#include "Audit/ArtAuditEngine.h"
#include "CoreMinimal.h"
#include "Widgets/SCompoundWidget.h"
#include "Widgets/Views/SListView.h"

class ITableRow;
class STableViewBase;

/** Bottom of the audit tab (docs/UE_EDITOR_PANEL_SPEC.md 5.1): result table, filter, waived toggle, export. */
class SArtAuditResults : public SCompoundWidget
{
public:
    struct FRow
    {
        /** Index into the result's Issues; INDEX_NONE for a preview (match-only) row. */
        int32 Issue = INDEX_NONE;
        FString AssetPath;
        TArray<FString> Columns;
        bool bWaived = false;
    };
    using FRowPtr = TSharedPtr<FRow>;

    DECLARE_DELEGATE_OneParam(FOnAddWaiver, const FArtAuditIssue&);
    DECLARE_DELEGATE_TwoParams(FOnExport, bool /*bText*/, bool /*bIncludeWaived*/);

    SLATE_BEGIN_ARGS(SArtAuditResults) {}
        SLATE_EVENT(FOnAddWaiver, OnAddWaiver)
        SLATE_EVENT(FOnExport, OnExport)
    SLATE_END_ARGS()

    void Construct(const FArguments& InArgs);

    /** bPreview: Result.Matched is listed instead of issues, and export is off. */
    void SetResult(TSharedPtr<const FArtAuditResult> InResult, bool bInPreview);

private:
    void RebuildRows();
    TSharedRef<ITableRow> OnGenerateRow(FRowPtr Item, const TSharedRef<STableViewBase>& Owner);
    TSharedPtr<SWidget> OnContextMenu();
    void SyncToAsset(const FString& AssetPath) const;
    FText GetSummaryText() const;
    bool CanExport() const { return Result.IsValid() && !bPreview; }

    TSharedPtr<const FArtAuditResult> Result;
    bool bPreview = false;
    bool bIncludeWaived = false;
    FString FilterText;
    TArray<FRowPtr> Rows;
    TSharedPtr<SListView<FRowPtr>> List;
    FOnAddWaiver OnAddWaiver;
    FOnExport OnExport;
};
