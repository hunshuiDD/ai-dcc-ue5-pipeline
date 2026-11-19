#pragma once
#include "CoreMinimal.h"
#include "Pipeline/ArtPipelineData.h"
#include "Pipeline/ArtPipelineImportRunner.h"
#include "Widgets/SCompoundWidget.h"
#include "Widgets/Views/SListView.h"

template<typename OptionType> class SComboBox;

class SArtPipelineTab : public SCompoundWidget
{
public:
    SLATE_BEGIN_ARGS(SArtPipelineTab) {} SLATE_END_ARGS()
    void Construct(const FArguments& InArgs);
    virtual ~SArtPipelineTab() override;
private:
    using FRowPtr = TSharedPtr<FArtPipelineRow>;
    FReply Refresh();
    FReply Plan();
    FReply Apply();
    void InvalidatePlan();
    void SelectAsset(TSharedPtr<FString> Item, ESelectInfo::Type);
    void SelectPair(TSharedPtr<FString> Item, ESelectInfo::Type);
    TSharedRef<SWidget> MakeTable(TArray<FRowPtr>* Rows, const TArray<FString>& Headers,
        TSharedPtr<SListView<FRowPtr>>& OutList);
    bool CanPlan() const;
    bool CanApply() const;

    FArtPipelineImportRunner Runner;
    FArtPipelineData Data;
    FString Asset, Pair, Token, Status, PlanJson, Confirmation;
    bool bRefreshing = false;
    bool bBusy = false;
    TSharedPtr<SComboBox<TSharedPtr<FString>>> AssetCombo, PairCombo;
    TSharedPtr<SListView<FRowPtr>> StageList, CheckList, RunList;
};
