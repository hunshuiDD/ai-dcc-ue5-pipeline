#pragma once

#include "CoreMinimal.h"
#include "Import/ArtImportCheck.h"
#include "Widgets/SCompoundWidget.h"
#include "Widgets/Views/SListView.h"

template<typename OptionType> class SComboBox;

/** Working copy: edits take effect only after Save. */
class SArtImportCheckTab : public SCompoundWidget
{
public:
    SLATE_BEGIN_ARGS(SArtImportCheckTab) {}
    SLATE_END_ARGS()
    void Construct(const FArguments& InArgs);

private:
    void Reload();
    void AddRule(const FString& RuleId);
    TSharedRef<ITableRow> MakeRow(TSharedPtr<FArtImportEntry> Entry, const TSharedRef<STableViewBase>& Owner);
    FReply Save();
    FText ErrorText() const;

    FArtRuleLibrary Library;
    FArtImportSettings Working;
    TArray<TSharedPtr<FArtImportEntry>> Rows;
    TArray<TSharedPtr<FString>> Groups, RuleOptions, ActionOptions;
    TSharedPtr<SListView<TSharedPtr<FArtImportEntry>>> List;
    TSharedPtr<SComboBox<TSharedPtr<FString>>> GroupCombo, RuleCombo;
    TSharedPtr<FString> SelectedGroup, SelectedRule;
    TArray<FString> Errors;
    FText Status;
};
