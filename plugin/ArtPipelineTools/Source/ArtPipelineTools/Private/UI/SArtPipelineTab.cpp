#include "UI/SArtPipelineTab.h"
#include "Misc/MessageDialog.h"
#include "Widgets/Input/SButton.h"
#include "Widgets/Input/SComboBox.h"
#include "Widgets/Input/SMultiLineEditableTextBox.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/Layout/SExpandableArea.h"
#include "Widgets/Layout/SScrollBox.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/Text/STextBlock.h"
#include "Widgets/Views/SHeaderRow.h"
#include "Widgets/Views/STableRow.h"

namespace
{
class SArtPipelineRow : public SMultiColumnTableRow<TSharedPtr<FArtPipelineRow>>
{
public:
    SLATE_BEGIN_ARGS(SArtPipelineRow) {} SLATE_ARGUMENT(TSharedPtr<FArtPipelineRow>, Item) SLATE_END_ARGS()
    void Construct(const FArguments& Args, const TSharedRef<STableViewBase>& Owner)
    {
        Item = Args._Item;
        SMultiColumnTableRow::Construct(FSuperRowType::FArguments().Padding(3), Owner);
    }
    virtual TSharedRef<SWidget> GenerateWidgetForColumn(const FName& Column) override
    {
        const int32 Index = FCString::Atoi(*Column.ToString());
        const FString Value = Item->Cells.IsValidIndex(Index) ? Item->Cells[Index] : TEXT("—");
        return SNew(STextBlock).Text(FText::FromString(Value)).ToolTipText(FText::FromString(Value))
            .ColorAndOpacity(Item->bError ? FSlateColor(FLinearColor(1.f, .25f, .2f)) : FSlateColor::UseForeground());
    }
private:
    TSharedPtr<FArtPipelineRow> Item;
};

TSharedRef<SWidget> OptionWidget(TSharedPtr<FString> Value)
{
    return SNew(STextBlock).Text(FText::FromString(Value ? *Value : TEXT("—")));
}
}

SArtPipelineTab::~SArtPipelineTab()
{
    Runner.Invalidate();
}

void SArtPipelineTab::Construct(const FArguments& InArgs)
{
    ChildSlot
    [
        SNew(SScrollBox)
        + SScrollBox::Slot()
        [
            SNew(SVerticalBox)
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [
                SNew(STextBlock).Text(FText::FromString(TEXT("路径配置：Editor Preferences > Plugins > Art Pipeline（RepoRoot / PipelineOutputsRoot）")))
            ]
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [
                SNew(SHorizontalBox)
                + SHorizontalBox::Slot().AutoWidth().Padding(2)
                [SNew(SButton).Text(FText::FromString(TEXT("只读刷新"))).OnClicked(this, &SArtPipelineTab::Refresh)
                    .IsEnabled_Lambda([this]() { return !bBusy && Runner.IsAvailable(); })]
                + SHorizontalBox::Slot().FillWidth(1).Padding(2)
                [SAssignNew(AssetCombo, SComboBox<TSharedPtr<FString>>).OptionsSource(&Data.Assets)
                    .OnGenerateWidget_Static(&OptionWidget).OnSelectionChanged(this, &SArtPipelineTab::SelectAsset)
                    [SNew(STextBlock).Text_Lambda([this]() { return FText::FromString(Asset.IsEmpty() ? TEXT("选择资产") : Asset); })]]
            ]
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [SNew(STextBlock).Text_Lambda([this]() { return FText::FromString(Data.Notice); }).AutoWrapText(true)]
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [SNew(SBox).HeightOverride(300)[MakeTable(&Data.Stages,
                {TEXT("阶段"), TEXT("名称"), TEXT("自动关卡"), TEXT("需签字"), TEXT("签字"), TEXT("已用轮数"), TEXT("轮数上限"), TEXT("阻塞项")}, StageList)]]
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [SNew(STextBlock).Text(FText::FromString(TEXT("DCC 检查（失败详情也见阶段阻塞项）")))]
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [SNew(SBox).HeightOverride(170)[MakeTable(&Data.Checks,
                {TEXT("检查"), TEXT("ok"), TEXT("topo_hash"), TEXT("issues")}, CheckList)]]
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [SNew(STextBlock).Text(FText::FromString(TEXT("最近调用（末尾 200 行）")))]
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [SNew(SBox).HeightOverride(220)[MakeTable(&Data.Runs,
                {TEXT("ts"), TEXT("tool"), TEXT("class"), TEXT("stage"), TEXT("ok"), TEXT("duration_s"), TEXT("agent")}, RunList)]]
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [
                SNew(SHorizontalBox)
                + SHorizontalBox::Slot().FillWidth(1).Padding(2)
                [SAssignNew(PairCombo, SComboBox<TSharedPtr<FString>>).OptionsSource(&Data.Pairs)
                    .OnGenerateWidget_Static(&OptionWidget).OnSelectionChanged(this, &SArtPipelineTab::SelectPair)
                    [SNew(STextBlock).Text_Lambda([this]() { return FText::FromString(Pair.IsEmpty() ? TEXT("选择 FBX pair 目录") : Pair); })]]
                + SHorizontalBox::Slot().AutoWidth().Padding(2)
                [SNew(SButton).Text(FText::FromString(TEXT("生成计划（dry-run）"))).OnClicked(this, &SArtPipelineTab::Plan).IsEnabled(this, &SArtPipelineTab::CanPlan)]
                + SHorizontalBox::Slot().AutoWidth().Padding(2)
                [SNew(SButton).Text(FText::FromString(TEXT("批准并导入"))).OnClicked(this, &SArtPipelineTab::Apply).IsEnabled(this, &SArtPipelineTab::CanApply)]
            ]
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [SNew(STextBlock).Text_Lambda([this]() { return FText::FromString(Status); }).AutoWrapText(true)]
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [SNew(STextBlock).Text_Lambda([this]() { return FText::FromString(Data.Errors); }).AutoWrapText(true).ColorAndOpacity(FLinearColor(1.f, .25f, .2f))]
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [SNew(SExpandableArea).InitiallyCollapsed(false)
                .HeaderContent()[SNew(STextBlock).Text(FText::FromString(TEXT("计划 / 执行回执 / validation_report 原始 JSON")))]
                .BodyContent()[SNew(SBox).HeightOverride(300)[SNew(SMultiLineEditableTextBox).IsReadOnly(true)
                    .Text_Lambda([this]() { return FText::FromString(PlanJson); })]]]
            + SVerticalBox::Slot().AutoHeight().Padding(4)
            [SNew(SExpandableArea).InitiallyCollapsed(true)
                .HeaderContent()[SNew(STextBlock).Text(FText::FromString(TEXT("查看原始 JSON（manifest / state / receipts / runs）")))]
                .BodyContent()[SNew(SBox).HeightOverride(400)[SNew(SMultiLineEditableTextBox).IsReadOnly(true)
                    .Text_Lambda([this]() { return FText::FromString(Data.Raw); })]]]
        ]
    ];
    Refresh();
}

