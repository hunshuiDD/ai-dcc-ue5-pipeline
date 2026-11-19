#include "UI/SArtAuditTab.h"

#include "Audit/ArtAuditEngine.h"
#include "Audit/ArtCapabilities.h"
#include "ContentBrowserDataSubsystem.h"
#include "ContentBrowserModule.h"
#include "HAL/PlatformProcess.h"
#include "IContentBrowserDataModule.h"
#include "IContentBrowserSingleton.h"
#include "IDetailsView.h"
#include "IStructureDetailsView.h"
#include "Misc/MessageDialog.h"
#include "Misc/Paths.h"
#include "Modules/ModuleManager.h"
#include "PropertyEditorModule.h"
#include "Settings/ArtPipelineSettings.h"
#include "UI/SArtAuditResults.h"
#include "UI/SArtCapabilityCatalog.h"
#include "UI/SArtRuleTree.h"
#include "Widgets/Input/SButton.h"
#include "Widgets/Input/SComboBox.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/Layout/SScrollBox.h"
#include "Widgets/Layout/SSplitter.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/Text/STextBlock.h"

#define LOCTEXT_NAMESPACE "SArtAuditTab"

namespace
{
UClass* LoadRuleClass(const FArtRule& Rule)
{
    return Rule.AssetClass.IsNull() ? nullptr : Rule.AssetClass.TryLoadClass<UObject>();
}

FString PackageOf(const FString& ObjectPath)
{
    int32 Dot = INDEX_NONE;
    return ObjectPath.FindChar(TEXT('.'), Dot) ? ObjectPath.Left(Dot) : ObjectPath;
}

/** Default threshold text per value type, so a new check saves without editing. */
FString DefaultValueJson(EArtValueType Type)
{
    switch (Type)
    {
    case EArtValueType::Bool:
        return TEXT("true");
    case EArtValueType::Int:
    case EArtValueType::Float:
        return TEXT("0");
    case EArtValueType::Int2:
        return TEXT("[0, 0]");
    case EArtValueType::StringList:
        return TEXT("[]");
    case EArtValueType::ObjectRef:
        return FString();
    default:
        return TEXT("\"\"");
    }
}
}

void SArtAuditTab::Construct(const FArguments& InArgs)
{
    FPropertyEditorModule& PropertyEditor = FModuleManager::LoadModuleChecked<FPropertyEditorModule>(TEXT("PropertyEditor"));
    FDetailsViewArgs ViewArgs;
    ViewArgs.bAllowSearch = true;
    ViewArgs.bHideSelectionTip = true;
    ViewArgs.NameAreaSettings = FDetailsViewArgs::HideNameArea;
    Details = PropertyEditor.CreateStructureDetailView(ViewArgs, FStructureDetailsViewArgs(), nullptr);
    Details->GetDetailsView()->SetIsPropertyEditingEnabledDelegate(
        FIsPropertyEditingEnabled::CreateSP(this, &SArtAuditTab::IsEditingEnabled));
    Details->GetOnFinishedChangingPropertiesDelegate().AddLambda([this](const FPropertyChangedEvent&)
    {
        bDirty = true;
        if (bEditingRule)
        {
            Catalog->SetClass(LoadRuleClass(EditedRule));
        }
    });

    ChildSlot
    [
        SNew(SVerticalBox)
        + SVerticalBox::Slot()
        .AutoHeight()
        .Padding(4.0f)
        [
            MakeToolbar()
        ]
        + SVerticalBox::Slot()
        .FillHeight(1.0f)
        .Padding(4.0f, 0.0f)
        [
            SNew(SSplitter)
            .Orientation(Orient_Vertical)
            + SSplitter::Slot()
            .Value(0.62f)
            [
                SNew(SSplitter)
                + SSplitter::Slot()
                .Value(0.25f)
                [
                    SNew(SVerticalBox)
                    + SVerticalBox::Slot()
                    .FillHeight(1.0f)
                    [
                        SAssignNew(Tree, SArtRuleTree)
                        .OnItemSelected(this, &SArtAuditTab::OnTreeItemSelected)
                    ]
                    + SVerticalBox::Slot()
                    .AutoHeight()
                    [
                        SNew(SBox)
                        .MaxDesiredHeight(140.0f)
                        [
                            SNew(SScrollBox)
                            + SScrollBox::Slot()
                            [
                                SNew(STextBlock)
                                .Text(this, &SArtAuditTab::GetErrorsText)
                                .AutoWrapText(true)
                                .ColorAndOpacity(FLinearColor(1.0f, 0.45f, 0.35f))
                            ]
                        ]
                    ]
                ]
                + SSplitter::Slot()
                .Value(0.5f)
                [
                    Details->GetWidget().ToSharedRef()
                ]
                + SSplitter::Slot()
                .Value(0.25f)
                [
                    SAssignNew(Catalog, SArtCapabilityCatalog)
                    .OnCapabilityChosen(this, &SArtAuditTab::OnCapabilityChosen)
                ]
            ]
            + SSplitter::Slot()
            .Value(0.38f)
            [
                SNew(SVerticalBox)
                + SVerticalBox::Slot()
                .AutoHeight()
                .Padding(0.0f, 4.0f)
                [
                    MakeAuditBar()
                ]
                + SVerticalBox::Slot()
                .FillHeight(1.0f)
                [
                    SAssignNew(Results, SArtAuditResults)
                    .OnAddWaiver(this, &SArtAuditTab::OnAddWaiver)
                    .OnExport(this, &SArtAuditTab::OnExport)
                ]
            ]
        ]
    ];

    ReloadLibrary(FString());
}

