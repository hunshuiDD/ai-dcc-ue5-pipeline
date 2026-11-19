#include "UI/SArtAuditResults.h"

#include "AssetRegistry/AssetRegistryModule.h"
#include "ContentBrowserModule.h"
#include "Framework/MultiBox/MultiBoxBuilder.h"
#include "IContentBrowserSingleton.h"
#include "Rules/ArtRuleJson.h"
#include "Widgets/Input/SButton.h"
#include "Widgets/Input/SCheckBox.h"
#include "Widgets/Input/SSearchBox.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/Text/STextBlock.h"
#include "Widgets/Views/SHeaderRow.h"

#define LOCTEXT_NAMESPACE "SArtAuditResults"

namespace
{
const FName ColumnIds[] = {"Severity", "Asset", "Rule", "Check", "Current", "Expected", "Detail"};

FString Display(const TSharedPtr<FJsonValue>& Value)
{
    if (!Value.IsValid() || Value->IsNull())
    {
        return FString();
    }
    return Value->Type == EJson::String ? Value->AsString() : ArtRuleJson::SerializeValue(Value);
}

FLinearColor SeverityColor(const FString& Severity)
{
    if (Severity == TEXT("error"))
    {
        return FLinearColor(1.0f, 0.35f, 0.3f);
    }
    return Severity == TEXT("warning") ? FLinearColor(1.0f, 0.75f, 0.2f) : FLinearColor(0.6f, 0.75f, 1.0f);
}

class SResultRow : public SMultiColumnTableRow<SArtAuditResults::FRowPtr>
{
public:
    SLATE_BEGIN_ARGS(SResultRow) {}
    SLATE_END_ARGS()

    void Construct(const FArguments&, const TSharedRef<STableViewBase>& Owner, SArtAuditResults::FRowPtr InRow)
    {
        Row = InRow;
        SMultiColumnTableRow::Construct(FSuperRowType::FArguments(), Owner);
    }

    virtual TSharedRef<SWidget> GenerateWidgetForColumn(const FName& ColumnName) override
    {
        int32 Index = 0;
        while (Index < UE_ARRAY_COUNT(ColumnIds) && ColumnIds[Index] != ColumnName)
        {
            ++Index;
        }
        const FString Text = Row->Columns.IsValidIndex(Index) ? Row->Columns[Index] : FString();
        FSlateColor Color = Row->bWaived ? FSlateColor::UseSubduedForeground() : FSlateColor::UseForeground();
        if (Index == 0 && !Row->bWaived)
        {
            Color = SeverityColor(Text);
        }
        return SNew(STextBlock)
            .Text(FText::FromString(Text))
            .ToolTipText(FText::FromString(Text))
            .ColorAndOpacity(Color);
    }

private:
    SArtAuditResults::FRowPtr Row;
};
}

