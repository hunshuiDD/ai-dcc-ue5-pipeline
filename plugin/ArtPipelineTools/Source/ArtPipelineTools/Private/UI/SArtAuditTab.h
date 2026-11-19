#pragma once

#include "CoreMinimal.h"
#include "Rules/ArtRuleLibrary.h"
#include "Rules/ArtRuleTypes.h"
#include "Widgets/SCompoundWidget.h"

class IStructureDetailsView;
class SArtAuditResults;
class SArtCapabilityCatalog;
class SArtRuleTree;
struct FArtAuditIssue;
struct FArtAuditResult;
struct FArtCapabilityDesc;
struct FArtRuleTreeItem;

/**
 * 资源审查 tab (docs/UE_EDITOR_PANEL_SPEC.md 5): rule library tree, rule details editing,
 * capability catalog, audit bar and result table.
 */
class SArtAuditTab : public SCompoundWidget
{
public:
    SLATE_BEGIN_ARGS(SArtAuditTab) {}
    SLATE_END_ARGS()

    void Construct(const FArguments& InArgs);

private:
    /** Audit bar scopes (5.2). */
    enum class EAuditScope : uint8
    {
        Preview,
        Rule,
        RuleOnFolders,
        Folders,
        Selection,
        RuleFolder,
        Project
    };

    TSharedRef<SWidget> MakeToolbar();
    TSharedRef<SWidget> MakeAuditBar();
    void ReloadLibrary(const FString& SelectRuleId);
    void RefreshFilterOptions();
    void OnTreeItemSelected(TSharedPtr<FArtRuleTreeItem> Item);
    bool ConfirmDiscard() const;
    void ShowRule(const FArtRule& Rule, const FString& LoadedRuleId, bool bDirty);
    void ClearDetails();

    FReply OnNewRule(bool bComposite);
    FReply OnCopyRule();
    FReply OnSaveRule();
    FReply OnReload();
    FReply OnDeleteRule();
    FReply OnAddMeshMaterialChain();
    void OnCapabilityChosen(const FArtCapabilityDesc& Desc);

    FReply OnAudit(EAuditScope Scope);
    /** Enabled library rules, optionally limited to a group and a rule folder (with its subfolders). */
    TArray<FArtRule> LibraryRules(const FString& Group, const FString& Folder) const;
    TArray<FString> GetContentBrowserFolders() const;
    void OnAddWaiver(const FArtAuditIssue& Issue);
    void OnExport(bool bText, bool bIncludeWaived);

    bool HasRule() const { return bEditingRule; }
    bool IsEditingEnabled() const { return bEditingRule; }
    FText GetStatusText() const;
    FText GetErrorsText() const;

    FArtRuleLibrary Library;
    TSharedPtr<SArtRuleTree> Tree;
    TSharedPtr<IStructureDetailsView> Details;
    TSharedPtr<SArtCapabilityCatalog> Catalog;
    TSharedPtr<SArtAuditResults> Results;
    TSharedPtr<FArtAuditResult> LastResult;

    /** Audit bar filter combos; an empty string = all. */
    TArray<TSharedPtr<FString>> GroupOptions;
    TArray<TSharedPtr<FString>> FolderOptions;
    FString GroupFilter;
    FString FolderFilter;

    /** Edited in place by the details view through a non-owning FStructOnScope. */
    FArtRule EditedRule;
    FArtRuleSet ShownSet;
    /** Id the edited rule was loaded under; empty for a new, unsaved rule. */
    FString LoadedRuleId;
    FString SelectedFolder;
    /** Last rule set or group picked in the tree (the other one is empty), for 检查选中分组. */
    FString SelectedSetId;
    FString SelectedGroup;
    bool bEditingRule = false;
    bool bDirty = false;
    FText Status;
};