TSharedRef<SWidget> SArtAuditTab::MakeToolbar()
{
    auto Button = [](const FText& Label, const FText& Tooltip, FOnClicked OnClicked, TAttribute<bool> Enabled = true)
    {
        return SNew(SButton)
            .Text(Label)
            .ToolTipText(Tooltip)
            .OnClicked(OnClicked)
            .IsEnabled(Enabled);
    };
    const TAttribute<bool> HasRuleAttr = TAttribute<bool>::CreateSP(this, &SArtAuditTab::HasRule);
    return SNew(SHorizontalBox)
        + SHorizontalBox::Slot().AutoWidth().Padding(2.0f)
        [
            Button(LOCTEXT("NewBasic", "新建基础"), LOCTEXT("NewBasicTip", "在选中的规则文件夹里新建一条规则（保存后才写盘）"),
                   FOnClicked::CreateSP(this, &SArtAuditTab::OnNewRule, false))
        ]
        + SHorizontalBox::Slot().AutoWidth().Padding(2.0f)
        [
            Button(LOCTEXT("NewComposite", "新建组合"), LOCTEXT("NewCompositeTip", "新建组合规则：填子规则后才能保存"),
                   FOnClicked::CreateSP(this, &SArtAuditTab::OnNewRule, true))
        ]
        + SHorizontalBox::Slot().AutoWidth().Padding(2.0f)
        [
            Button(LOCTEXT("Copy", "复制"), LOCTEXT("CopyTip", "复制为 <rule_id>_copy（保存后才写盘）"),
                   FOnClicked::CreateSP(this, &SArtAuditTab::OnCopyRule), HasRuleAttr)
        ]
        + SHorizontalBox::Slot().AutoWidth().Padding(2.0f)
        [
            Button(LOCTEXT("Save", "保存"), LOCTEXT("SaveTip", "按 shared/ue_rules.py 同一套校验，通过才写 JSON；改 RuleId 或文件夹会移动文件"),
                   FOnClicked::CreateSP(this, &SArtAuditTab::OnSaveRule), HasRuleAttr)
        ]
        + SHorizontalBox::Slot().AutoWidth().Padding(2.0f)
        [
            Button(LOCTEXT("Reload", "重新加载"), LOCTEXT("ReloadTip", "从磁盘重读规则根"),
                   FOnClicked::CreateSP(this, &SArtAuditTab::OnReload))
        ]
        + SHorizontalBox::Slot().AutoWidth().Padding(2.0f)
        [
            Button(LOCTEXT("Delete", "删除"), LOCTEXT("DeleteTip", "确认后删除规则 JSON 文件"),
                   FOnClicked::CreateSP(this, &SArtAuditTab::OnDeleteRule), HasRuleAttr)
        ]
        + SHorizontalBox::Slot().AutoWidth().Padding(2.0f)
        [
            Button(LOCTEXT("MeshChain", "添加模型材质贴图链"),
                   LOCTEXT("MeshChainTip", "新建组合规则模板：根 = StaticMesh（可改成 SkeletalMesh），依赖链 = 材质 → 贴图，子规则留空自己挑"),
                   FOnClicked::CreateSP(this, &SArtAuditTab::OnAddMeshMaterialChain))
        ]
        + SHorizontalBox::Slot().FillWidth(1.0f).VAlign(VAlign_Center).Padding(12.0f, 0.0f)
        [
            SNew(STextBlock)
            .Text(this, &SArtAuditTab::GetStatusText)
            .ColorAndOpacity(FSlateColor::UseSubduedForeground())
        ];
}