void SArtAuditResults::Construct(const FArguments& InArgs)
{
    OnAddWaiver = InArgs._OnAddWaiver;
    OnExport = InArgs._OnExport;
    const TAttribute<bool> CanExportAttr = TAttribute<bool>::CreateSP(this, &SArtAuditResults::CanExport);

    TSharedRef<SHeaderRow> Header = SNew(SHeaderRow);
    const FText Labels[] = {LOCTEXT("ColSeverity", "级别"), LOCTEXT("ColAsset", "资源"), LOCTEXT("ColRule", "规则"),
                            LOCTEXT("ColCheck", "检查项"), LOCTEXT("ColCurrent", "实际值"), LOCTEXT("ColExpected", "期望值"),
                            LOCTEXT("ColDetail", "详情")};
    const float Widths[] = {0.6f, 2.4f, 1.2f, 1.2f, 1.0f, 1.0f, 3.0f};
    for (int32 Index = 0; Index < UE_ARRAY_COUNT(ColumnIds); ++Index)
    {
        Header->AddColumn(SHeaderRow::Column(ColumnIds[Index]).DefaultLabel(Labels[Index]).FillWidth(Widths[Index]));
    }

    ChildSlot
    [
        SNew(SVerticalBox)
        + SVerticalBox::Slot()
        .AutoHeight()
        .Padding(0.0f, 2.0f)
        [
            SNew(SHorizontalBox)
            + SHorizontalBox::Slot()
            .FillWidth(1.0f)
            .VAlign(VAlign_Center)
            [
                SNew(STextBlock).Text(this, &SArtAuditResults::GetSummaryText)
            ]
            + SHorizontalBox::Slot()
            .FillWidth(0.6f)
            .Padding(4.0f, 0.0f)
            [
                SNew(SSearchBox)
                .HintText(LOCTEXT("Filter", "筛选…"))
                .OnTextChanged_Lambda([this](const FText& Text)
                {
                    FilterText = Text.ToString();
                    RebuildRows();
                })
            ]
            + SHorizontalBox::Slot()
            .AutoWidth()
            .VAlign(VAlign_Center)
            .Padding(4.0f, 0.0f)
            [
                SNew(SCheckBox)
                .ToolTipText(LOCTEXT("WaivedTip", "表格里显示被豁免的问题，导出时也写进报告（带 waived / waiver_reason）"))
                .IsChecked_Lambda([this] { return bIncludeWaived ? ECheckBoxState::Checked : ECheckBoxState::Unchecked; })
                .OnCheckStateChanged_Lambda([this](ECheckBoxState State)
                {
                    bIncludeWaived = State == ECheckBoxState::Checked;
                    RebuildRows();
                })
                [
                    SNew(STextBlock).Text(LOCTEXT("Waived", "含豁免"))
                ]
            ]
            + SHorizontalBox::Slot()
            .AutoWidth()
            .Padding(2.0f, 0.0f)
            [
                SNew(SButton)
                .Text(LOCTEXT("ExportJson", "导出 JSON"))
                .ToolTipText(LOCTEXT("ExportJsonTip", "validation_report v2，写到 <规则根>/../Reports/，不覆盖已有文件"))
                .IsEnabled(CanExportAttr)
                .OnClicked_Lambda([this]
                {
                    OnExport.ExecuteIfBound(false, bIncludeWaived);
                    return FReply::Handled();
                })
            ]
            + SHorizontalBox::Slot()
            .AutoWidth()
            .Padding(2.0f, 0.0f)
            [
                SNew(SButton)
                .Text(LOCTEXT("ExportTxt", "导出 TXT"))
                .IsEnabled(CanExportAttr)
                .OnClicked_Lambda([this]
                {
                    OnExport.ExecuteIfBound(true, bIncludeWaived);
                    return FReply::Handled();
                })
            ]
        ]
        + SVerticalBox::Slot()
        .FillHeight(1.0f)
        [
            SAssignNew(List, SListView<FRowPtr>)
            .ListItemsSource(&Rows)
            .SelectionMode(ESelectionMode::Single)
            .HeaderRow(Header)
            .OnGenerateRow(this, &SArtAuditResults::OnGenerateRow)
            .OnContextMenuOpening(this, &SArtAuditResults::OnContextMenu)
            .OnMouseButtonDoubleClick_Lambda([this](FRowPtr Item)
            {
                if (Item.IsValid())
                {
                    SyncToAsset(Item->AssetPath);
                }
            })
        ]
    ];
}

void SArtAuditResults::SetResult(TSharedPtr<const FArtAuditResult> InResult, bool bInPreview)
{
    Result = InResult;
    bPreview = bInPreview;
    RebuildRows();
}

void SArtAuditResults::RebuildRows()
{
    Rows.Reset();
    if (!Result.IsValid())
    {
        List->RequestListRefresh();
        return;
    }
    auto Add = [this](FRow Row)
    {
        if (FilterText.IsEmpty() || Row.Columns.ContainsByPredicate([this](const FString& Text) { return Text.Contains(FilterText); }))
        {
            Rows.Add(MakeShared<FRow>(MoveTemp(Row)));
        }
    };
    if (bPreview)
    {
        for (const FAssetData& Asset : Result->Matched)
        {
            FRow Row;
            Row.AssetPath = Asset.GetObjectPathString();
            Row.Columns = {TEXT("match"), Row.AssetPath, FString(), FString(), FString(), FString(), Asset.AssetClassPath.ToString()};
            Add(MoveTemp(Row));
        }
    }
    else
    {
        for (int32 Index = 0; Index < Result->Issues.Num(); ++Index)
        {
            const FArtAuditIssue& Issue = Result->Issues[Index];
            if (Issue.bWaived && !bIncludeWaived)
            {
                continue;
            }
            FRow Row;
            Row.Issue = Index;
            Row.AssetPath = Issue.AssetPath;
            Row.bWaived = Issue.bWaived;
            FString Detail = Issue.Message;
            if (Issue.bTrial)
            {
                Detail = TEXT("[试运行] ") + Detail;
            }
            if (Issue.bWaived)
            {
                Detail = FString::Printf(TEXT("[豁免：%s] %s"), *Issue.WaiverReason, *Detail);
            }
            Row.Columns = {Issue.Severity, Issue.AssetPath, Issue.RuleId, Issue.CheckId, Display(Issue.Current), Display(Issue.Expected), Detail};
            Add(MoveTemp(Row));
        }
    }
    List->RequestListRefresh();
}

