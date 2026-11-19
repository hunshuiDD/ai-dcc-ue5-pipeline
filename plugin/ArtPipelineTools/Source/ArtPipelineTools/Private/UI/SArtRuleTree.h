#pragma once

#include "CoreMinimal.h"
#include "Widgets/SCompoundWidget.h"
#include "Widgets/Views/STreeView.h"

class FArtRuleLibrary;
class ITableRow;
class STableViewBase;

struct FArtRuleTreeItem
{
    enum class EKind : uint8
    {
        Category,
        Folder,
        Group,
        Set,
        Rule
    };

    EKind Kind = EKind::Category;
    FText Label;
    /** Rule id, set id, group name or folder path, depending on Kind. */
    FString Id;
    bool bDimmed = false;
    TArray<TSharedPtr<FArtRuleTreeItem>> Children;
};

/** Left column of the audit tab: search box + folders / groups / sets tree. */
class SArtRuleTree : public SCompoundWidget
{
public:
    DECLARE_DELEGATE_OneParam(FOnItemSelected, TSharedPtr<FArtRuleTreeItem>);

    SLATE_BEGIN_ARGS(SArtRuleTree) {}
        SLATE_EVENT(FOnItemSelected, OnItemSelected)
    SLATE_END_ARGS()

    void Construct(const FArguments& InArgs);

    /** Rebuilds from the library (kept by reference; the owner outlives this widget's use of it). */
    void Refresh(const FArtRuleLibrary& InLibrary);
    /** Selects the first row for this rule without firing OnItemSelected. */
    void SelectRule(const FString& RuleId);

private:
    void Rebuild();
    void OnFilterChanged(const FText& Text);
    TSharedRef<ITableRow> OnGenerateRow(TSharedPtr<FArtRuleTreeItem> Item, const TSharedRef<STableViewBase>& Owner);
    void OnGetChildren(TSharedPtr<FArtRuleTreeItem> Item, TArray<TSharedPtr<FArtRuleTreeItem>>& OutChildren);
    void OnSelectionChanged(TSharedPtr<FArtRuleTreeItem> Item, ESelectInfo::Type SelectInfo);
    void ExpandAll(const TArray<TSharedPtr<FArtRuleTreeItem>>& Items, bool bRecursive);
    TSharedPtr<FArtRuleTreeItem> FindRule(const TArray<TSharedPtr<FArtRuleTreeItem>>& Items, const FString& RuleId) const;

    const FArtRuleLibrary* Library = nullptr;
    FString FilterText;
    TArray<TSharedPtr<FArtRuleTreeItem>> Roots;
    TSharedPtr<STreeView<TSharedPtr<FArtRuleTreeItem>>> TreeView;
    FOnItemSelected OnItemSelected;
};