void SArtAuditTab::ReloadLibrary(const FString& SelectRuleId)
{
    Library.Load(GetDefault<UArtPipelineSettings>()->GetRulesRootDir());
    Tree->Refresh(Library);
    RefreshFilterOptions();
    if (const FArtRuleEntry* Entry = SelectRuleId.IsEmpty() ? nullptr : Library.GetRules().Find(SelectRuleId))
    {
        ShowRule(Entry->Rule, SelectRuleId, false);
        Tree->SelectRule(SelectRuleId);
    }
    else
    {
        ClearDetails();
    }
}

bool SArtAuditTab::ConfirmDiscard() const
{
    return !bDirty || FMessageDialog::Open(EAppMsgType::YesNo,
        FText::Format(LOCTEXT("Discard", "规则 {0} 有未保存的修改，放弃这些修改？"), FText::FromString(EditedRule.RuleId)))
        == EAppReturnType::Yes;
}

void SArtAuditTab::ShowRule(const FArtRule& Rule, const FString& InLoadedRuleId, bool bInDirty)
{
    EditedRule = Rule;
    LoadedRuleId = InLoadedRuleId;
    bEditingRule = true;
    bDirty = bInDirty;
    Details->SetStructureData(MakeShared<FStructOnScope>(FArtRule::StaticStruct(), reinterpret_cast<uint8*>(&EditedRule)));
    Catalog->SetClass(LoadRuleClass(EditedRule));
}

void SArtAuditTab::ClearDetails()
{
    bEditingRule = false;
    bDirty = false;
    LoadedRuleId.Reset();
    Details->SetStructureData(nullptr);
}

void SArtAuditTab::OnTreeItemSelected(TSharedPtr<FArtRuleTreeItem> Item)
{
    using EKind = FArtRuleTreeItem::EKind;
    if (Item->Kind == EKind::Folder)
    {
        SelectedFolder = Item->Id;
        return;
    }
    if (Item->Kind == EKind::Group)
    {
        SelectedGroup = Item->Id;
        SelectedSetId.Reset();
        return;
    }
    if (Item->Kind == EKind::Category)
    {
        return;
    }
    if (Item->Kind == EKind::Set)
    {
        SelectedSetId = Item->Id;
        SelectedGroup.Reset();
    }
    if (Item->Kind == EKind::Rule && bEditingRule && Item->Id == LoadedRuleId)
    {
        return;
    }
    if (!ConfirmDiscard())
    {
        Tree->SelectRule(LoadedRuleId);
        return;
    }
    if (Item->Kind == EKind::Rule)
    {
        const FArtRuleEntry& Entry = Library.GetRules()[Item->Id];
        SelectedFolder = Entry.Rule.Folder;
        ShowRule(Entry.Rule, Item->Id, false);
        Status = FText::FromString(Entry.RelPath);
    }
    else
    {
        // Rule sets are read-only in M2: shown for reference, edited as JSON files.
        ClearDetails();
        ShownSet = Library.GetSets()[Item->Id].Set;
        Details->SetStructureData(MakeShared<FStructOnScope>(FArtRuleSet::StaticStruct(), reinterpret_cast<uint8*>(&ShownSet)));
        Status = FText::Format(LOCTEXT("SetShown", "{0}（规则集只读，直接编辑 JSON 后重新加载）"),
                               FText::FromString(Library.GetSets()[Item->Id].RelPath));
    }
}

