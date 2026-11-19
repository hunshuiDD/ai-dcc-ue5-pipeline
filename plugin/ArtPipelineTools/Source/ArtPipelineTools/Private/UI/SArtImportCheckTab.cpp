#include "UI/SArtImportCheckTab.h"

#include "Logging/MessageLog.h"
#include "Settings/ArtPipelineSettings.h"
#include "Widgets/Input/SButton.h"
#include "Widgets/Input/SCheckBox.h"
#include "Widgets/Input/SComboBox.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/Layout/SSeparator.h"
#include "Widgets/Text/STextBlock.h"

#define LOCTEXT_NAMESPACE "SArtImportCheckTab"

namespace
{
TSharedRef<SWidget> OptionText(TSharedPtr<FString> Option)
{
    return SNew(STextBlock).Text(FText::FromString(Option.IsValid() ? *Option : FString()));
}
}

void SArtImportCheckTab::Construct(const FArguments& InArgs)
{
    ActionOptions = {MakeShared<FString>(TEXT("MessageLog")), MakeShared<FString>(TEXT("Popup")), MakeShared<FString>(TEXT("Block"))};
    Reload();
    ChildSlot
    [
        SNew(SVerticalBox)
        + SVerticalBox::Slot().AutoHeight().Padding(8)
        [
            SNew(SCheckBox)
            .IsEnabled_Lambda([this] { return Errors.IsEmpty(); })
            .IsChecked_Lambda([this] { return Working.bEnabled ? ECheckBoxState::Checked : ECheckBoxState::Unchecked; })
            .OnCheckStateChanged_Lambda([this](ECheckBoxState State) { Working.bEnabled = State == ECheckBoxState::Checked; })
            [ SNew(STextBlock).Text(LOCTEXT("Enabled", "自动检查导入与重导入（保存后生效）")) ]
        ]
        + SVerticalBox::Slot().AutoHeight().Padding(8, 2)
        [
            SNew(SHorizontalBox)
            + SHorizontalBox::Slot().FillWidth(1)
            [
                SAssignNew(GroupCombo, SComboBox<TSharedPtr<FString>>).OptionsSource(&Groups)
                .OnGenerateWidget_Static(&OptionText)
                .OnSelectionChanged_Lambda([this](TSharedPtr<FString> Value, ESelectInfo::Type) { SelectedGroup = Value; })
                [ SNew(STextBlock).Text_Lambda([this] { return SelectedGroup ? FText::FromString(*SelectedGroup) : LOCTEXT("ChooseGroup", "选择规则组"); }) ]
            ]
            + SHorizontalBox::Slot().AutoWidth().Padding(4, 0)
            [
                SNew(SButton).Text(LOCTEXT("Fill", "按组填充"))
                .IsEnabled_Lambda([this] { return SelectedGroup.IsValid(); })
                .OnClicked_Lambda([this]
                {
                    for (const auto& Pair : Library.GetRules())
                    {
                        if (SelectedGroup && Pair.Value.Rule.Groups.Contains(*SelectedGroup)) { AddRule(Pair.Key); }
                    }
                    return FReply::Handled();
                })
            ]
            + SHorizontalBox::Slot().FillWidth(1)
            [
                SAssignNew(RuleCombo, SComboBox<TSharedPtr<FString>>).OptionsSource(&RuleOptions)
                .OnGenerateWidget_Static(&OptionText)
                .OnSelectionChanged_Lambda([this](TSharedPtr<FString> Value, ESelectInfo::Type) { SelectedRule = Value; })
                [ SNew(STextBlock).Text_Lambda([this] { return SelectedRule ? FText::FromString(*SelectedRule) : LOCTEXT("ChooseRule", "选择单条规则"); }) ]
            ]
            + SHorizontalBox::Slot().AutoWidth().Padding(4, 0)
            [
                SNew(SButton).Text(LOCTEXT("Add", "添加规则"))
                .IsEnabled_Lambda([this] { return SelectedRule.IsValid(); })
                .OnClicked_Lambda([this] { if (SelectedRule) { AddRule(*SelectedRule); } return FReply::Handled(); })
            ]
        ]
        + SVerticalBox::Slot().AutoHeight().Padding(8)
        [
            SNew(STextBlock).AutoWrapText(true).Text(LOCTEXT("Safety", "Block 仅对 Active + Enforce 生效。重导入或新建身份未知时只通知；受控导入与无人值守只写日志。删除始终需要确认。"))
        ]
        + SVerticalBox::Slot().AutoHeight()[ SNew(SSeparator) ]
        + SVerticalBox::Slot().FillHeight(1).Padding(8)
        [
            SAssignNew(List, SListView<TSharedPtr<FArtImportEntry>>)
            .ListItemsSource(&Rows).OnGenerateRow(this, &SArtImportCheckTab::MakeRow)
            .SelectionMode(ESelectionMode::None)
        ]
        + SVerticalBox::Slot().AutoHeight().Padding(8)
        [
            SNew(STextBlock).AutoWrapText(true).ColorAndOpacity(FLinearColor(1, 0.35f, 0.2f))
            .Text(this, &SArtImportCheckTab::ErrorText)
        ]
        + SVerticalBox::Slot().AutoHeight().Padding(8, 2)
        [
            SNew(SHorizontalBox)
            + SHorizontalBox::Slot().AutoWidth()
            [ SNew(SButton).Text(LOCTEXT("Save", "保存设置")).OnClicked(this, &SArtImportCheckTab::Save) ]
            + SHorizontalBox::Slot().AutoWidth().Padding(4, 0)
            [ SNew(SButton).Text(LOCTEXT("Reload", "重载（放弃未保存编辑）")).OnClicked_Lambda([this] { Reload(); return FReply::Handled(); }) ]
            + SHorizontalBox::Slot().AutoWidth().Padding(4, 0)
            [ SNew(SButton).Text(LOCTEXT("Results", "查看结果日志")).OnClicked_Lambda([] { FMessageLog(TEXT("ArtPipelineTools")).Open(); return FReply::Handled(); }) ]
        ]
        + SVerticalBox::Slot().AutoHeight().Padding(8)
        [ SNew(STextBlock).AutoWrapText(true).Text_Lambda([this] { return Status; }) ]
        + SVerticalBox::Slot().AutoHeight().Padding(8)
        [ SNew(STextBlock).AutoWrapText(true).Text_Lambda([] { return FText::FromString(TEXT("最近报告：") + FArtImportCheck::Get().GetLastReportPath()); }) ]
    ];
}