TSharedRef<SWidget> SArtPipelineTab::MakeTable(TArray<FRowPtr>* Rows, const TArray<FString>& Headers,
    TSharedPtr<SListView<FRowPtr>>& OutList)
{
    TSharedRef<SHeaderRow> Header = SNew(SHeaderRow);
    for (int32 Index = 0; Index < Headers.Num(); ++Index)
        Header->AddColumn(SHeaderRow::Column(FName(*FString::FromInt(Index))).DefaultLabel(FText::FromString(Headers[Index])).FillWidth(1));
    return SAssignNew(OutList, SListView<FRowPtr>).ListItemsSource(Rows).HeaderRow(Header)
        .OnGenerateRow_Lambda([](FRowPtr Row, const TSharedRef<STableViewBase>& Owner)
        { return SNew(SArtPipelineRow, Owner).Item(Row); });
}

void SArtPipelineTab::InvalidatePlan()
{
    Token.Reset();
    Confirmation.Reset();
    PlanJson.Reset();
    Runner.Invalidate();
}

FReply SArtPipelineTab::Refresh()
{
    InvalidatePlan();
    TGuardValue<bool> Refreshing(bRefreshing, true);
    TSharedPtr<FJsonObject> Snapshot;
    if (Runner.Execute(TEXT("snapshot"), Asset, Pair, Snapshot, Status))
    {
        Data.Read(Snapshot);
        Status = TEXT("只读刷新完成；刷新与切换选择均作废旧计划。");
    }
    else Data = FArtPipelineData();
    AssetCombo->RefreshOptions();
    PairCombo->RefreshOptions();
    StageList->RequestListRefresh();
    CheckList->RequestListRefresh();
    RunList->RequestListRefresh();
    return FReply::Handled();
}

void SArtPipelineTab::SelectAsset(TSharedPtr<FString> Item, ESelectInfo::Type)
{
    if (bRefreshing) return;
    Asset = Item ? *Item : FString();
    Pair.Reset();
    Refresh();
}

void SArtPipelineTab::SelectPair(TSharedPtr<FString> Item, ESelectInfo::Type)
{
    if (bRefreshing) return;
    Pair = Item ? *Item : FString();
    InvalidatePlan();
}

bool SArtPipelineTab::CanPlan() const
{
    return !bBusy && Runner.IsAvailable() && !Asset.IsEmpty() && !Pair.IsEmpty();
}

bool SArtPipelineTab::CanApply() const
{
    return CanPlan() && !Token.IsEmpty();
}

FReply SArtPipelineTab::Plan()
{
    InvalidatePlan();
    TGuardValue<bool> Busy(bBusy, true);
    TSharedPtr<FJsonObject> Result;
    if (Runner.Execute(TEXT("plan"), Asset, Pair, Result, Status))
    {
        PlanJson = Data.JsonText(Result);
        bool bCanApply = false;
        if (Result->TryGetBoolField(TEXT("can_apply"), bCanApply) && bCanApply)
        {
            Result->TryGetStringField(TEXT("token"), Token);
            Confirmation = FString::Printf(TEXT("将写入新 UE 资产。\n目标路径：%s\nFBX SHA256：%s\n回执：%s\n\n批准仅执行一次。确认导入？"),
                *Data.Field(Result, TEXT("destination")), *Data.Field(Result, TEXT("fbx_sha256")), *Data.Field(Result, TEXT("apply_output")));
            Status = TEXT("计划检查全部 pass。请阅读回执与验证报告，再批准导入。");
        }
        else Status = TEXT("计划不可批准：检查为空、失败或未验证；请查看原始回执。");
    }
    return FReply::Handled();
}

FReply SArtPipelineTab::Apply()
{
    if (!CanApply()) return FReply::Handled();
    if (FMessageDialog::Open(EAppMsgType::YesNo, FText::FromString(Confirmation)) != EAppReturnType::Yes)
        return FReply::Handled();
    TGuardValue<bool> Busy(bBusy, true);
    const FString ApprovedToken = Token;
    Token.Reset();
    Confirmation.Reset();
    TSharedPtr<FJsonObject> Result;
    if (Runner.Execute(TEXT("apply"), Asset, Pair, Result, Status, ApprovedToken))
    {
        PlanJson = Data.JsonText(Result);
        Status = TEXT("执行结束；请核对 imported_object_paths、读回比较与 tool_chain_import_pass。视觉验收仍需人工完成。");
    }
    else Runner.Invalidate();
    return FReply::Handled();
}