FReply SArtAuditTab::OnNewRule(bool bComposite)
{
    if (!ConfirmDiscard())
    {
        return FReply::Handled();
    }
    FArtRule Rule;
    Rule.RuleId = Library.MakeUniqueRuleId(bComposite ? TEXT("NewComposite") : TEXT("NewRule"));
    Rule.DisplayName = Rule.RuleId;
    Rule.Folder = SelectedFolder;
    Rule.AssetClass = FSoftClassPath(TEXT("/Script/CoreUObject.Object"));
    Rule.bComposite = bComposite;
    Tree->SelectRule(FString());
    ShowRule(Rule, FString(), true);
    Status = LOCTEXT("NewUnsaved", "新规则，尚未保存");
    return FReply::Handled();
}

FReply SArtAuditTab::OnCopyRule()
{
    FArtRule Copy = EditedRule;
    const FString From = EditedRule.RuleId;
    Copy.RuleId = Library.MakeUniqueRuleId(From + TEXT("_copy"));
    if (Copy.Source.IsValid())
    {
        // A copy is a hand-made rule: keep unknown keys, but not the generator's provenance.
        Copy.Source = MakeShared<FJsonObject>(*Copy.Source);
        TSharedRef<FJsonObject> Provenance = MakeShared<FJsonObject>();
        Provenance->SetStringField(TEXT("source"), TEXT("manual"));
        Provenance->SetStringField(TEXT("copied_from"), From);
        Copy.Source->SetObjectField(TEXT("provenance"), Provenance);
    }
    Tree->SelectRule(FString());
    ShowRule(Copy, FString(), true);
    Status = FText::Format(LOCTEXT("CopyUnsaved", "{0} 的副本，尚未保存"), FText::FromString(From));
    return FReply::Handled();
}

FReply SArtAuditTab::OnSaveRule()
{
    TArray<FString> Errors;
    if (!Library.SaveRule(EditedRule, LoadedRuleId, Errors))
    {
        FMessageDialog::Open(EAppMsgType::Ok, FText::Format(LOCTEXT("SaveFailed", "未保存，校验 / 写入失败：\n\n{0}"),
                                                            FText::FromString(FString::Join(Errors, TEXT("\n")))));
        return FReply::Handled();
    }
    const FString Saved = EditedRule.RuleId;
    bDirty = false;
    ReloadLibrary(Saved);
    Status = FText::Format(LOCTEXT("Saved", "已保存 {0}"), FText::FromString(Library.GetRules().Contains(Saved)
        ? Library.GetRules()[Saved].RelPath : Saved));
    return FReply::Handled();
}

FReply SArtAuditTab::OnReload()
{
    if (ConfirmDiscard())
    {
        bDirty = false;
        ReloadLibrary(LoadedRuleId);
        Status = FText::Format(LOCTEXT("Reloaded", "已重新加载 {0}"), FText::FromString(Library.GetRoot()));
    }
    return FReply::Handled();
}