TSharedRef<ITableRow> SArtAuditResults::OnGenerateRow(FRowPtr Item, const TSharedRef<STableViewBase>& Owner)
{
    return SNew(SResultRow, Owner, Item);
}

TSharedPtr<SWidget> SArtAuditResults::OnContextMenu()
{
    const TArray<FRowPtr> Selected = List->GetSelectedItems();
    if (Selected.IsEmpty())
    {
        return nullptr;
    }
    const FRowPtr Row = Selected[0];
    FMenuBuilder Menu(true, nullptr);
    Menu.AddMenuEntry(LOCTEXT("Sync", "在内容浏览器中定位"), FText::GetEmpty(), FSlateIcon(),
                      FUIAction(FExecuteAction::CreateLambda([this, Row] { SyncToAsset(Row->AssetPath); })));
    if (Row->Issue != INDEX_NONE && !Row->bWaived)
    {
        Menu.AddMenuEntry(LOCTEXT("AddWaiver", "加豁免"),
                          LOCTEXT("AddWaiverTip", "往该规则的 waivers 加一条（原因要填，保存规则后生效）"), FSlateIcon(),
                          FUIAction(FExecuteAction::CreateLambda([this, Row]
                          {
                              if (Result.IsValid() && Result->Issues.IsValidIndex(Row->Issue))
                              {
                                  OnAddWaiver.ExecuteIfBound(Result->Issues[Row->Issue]);
                              }
                          })));
    }
    return Menu.MakeWidget();
}

void SArtAuditResults::SyncToAsset(const FString& AssetPath) const
{
    const FAssetData Asset = FModuleManager::LoadModuleChecked<FAssetRegistryModule>(TEXT("AssetRegistry")).Get()
        .GetAssetByObjectPath(FSoftObjectPath(AssetPath));
    if (Asset.IsValid())
    {
        FModuleManager::LoadModuleChecked<FContentBrowserModule>(TEXT("ContentBrowser")).Get().SyncBrowserToAssets(TArray<FAssetData>{Asset});
    }
}

FText SArtAuditResults::GetSummaryText() const
{
    if (!Result.IsValid())
    {
        return LOCTEXT("NoResult", "还没有运行审查");
    }
    if (bPreview)
    {
        return FText::Format(LOCTEXT("PreviewSummary", "预览：匹配 {0} 个资源（未加载、未检查）"), FText::AsNumber(Result->Matched.Num()));
    }
    int32 Counts[4] = {0, 0, 0, 0};
    for (const FArtAuditIssue& Issue : Result->Issues)
    {
        ++Counts[Issue.bWaived ? 3 : Issue.Severity == TEXT("error") ? 0 : Issue.Severity == TEXT("warning") ? 1 : 2];
    }
    return FText::Format(LOCTEXT("Summary", "{0}：匹配 {1} ｜ 检查 {2} ｜ error {3} · warning {4} · info {5} ｜ 豁免 {6}{7}"),
                         FText::FromString(Result->RunId), FText::AsNumber(Result->Matched.Num()), FText::AsNumber(Result->AssetsChecked),
                         FText::AsNumber(Counts[0]), FText::AsNumber(Counts[1]), FText::AsNumber(Counts[2]), FText::AsNumber(Counts[3]),
                         Result->bCancelled ? LOCTEXT("Cancelled", " ｜ 已取消") : FText::GetEmpty());
}

#undef LOCTEXT_NAMESPACE