void SArtImportCheckTab::Reload()
{
    FArtImportCheck::Get().Reload();
    Working = FArtImportCheck::Get().GetSettings();
    Errors = FArtImportCheck::Get().GetErrors();
    Library.Load(GetDefault<UArtPipelineSettings>()->GetRulesRootDir());
    Rows.Empty();
    for (const FArtImportEntry& Entry : Working.Entries) { Rows.Add(MakeShared<FArtImportEntry>(Entry)); }
    // Keep the option arrays themselves stable: SComboBox stores their addresses.
    Groups.Empty(); RuleOptions.Empty(); SelectedGroup.Reset(); SelectedRule.Reset();
    TArray<FString> Ids, GroupNames;
    Library.GetRules().GetKeys(Ids);
    Ids.Sort();
    for (const FString& Id : Ids)
    {
        RuleOptions.Add(MakeShared<FString>(Id));
        for (const FString& Group : Library.GetRules()[Id].Rule.Groups) { GroupNames.AddUnique(Group); }
    }
    GroupNames.Sort();
    for (const FString& Group : GroupNames) { Groups.Add(MakeShared<FString>(Group)); }
    if (GroupCombo) { GroupCombo->ClearSelection(); GroupCombo->RefreshOptions(); }
    if (RuleCombo) { RuleCombo->ClearSelection(); RuleCombo->RefreshOptions(); }
    if (List) { List->RequestListRefresh(); }
    Status = FText::FromString(FArtImportCheck::Get().GetSettingsPath());
}

void SArtImportCheckTab::AddRule(const FString& RuleId)
{
    if (Rows.ContainsByPredicate([&RuleId](const TSharedPtr<FArtImportEntry>& Row) { return Row->RuleId == RuleId; })) { return; }
    TSharedPtr<FArtImportEntry> Entry = MakeShared<FArtImportEntry>();
    Entry->RuleId = RuleId;
    Rows.Add(Entry);
    if (List) { List->RequestListRefresh(); }
}

TSharedRef<ITableRow> SArtImportCheckTab::MakeRow(TSharedPtr<FArtImportEntry> Entry, const TSharedRef<STableViewBase>& Owner)
{
    TSharedPtr<FString> Initial;
    for (const auto& Option : ActionOptions) { if (*Option == ArtImport::ActionToken(Entry->Action)) { Initial = Option; } }
    const FArtRuleEntry* Found = Library.GetRules().Find(Entry->RuleId);
    const FString Label = Entry->RuleId + (Found && !Found->Rule.bEnabled ? TEXT(" （规则已禁用）") : TEXT(""));
    return SNew(STableRow<TSharedPtr<FArtImportEntry>>, Owner).Padding(4)
    [
        SNew(SHorizontalBox)
        + SHorizontalBox::Slot().FillWidth(1).VAlign(VAlign_Center)
        [ SNew(STextBlock).Text(FText::FromString(Label)) ]
        + SHorizontalBox::Slot().AutoWidth().Padding(4, 0)
        [
            SNew(SBox).WidthOverride(150)
            [
                SNew(SComboBox<TSharedPtr<FString>>).OptionsSource(&ActionOptions).InitiallySelectedItem(Initial)
                .OnGenerateWidget_Static(&OptionText)
                .OnSelectionChanged_Lambda([Entry](TSharedPtr<FString> Value, ESelectInfo::Type)
                {
                    if (Value) { Entry->Action = *Value == TEXT("Block") ? EArtImportAction::Block
                        : *Value == TEXT("Popup") ? EArtImportAction::Popup : EArtImportAction::MessageLog; }
                })
                [ SNew(STextBlock).Text_Lambda([Entry] { return FText::FromString(ArtImport::ActionToken(Entry->Action)); }) ]
            ]
        ]
        + SHorizontalBox::Slot().AutoWidth()
        [
            SNew(SButton).Text(LOCTEXT("Remove", "移除"))
            .OnClicked_Lambda([this, Entry] { Rows.Remove(Entry); List->RequestListRefresh(); return FReply::Handled(); })
        ]
    ];
}

FReply SArtImportCheckTab::Save()
{
    Working.Entries.Empty();
    for (const auto& Row : Rows) { Working.Entries.Add(*Row); }
    if (FArtImportCheck::Get().Save(Working, Errors))
    {
        Status = LOCTEXT("Saved", "设置已保存并生效。");
    }
    else { Status = LOCTEXT("SaveFailed", "设置未保存。请处理错误后重载或重试。"); }
    return FReply::Handled();
}

FText SArtImportCheckTab::ErrorText() const
{
    return FText::FromString(FString::Join(Errors, TEXT("\n")));
}

#undef LOCTEXT_NAMESPACE