FReply SArtAuditTab::OnDeleteRule()
{
    if (LoadedRuleId.IsEmpty())
    {
        if (ConfirmDiscard())
        {
            ClearDetails();
            Status = LOCTEXT("Discarded", "已放弃未保存的新规则");
        }
        return FReply::Handled();
    }
    const FString RelPath = Library.GetRules()[LoadedRuleId].RelPath;
    if (FMessageDialog::Open(EAppMsgType::YesNo, FText::Format(LOCTEXT("ConfirmDelete", "删除规则文件 {0}？此操作不可撤销。"),
                                                                FText::FromString(RelPath))) != EAppReturnType::Yes)
    {
        return FReply::Handled();
    }
    FString Error;
    if (!Library.DeleteRule(LoadedRuleId, Error))
    {
        FMessageDialog::Open(EAppMsgType::Ok, FText::FromString(Error));
        return FReply::Handled();
    }
    bDirty = false;
    ReloadLibrary(FString());
    Status = FText::Format(LOCTEXT("Deleted", "已删除 {0}"), FText::FromString(RelPath));
    return FReply::Handled();
}

FReply SArtAuditTab::OnAddMeshMaterialChain()
{
    if (!ConfirmDiscard())
    {
        return FReply::Handled();
    }
    // 3.5 template: mesh roots, material -> texture hard dependencies, children picked by hand.
    FArtRule Rule;
    Rule.RuleId = Library.MakeUniqueRuleId(TEXT("MeshMaterialTextureChain"));
    Rule.DisplayName = TEXT("模型材质贴图链");
    Rule.Folder = SelectedFolder;
    Rule.AssetClass = FSoftClassPath(TEXT("/Script/Engine.StaticMesh"));
    Rule.bComposite = true;
    for (const TCHAR* Class : {TEXT("/Script/Engine.MaterialInterface"), TEXT("/Script/Engine.Texture")})
    {
        Rule.Chain.AddDefaulted_GetRef().Class = FSoftClassPath(Class);
    }
    Tree->SelectRule(FString());
    ShowRule(Rule, FString(), true);
    Status = LOCTEXT("ChainUnsaved", "模型材质贴图链模板：填子规则后保存");
    return FReply::Handled();
}

void SArtAuditTab::OnCapabilityChosen(const FArtCapabilityDesc& Desc)
{
    if (!bEditingRule)
    {
        Status = LOCTEXT("NoRuleForCheck", "先选中或新建一条规则，再双击能力加检查项");
        return;
    }
    FString Base;
    Desc.Id.Split(TEXT("."), nullptr, &Base, ESearchCase::CaseSensitive, ESearchDir::FromEnd);
    Base = (Base.IsEmpty() ? Desc.Id : Base).ToLower();
    FString CheckId = Base;
    for (int32 Suffix = 2; EditedRule.Checks.ContainsByPredicate([&CheckId](const FArtCheck& Check) { return Check.CheckId == CheckId; }); ++Suffix)
    {
        CheckId = FString::Printf(TEXT("%s_%d"), *Base, Suffix);
    }
    FArtCheck Check;
    Check.CheckId = CheckId;
    Check.Capability = Desc.Id;
    Check.Target = Desc.Targets.IsEmpty() ? FString() : Desc.Targets[0];
    Check.Op = Desc.ValueType == EArtValueType::ObjectRef && Desc.Ops.Contains(EArtCompareOp::Exists) ? EArtCompareOp::Exists
             : Desc.Ops.IsEmpty() ? EArtCompareOp::Eq : Desc.Ops[0];
    Check.ValueJson = Check.Op == EArtCompareOp::Exists ? FString() : DefaultValueJson(Desc.ValueType);
    EditedRule.Checks.Add(MoveTemp(Check));
    ShowRule(EditedRule, LoadedRuleId, true);
    Status = FText::Format(LOCTEXT("CheckAdded", "已加检查项 {0}（{1}），改阈值后保存"), FText::FromString(CheckId), FText::FromString(Desc.Id));
}

