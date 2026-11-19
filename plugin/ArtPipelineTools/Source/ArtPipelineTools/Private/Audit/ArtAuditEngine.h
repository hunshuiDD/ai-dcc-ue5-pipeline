#pragma once

#include "AssetRegistry/AssetData.h"
#include "CoreMinimal.h"
#include "Dom/JsonObject.h"
#include "Rules/ArtRuleTypes.h"

class FArtRuleLibrary;

/** One row of the result table; becomes one validation_report v2 issue (docs/UE_EDITOR_PANEL_SPEC.md 8). */
struct FArtAuditIssue
{
    FString RuleId;
    /** <child_rule>/<check_id> for composite rules. */
    FString CheckId;
    FString Capability;
    /** error | warning | info */
    FString Severity;
    FString Category;
    FString Message;
    FString FixLevel;
    FString AssetPath;
    FString AssetClass;
    TSharedPtr<FJsonValue> Current;
    TSharedPtr<FJsonValue> Expected;
    bool bTrial = false;
    bool bWaived = false;
    FString WaiverReason;
};

/** What to audit (5.2): rule copies (an unsaved edited rule is fine) and optional folders replacing include_paths. */
struct FArtAuditRequest
{
    /** run.scope.kind: preview / rule / rule_on_folders / folders / rule_set / rule_group / rule_folder / project. */
    FString Kind;
    /** asset_name suffix: audit:<kind>:<label> (rule id, set id, group, folder). */
    FString Label;
    TArray<FArtRule> Rules;
    TArray<FString> FolderOverride;
    FString RuleSet;
};

struct FArtAuditResult
{
    FString RunId;
    FString GeneratedAt;
    FString Kind;
    FString Label;
    FString RuleSet;
    TArray<FString> Paths;
    /** rule_id -> sha1 of its saved JSON text. */
    TArray<TPair<FString, FString>> Rules;
    TArray<FAssetData> Matched;
    int32 AssetsChecked = 0;
    bool bCancelled = false;
    TArray<FArtAuditIssue> Issues;
};

namespace ArtAudit
{
    /** Assets a rule selects from the asset registry, without loading (5.3 step 1). Sorted by object path. */
    TArray<FAssetData> MatchAssets(const FArtRule& Rule, const TArray<FString>& FolderOverride);
    /** Composite roots plus everything reached through `chain` hard dependencies (3.5). */
    TArray<FAssetData> ExpandChain(const FArtRule& Composite, const TArray<FAssetData>& Roots);

    /**
     * Runs CheckRule's enabled checks on one asset. IssueRule owns the issues (rule_id, waivers, trial);
     * it differs from CheckRule only for a composite rule's children, whose check ids get CheckPrefix.
     */
    void CheckAsset(const FArtRule& IssueRule, const FArtRule& CheckRule, const FString& CheckPrefix,
                    const FAssetData& Asset, UObject* Object, TArray<FArtAuditIssue>& OutIssues);

    /** Preview lists matches only: nothing is loaded or checked. Cancellable through the slow-task dialog. */
    FArtAuditResult Run(const FArtAuditRequest& Request, const FArtRuleLibrary& Library, bool bPreviewOnly);

    /** validation_report v2. Waived issues are left out unless bIncludeWaived (summary counts what is included). */
    TSharedRef<FJsonObject> MakeReport(const FArtAuditResult& Result, bool bIncludeWaived);
    /** Line format of editor_bridge._format_report plus asset / check lines. */
    FString FormatText(const TSharedRef<FJsonObject>& Report, const FString& ReportPath);
    /** Writes <Dir>/<run_id>.validation_report.<json|txt>; never overwrites (adds _2, _3 ...). */
    bool Export(const FArtAuditResult& Result, bool bIncludeWaived, bool bText, const FString& Dir,
                FString& OutPath, FString& OutError);
}