TSharedRef<SWidget> SArtAuditTab::MakeAuditBar()
{
    auto Button = [this](const FText& Label, const FText& Tooltip, EAuditScope Scope)
    {
        return SNew(SButton)
            .Text(Label)
            .ToolTipText(Tooltip)
            .OnClicked(FOnClicked::CreateSP(this, &SArtAuditTab::OnAudit, Scope));
    };
    auto Combo = [this](TArray<TSharedPtr<FString>>* Options, FString* Value, const FText& Label)
    {
        return SNew(SComboBox<TSharedPtr<FString>>)
            .OptionsSource(Options)
            .OnGenerateWidget_Lambda([](TSharedPtr<FString> Item)
            {
                return SNew(STextBlock).Text(Item->IsEmpty() ? LOCTEXT("All", "（全部）") : FText::FromString(*Item));
            })
            .OnSelectionChanged_Lambda([Value](TSharedPtr<FString> Item, ESelectInfo::Type)
            {
                if (Item.IsValid())
                {
                    *Value = *Item;
                }
            })
            .ToolTipText(LOCTEXT("FilterTip", "只影响“全项目审查”"))
            [
                SNew(STextBlock).Text_Lambda([Value, Label]
                {
                    return FText::Format(LOCTEXT("ComboLabel", "{0}：{1}"), Label,
                                         Value->IsEmpty() ? LOCTEXT("All", "（全部）") : FText::FromString(*Value));
                })
            ];
    };
    TSharedRef<SHorizontalBox> Bar = SNew(SHorizontalBox);
    const TPair<FText, FText> Labels[] = {
        {LOCTEXT("Preview", "预览匹配"), LOCTEXT("PreviewTip", "只列选中规则会匹配的资源：不加载、不检查")},
        {LOCTEXT("CheckRule", "检查选中规则"), LOCTEXT("CheckRuleTip", "选中规则（含未保存的修改）在它自己的范围内检查")},
        {LOCTEXT("RuleOnFolders", "用当前规则检查文件夹"), LOCTEXT("RuleOnFoldersTip", "选中规则检查内容浏览器选中的文件夹（替换包含目录，排除目录仍生效）")},
        {LOCTEXT("Folders", "检查选中文件夹"), LOCTEXT("FoldersTip", "全部启用规则检查内容浏览器选中的文件夹")},
        {LOCTEXT("Selection", "检查选中分组"), LOCTEXT("SelectionTip", "规则库树里最近选中的规则集或规则组，各规则用自己的范围")},
        {LOCTEXT("RuleFolder", "检查规则库文件夹"), LOCTEXT("RuleFolderTip", "规则库树选中文件夹（含子文件夹）下的全部启用规则")},
        {LOCTEXT("Project", "全项目审查"), LOCTEXT("ProjectTip", "全部启用规则（受右侧分组 / 规则文件夹过滤）。取消：进度框里的取消按钮")}};
    for (int32 Index = 0; Index < UE_ARRAY_COUNT(Labels); ++Index)
    {
        Bar->AddSlot().AutoWidth().Padding(2.0f)[Button(Labels[Index].Key, Labels[Index].Value, static_cast<EAuditScope>(Index))];
    }
    Bar->AddSlot().AutoWidth().Padding(12.0f, 2.0f, 2.0f, 2.0f)[Combo(&GroupOptions, &GroupFilter, LOCTEXT("Group", "分组"))];
    Bar->AddSlot().AutoWidth().Padding(2.0f)[Combo(&FolderOptions, &FolderFilter, LOCTEXT("RuleFolderCombo", "规则文件夹"))];
    return Bar;
}

void SArtAuditTab::RefreshFilterOptions()
{
    TSet<FString> Groups;
    TSet<FString> Folders;
    for (const TPair<FString, FArtRuleEntry>& Pair : Library.GetRules())
    {
        Groups.Append(Pair.Value.Rule.Groups);
        if (!Pair.Value.Rule.Folder.IsEmpty())
        {
            Folders.Add(Pair.Value.Rule.Folder);
        }
    }
    auto Fill = [](TArray<TSharedPtr<FString>>& Options, FString& Value, TSet<FString>& Items)
    {
        Items.Sort([](const FString& A, const FString& B) { return A < B; });
        Options.Reset();
        Options.Add(MakeShared<FString>());
        for (const FString& Item : Items)
        {
            Options.Add(MakeShared<FString>(Item));
        }
        if (!Items.Contains(Value))
        {
            Value.Reset();
        }
    };
    Fill(GroupOptions, GroupFilter, Groups);
    Fill(FolderOptions, FolderFilter, Folders);
}

TArray<FArtRule> SArtAuditTab::LibraryRules(const FString& Group, const FString& Folder) const
{
    TArray<FArtRule> Out;
    for (const TPair<FString, FArtRuleEntry>& Pair : Library.GetRules())
    {
        const FArtRule& Rule = Pair.Value.Rule;
        if (Rule.bEnabled && (Group.IsEmpty() || Rule.Groups.Contains(Group))
            && (Folder.IsEmpty() || Rule.Folder == Folder || Rule.Folder.StartsWith(Folder + TEXT("/"))))
        {
            Out.Add(Rule);
        }
    }
    Out.Sort([](const FArtRule& A, const FArtRule& B) { return A.RuleId < B.RuleId; });
    return Out;
}

TArray<FString> SArtAuditTab::GetContentBrowserFolders() const
{
    IContentBrowserSingleton& ContentBrowser = FModuleManager::LoadModuleChecked<FContentBrowserModule>(TEXT("ContentBrowser")).Get();
    TArray<FString> Virtual;
    ContentBrowser.GetSelectedPathViewFolders(Virtual);
    if (Virtual.IsEmpty())
    {
        ContentBrowser.GetSelectedFolders(Virtual);
    }
    // The browser hands out virtual paths (/All/Game/...); the asset registry wants /Game/...
    return IContentBrowserDataModule::Get().GetSubsystem()->TryConvertVirtualPathsToInternal(Virtual);
}

FReply SArtAuditTab::OnAudit(EAuditScope Scope)
{
    FArtAuditRequest Request;
    const bool bNeedsRule = Scope == EAuditScope::Preview || Scope == EAuditScope::Rule || Scope == EAuditScope::RuleOnFolders;
    if (bNeedsRule)
    {
        if (!bEditingRule)
        {
            Status = LOCTEXT("NoRule", "先在规则库里选中一条规则");
            return FReply::Handled();
        }
        Request.Rules.Add(EditedRule);
        Request.Label = EditedRule.RuleId;
    }
    if (Scope == EAuditScope::RuleOnFolders || Scope == EAuditScope::Folders)
    {
        Request.FolderOverride = GetContentBrowserFolders();
        if (Request.FolderOverride.IsEmpty())
        {
            Status = LOCTEXT("NoFolders", "先在内容浏览器里选中文件夹");
            return FReply::Handled();
        }
    }
    switch (Scope)
    {
    case EAuditScope::Preview:
        Request.Kind = TEXT("preview");
        break;
    case EAuditScope::Rule:
        Request.Kind = TEXT("rule");
        break;
    case EAuditScope::RuleOnFolders:
        Request.Kind = TEXT("rule_on_folders");
        break;
    case EAuditScope::Folders:
        Request.Kind = TEXT("folders");
        Request.Rules = LibraryRules(FString(), FString());
        break;
    case EAuditScope::Selection:
        if (const FArtRuleSetEntry* Set = SelectedSetId.IsEmpty() ? nullptr : Library.GetSets().Find(SelectedSetId))
        {
            Request.Kind = TEXT("rule_set");
            Request.RuleSet = SelectedSetId;
            Request.Label = SelectedSetId;
            for (const FString& RuleId : Library.ExpandRuleSet(Set->Set))
            {
                Request.Rules.Add(Library.GetRules()[RuleId].Rule);
            }
        }
        else if (!SelectedGroup.IsEmpty())
        {
            Request.Kind = TEXT("rule_group");
            Request.Label = SelectedGroup;
            Request.Rules = LibraryRules(SelectedGroup, FString());
        }
        else
        {
            Status = LOCTEXT("NoSelection", "先在规则库树里选中一个规则集或规则组");
            return FReply::Handled();
        }
        break;
    case EAuditScope::RuleFolder:
        Request.Kind = TEXT("rule_folder");
        Request.Label = SelectedFolder;
        Request.Rules = LibraryRules(FString(), SelectedFolder);
        break;
    default:
        Request.Kind = TEXT("project");
        Request.Rules = LibraryRules(GroupFilter, FolderFilter);
        break;
    }
    if (Request.Rules.IsEmpty())
    {
        Status = LOCTEXT("NoRules", "这个范围里没有启用的规则");
        return FReply::Handled();
    }
    const bool bPreview = Scope == EAuditScope::Preview;
    LastResult = MakeShared<FArtAuditResult>(ArtAudit::Run(Request, Library, bPreview));
    Results->SetResult(LastResult, bPreview);
    Status = FText::Format(LOCTEXT("AuditDone", "{0}：{1} 条规则，匹配 {2} 个资源"), FText::FromString(Request.Kind),
                           FText::AsNumber(LastResult->Rules.Num()), FText::AsNumber(LastResult->Matched.Num()));
    return FReply::Handled();
}

void SArtAuditTab::OnAddWaiver(const FArtAuditIssue& Issue)
{
    if (!(bEditingRule && EditedRule.RuleId == Issue.RuleId))
    {
        const FArtRuleEntry* Entry = Library.GetRules().Find(Issue.RuleId);
        if (!Entry)
        {
            Status = FText::Format(LOCTEXT("WaiverNoRule", "规则 {0} 不在规则库里，无法加豁免"), FText::FromString(Issue.RuleId));
            return;
        }
        if (!ConfirmDiscard())
        {
            return;
        }
        ShowRule(Entry->Rule, Issue.RuleId, false);
        Tree->SelectRule(Issue.RuleId);
    }
    // Reason stays empty on purpose: saving fails validation until a person writes one.
    FArtWaiver Waiver;
    Waiver.Asset = PackageOf(Issue.AssetPath);
    Waiver.CheckId = Issue.CheckId;
    Waiver.By = FPlatformProcess::UserName();
    Waiver.Date = FDateTime::Now().ToString(TEXT("%Y-%m-%d"));
    EditedRule.Waivers.Add(MoveTemp(Waiver));
    ShowRule(EditedRule, LoadedRuleId, true);
    Status = FText::Format(LOCTEXT("WaiverAdded", "已给 {0} 加豁免：在“豁免”里填原因后保存"), FText::FromString(Issue.RuleId));
}

void SArtAuditTab::OnExport(bool bText, bool bIncludeWaived)
{
    if (!LastResult.IsValid())
    {
        return;
    }
    FString Dir = FPaths::Combine(Library.GetRoot(), TEXT(".."), TEXT("Reports"));
    FPaths::CollapseRelativeDirectories(Dir);
    FString Path;
    FString Error;
    if (!ArtAudit::Export(*LastResult, bIncludeWaived, bText, Dir, Path, Error))
    {
        FMessageDialog::Open(EAppMsgType::Ok, FText::Format(LOCTEXT("ExportFailed", "导出失败：{0}"), FText::FromString(Error)));
        return;
    }
    Status = FText::Format(LOCTEXT("Exported", "已导出 {0}"), FText::FromString(Path));
}

FText SArtAuditTab::GetStatusText() const
{
    const FText Root = FText::FromString(Library.GetRoot());
    if (bDirty)
    {
        return FText::Format(LOCTEXT("StatusDirty", "规则根 {0} ｜ {1} ｜ 未保存"), Root, Status);
    }
    return Status.IsEmpty() ? FText::Format(LOCTEXT("StatusRoot", "规则根 {0}"), Root)
                            : FText::Format(LOCTEXT("StatusMsg", "规则根 {0} ｜ {1}"), Root, Status);
}

FText SArtAuditTab::GetErrorsText() const
{
    const TArray<FString>& Errors = Library.GetErrors();
    if (Errors.IsEmpty())
    {
        return FText::GetEmpty();
    }
    return FText::Format(LOCTEXT("LoadErrors", "{0} 个问题（这些文件未加载）：\n{1}"),
                         FText::AsNumber(Errors.Num()), FText::FromString(FString::Join(Errors, TEXT("\n"))));
}

#undef LOCTEXT_NAMESPACE
