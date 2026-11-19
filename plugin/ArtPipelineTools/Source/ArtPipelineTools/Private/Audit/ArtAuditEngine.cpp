#include "Audit/ArtAuditEngine.h"

#include "AssetCompilingManager.h"
#include "AssetRegistry/AssetRegistryModule.h"
#include "Audit/ArtCapabilities.h"
#include "Engine/SkinnedAsset.h"
#include "Engine/StaticMesh.h"
#include "HAL/FileManager.h"
#include "Interfaces/IPluginManager.h"
#include "Misc/App.h"
#include "Misc/EngineVersion.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Misc/ScopedSlowTask.h"
#include "Misc/SecureHash.h"
#include "Rules/ArtRuleJson.h"
#include "Rules/ArtRuleLibrary.h"

#define LOCTEXT_NAMESPACE "ArtAuditEngine"

namespace
{
using FValuePtr = TSharedPtr<FJsonValue>;

IAssetRegistry& Registry()
{
    return FModuleManager::LoadModuleChecked<FAssetRegistryModule>(TEXT("AssetRegistry")).Get();
}

UClass* RuleClass(const FSoftClassPath& Path)
{
    UClass* Class = Path.IsNull() ? nullptr : Path.TryLoadClass<UObject>();
    return Class ? Class : UObject::StaticClass();
}

bool NameMatches(const TArray<FString>& Patterns, const FString& Name)
{
    return Patterns.IsEmpty()
        || Patterns.ContainsByPredicate([&Name](const FString& Pattern) { return ArtRuleJson::WildcardMatch(Name, Pattern); });
}

FString SeverityToken(EArtRuleSeverity Severity)
{
    return Severity == EArtRuleSeverity::Error ? TEXT("error") : TEXT("warning");
}

FString FixToken(EArtFixPolicy Policy)
{
    switch (Policy)
    {
    case EArtFixPolicy::AutoSafe:
        return TEXT("auto_safe");
    case EArtFixPolicy::Assisted:
        return TEXT("assisted");
    default:
        return TEXT("manual");
    }
}

/** Python str() of a value, as editor_bridge._display_value prints it. */
FString DisplayValue(const FValuePtr& Value)
{
    if (!Value.IsValid() || Value->IsNull())
    {
        return TEXT("None");
    }
    if (Value->Type == EJson::Boolean)
    {
        return Value->AsBool() ? TEXT("True") : TEXT("False");
    }
    if (Value->Type == EJson::String)
    {
        return Value->AsString();
    }
    return ArtRuleJson::SerializeValue(Value);
}

FString Today()
{
    return FDateTime::Now().ToString(TEXT("%Y-%m-%d"));
}

FString RuleSha1(const FArtRule& Rule)
{
    const FTCHARToUTF8 Utf8(*ArtRuleJson::Serialize(ArtRuleJson::RuleToJson(Rule)));
    return FSHA1::HashBuffer(Utf8.Get(), Utf8.Length()).ToString().ToLower();
}

/** Waiver match (5.3 step 4): asset by package or object path (wildcards), check id or *, not expired. */
const FArtWaiver* FindWaiver(const FArtRule& Rule, const FString& AssetPath, const FString& CheckId)
{
    FString Package = AssetPath;
    int32 Dot = INDEX_NONE;
    if (Package.FindChar(TEXT('.'), Dot))
    {
        Package.LeftInline(Dot);
    }
    const FString Now = Today();
    return Rule.Waivers.FindByPredicate([&](const FArtWaiver& Waiver)
    {
        const bool bAsset = ArtRuleJson::WildcardMatch(Package, Waiver.Asset) || ArtRuleJson::WildcardMatch(AssetPath, Waiver.Asset);
        const bool bCheck = Waiver.CheckId == TEXT("*") || Waiver.CheckId == CheckId;
        const bool bLive = Waiver.Expires.IsEmpty() || Waiver.Expires >= Now;
        return bAsset && bCheck && bLive;
    });
}

/** Builds an issue with the rule's severity / trial / waiver applied. */
FArtAuditIssue MakeIssue(const FArtRule& IssueRule, const FArtRule& CheckRule, const FAssetData& Asset,
                         const FString& CheckId, const FString& Capability, EArtCheckSeverity CheckSeverity,
                         EArtFixPolicy Fix, const FString& Message, FValuePtr Current, FValuePtr Expected)
{
    FArtAuditIssue Issue;
    Issue.RuleId = IssueRule.RuleId;
    Issue.CheckId = CheckId;
    Issue.Capability = Capability;
    Issue.Category = Capability.Contains(TEXT(".")) ? Capability.Left(Capability.Find(TEXT("."))).ToLower() : Capability.ToLower();
    Issue.Message = Message;
    Issue.FixLevel = FixToken(Fix);
    Issue.AssetPath = Asset.GetObjectPathString();
    Issue.AssetClass = Asset.AssetClassPath.ToString();
    Issue.Current = Current.IsValid() ? Current : MakeShared<FJsonValueNull>();
    Issue.Expected = Expected.IsValid() ? Expected : MakeShared<FJsonValueNull>();
    switch (CheckSeverity)
    {
    case EArtCheckSeverity::Error:
        Issue.Severity = TEXT("error");
        break;
    case EArtCheckSeverity::Warning:
        Issue.Severity = TEXT("warning");
        break;
    case EArtCheckSeverity::Info:
        Issue.Severity = TEXT("info");
        break;
    default:
        Issue.Severity = SeverityToken(CheckRule.Severity);
        break;
    }
    // Trial run (3.3): any inactive rule in the path reports info only.
    if (!IssueRule.bActive || !CheckRule.bActive)
    {
        Issue.Severity = TEXT("info");
        Issue.bTrial = true;
    }
    if (const FArtWaiver* Waiver = FindWaiver(IssueRule, Issue.AssetPath, CheckId))
    {
        Issue.bWaived = true;
        Issue.WaiverReason = Waiver->Reason;
    }
    return Issue;
}

bool CheckNeedsLoad(const FArtCheck& Check)
{
    if (FArtCapabilityRegistry::IsPropertyCapability(Check.Capability))
    {
        return true;
    }
    const FArtCapabilityDesc* Desc = FArtCapabilityRegistry::Get().Find(Check.Capability);
    return Desc && Desc->bNeedsLoad;
}

bool RuleNeedsLoad(const FArtRule& Rule)
{
    return Rule.Checks.ContainsByPredicate([](const FArtCheck& Check) { return Check.bEnabled && CheckNeedsLoad(Check); });
}

TSharedRef<FJsonObject> IssueToJson(const FArtAuditIssue& Issue)
{
    // Key order follows shared/contracts.py make_issue, then the v2 fields.
    TSharedRef<FJsonObject> Out = MakeShared<FJsonObject>();
    Out->SetStringField(TEXT("rule_id"), Issue.RuleId);
    Out->SetStringField(TEXT("severity"), Issue.Severity);
    Out->SetStringField(TEXT("category"), Issue.Category);
    Out->SetStringField(TEXT("message"), Issue.Message);
    Out->SetField(TEXT("current_value"), Issue.Current);
    Out->SetField(TEXT("expected_value"), Issue.Expected);
    Out->SetStringField(TEXT("fix_level"), Issue.FixLevel);
    Out->SetStringField(TEXT("asset_path"), Issue.AssetPath);
    Out->SetStringField(TEXT("asset_class"), Issue.AssetClass);
    Out->SetStringField(TEXT("check_id"), Issue.CheckId);
    Out->SetStringField(TEXT("capability"), Issue.Capability);
    if (Issue.bWaived)
    {
        Out->SetBoolField(TEXT("waived"), true);
        Out->SetStringField(TEXT("waiver_reason"), Issue.WaiverReason);
    }
    if (Issue.bTrial)
    {
        Out->SetBoolField(TEXT("trial"), true);
    }
    return Out;
}

TArray<FValuePtr> Strings(const TArray<FString>& Items)
{
    TArray<FValuePtr> Out;
    for (const FString& Item : Items)
    {
        Out.Add(MakeShared<FJsonValueString>(Item));
    }
    return Out;
}

FString PluginVersion()
{
    const TSharedPtr<IPlugin> Plugin = IPluginManager::Get().FindPlugin(TEXT("ArtPipelineTools"));
    return Plugin.IsValid() ? Plugin->GetDescriptor().VersionName : FString();
}
}

namespace ArtAudit
{
TArray<FAssetData> MatchAssets(const FArtRule& Rule, const TArray<FString>& FolderOverride)
{
    const TArray<FString> Includes = FolderOverride.Num() > 0 ? FolderOverride
        : Rule.IncludePaths.Num() > 0 ? Rule.IncludePaths : TArray<FString>{TEXT("/Game")};
    FARFilter Filter;
    Filter.ClassPaths.Add(RuleClass(Rule.AssetClass)->GetClassPathName());
    Filter.bRecursiveClasses = true;
    Filter.bRecursivePaths = true;
    for (const FString& Path : Includes)
    {
        Filter.PackagePaths.Add(FName(Path));
    }
    TArray<FAssetData> Found;
    Registry().GetAssets(Filter, Found);

    TArray<FAssetData> Out;
    for (const FAssetData& Asset : Found)
    {
        if (ArtRuleJson::InScope(Includes, Rule.ExcludePaths, Rule.NamePatterns, Asset.GetObjectPathString()))
        {
            Out.Add(Asset);
        }
    }
    Out.Sort([](const FAssetData& A, const FAssetData& B) { return A.GetObjectPathString() < B.GetObjectPathString(); });
    return Out;
}

TArray<FAssetData> ExpandChain(const FArtRule& Composite, const TArray<FAssetData>& Roots)
{
    IAssetRegistry& AssetRegistry = Registry();
    TArray<FAssetData> All = Roots;
    TSet<FSoftObjectPath> Seen;
    for (const FAssetData& Root : Roots)
    {
        Seen.Add(Root.GetSoftObjectPath());
    }
    TArray<FAssetData> Level = Roots;
    for (const FArtChainStep& Step : Composite.Chain)
    {
        const UClass* StepClass = RuleClass(Step.Class);
        TArray<FAssetData> Next;
        for (const FAssetData& Asset : Level)
        {
            TArray<FName> Dependencies;
            AssetRegistry.GetDependencies(Asset.PackageName, Dependencies, UE::AssetRegistry::EDependencyCategory::Package,
                                          UE::AssetRegistry::FDependencyQuery(UE::AssetRegistry::EDependencyQuery::Hard));
            for (const FName& Package : Dependencies)
            {
                TArray<FAssetData> InPackage;
                AssetRegistry.GetAssetsByPackageName(Package, InPackage);
                for (const FAssetData& Dependency : InPackage)
                {
                    const UClass* Class = Dependency.GetClass(EResolveClass::Yes);
                    if (Class && Class->IsChildOf(StepClass) && !Seen.Contains(Dependency.GetSoftObjectPath()))
                    {
                        Seen.Add(Dependency.GetSoftObjectPath());
                        Next.Add(Dependency);
                    }
                }
            }
        }
        All.Append(Next);
        Level = MoveTemp(Next);
    }
    return All;
}

void CheckAsset(const FArtRule& IssueRule, const FArtRule& CheckRule, const FString& CheckPrefix,
                const FAssetData& Asset, UObject* Object, TArray<FArtAuditIssue>& OutIssues)
{
    const UClass* AssetClass = Object ? Object->GetClass() : Asset.GetClass(EResolveClass::Yes);
    for (const FArtCheck& Check : CheckRule.Checks)
    {
        if (!Check.bEnabled)
        {
            continue;
        }
        const FString CheckId = CheckPrefix + Check.CheckId;
        auto Report = [&](const FString& Message, FValuePtr Current, FValuePtr Expected)
        {
            OutIssues.Add(MakeIssue(IssueRule, CheckRule, Asset, CheckId, Check.Capability, Check.Severity,
                                    Check.FixPolicy, Check.Message.IsEmpty() ? Message : Check.Message + TEXT("（") + Message + TEXT("）"),
                                    MoveTemp(Current), MoveTemp(Expected)));
        };

        FString ParseError;
        const FValuePtr Expected = ArtRuleJson::ParseValue(Check.ValueJson, ParseError);
        if (!ParseError.IsEmpty())
        {
            Report(FString::Printf(TEXT("阈值不是合法 JSON：%s"), *ParseError), nullptr, nullptr);
            continue;
        }

        const bool bProperty = FArtCapabilityRegistry::IsPropertyCapability(Check.Capability);
        const FArtCapabilityDesc* Desc = bProperty ? nullptr : FArtCapabilityRegistry::Get().Find(Check.Capability);
        if (!bProperty && !Desc)
        {
            Report(FString::Printf(TEXT("未知能力 %s"), *Check.Capability), nullptr, Expected);
            continue;
        }
        if (Desc && AssetClass && !AssetClass->IsChildOf(Desc->Class))
        {
            Report(FString::Printf(TEXT("能力 %s 不适用于 %s"), *Check.Capability, *AssetClass->GetName()), nullptr, Expected);
            continue;
        }

        // LOD capabilities: no target = LOD0, all_lods = every LOD checked separately.
        TArray<FString> Targets{Check.Target};
        if (Desc && Desc->NumLods)
        {
            if (Check.Target.IsEmpty())
            {
                Targets = {TEXT("LOD0")};
            }
            else if (Check.Target == TEXT("all_lods"))
            {
                const int32 Count = Desc->NumLods(Object);
                if (Count == 0)
                {
                    Report(TEXT("资源没有 LOD"), nullptr, Expected);
                    continue;
                }
                Targets.Reset();
                for (int32 Lod = 0; Lod < Count; ++Lod)
                {
                    Targets.Add(FString::Printf(TEXT("LOD%d"), Lod));
                }
            }
        }

        for (const FString& Target : Targets)
        {
            const FArtCapResult Read = bProperty
                ? FArtCapabilityRegistry::ReadPropertyPath(Object, Check.Capability.RightChop(5))
                : Desc->Read(FArtCapContext{Asset, Object, Target});
            const FString Label = Target.IsEmpty() ? Check.Capability : FString::Printf(TEXT("%s[%s]"), *Check.Capability, *Target);
            if (!Read.Error.IsEmpty())
            {
                Report(FString::Printf(TEXT("%s 读取失败：%s"), *Label, *Read.Error), nullptr, Expected);
                continue;
            }
            bool bPassed = false;
            FString CompareError;
            const FString Op = ArtRuleJson::OpToken(Check.Op);
            if (!ArtRuleJson::Compare(Op, Read.Value, Expected, bPassed, CompareError))
            {
                Report(FString::Printf(TEXT("%s 无法比较：%s"), *Label, *CompareError), Read.Value, Expected);
            }
            else if (!bPassed)
            {
                Report(FString::Printf(TEXT("%s = %s，要求 %s %s"), *Label, *DisplayValue(Read.Value), *Op,
                                       Expected.IsValid() ? *DisplayValue(Expected) : TEXT("")),
                       Read.Value, Expected);
            }
        }
    }
}

FArtAuditResult Run(const FArtAuditRequest& Request, const FArtRuleLibrary& Library, bool bPreviewOnly)
{
    FArtAuditResult Result;
    const FDateTime Now = FDateTime::UtcNow();
    Result.RunId = Now.ToString(TEXT("%Y%m%dT%H%M%SZ"));
    Result.GeneratedAt = Now.ToString(TEXT("%Y-%m-%dT%H:%M:%S+00:00"));
    Result.Kind = Request.Kind;
    Result.Label = Request.Label;
    Result.RuleSet = Request.RuleSet;
    Result.Paths = Request.FolderOverride;

    struct FItem
    {
        const FArtRule* IssueRule;
        const FArtRule* CheckRule;
        FString Prefix;
    };
    TArray<TArray<FItem>> Items;
    TMap<FSoftObjectPath, int32> IndexOf;
    auto Add = [&](const FAssetData& Asset, FItem Item)
    {
        const FSoftObjectPath Path = Asset.GetSoftObjectPath();
        int32* Index = IndexOf.Find(Path);
        if (!Index)
        {
            Index = &IndexOf.Add(Path, Result.Matched.Add(Asset));
            Items.AddDefaulted();
        }
        Items[*Index].Add(MoveTemp(Item));
    };

    for (const FArtRule& Rule : Request.Rules)
    {
        if (!Rule.bEnabled)
        {
            continue;
        }
        Result.Rules.Emplace(Rule.RuleId, RuleSha1(Rule));
        const TArray<FAssetData> Roots = MatchAssets(Rule, Request.FolderOverride);
        if (!Rule.bComposite)
        {
            for (const FAssetData& Asset : Roots)
            {
                Add(Asset, FItem{&Rule, &Rule, FString()});
            }
            continue;
        }
        // Composite (3.5): children filter by their class and names only, not their folders.
        const TArray<FAssetData> Expanded = ExpandChain(Rule, Roots);
        for (const FString& ChildId : Rule.Children)
        {
            const FArtRuleEntry* Child = Library.GetRules().Find(ChildId);
            if (!Child || !Child->Rule.bEnabled || Child->Rule.bComposite)
            {
                continue;
            }
            const UClass* ChildClass = RuleClass(Child->Rule.AssetClass);
            for (const FAssetData& Asset : Expanded)
            {
                const UClass* Class = Asset.GetClass(EResolveClass::Yes);
                if (Class && Class->IsChildOf(ChildClass) && NameMatches(Child->Rule.NamePatterns, Asset.AssetName.ToString()))
                {
                    Add(Asset, FItem{&Rule, &Child->Rule, ChildId + TEXT("/")});
                }
            }
        }
    }
    if (bPreviewOnly)
    {
        return Result;
    }

    // 5.3: game thread, loads only what a check needs, GC every 50 loads, cancellable.
    FScopedSlowTask Task(static_cast<float>(Result.Matched.Num()), LOCTEXT("Auditing", "资源审查中…"));
    Task.MakeDialog(true);
    int32 LoadedSinceGC = 0;
    for (int32 Index = 0; Index < Result.Matched.Num(); ++Index)
    {
        if (Task.ShouldCancel())
        {
            Result.bCancelled = true;
            break;
        }
        const FAssetData& Asset = Result.Matched[Index];
        Task.EnterProgressFrame(1.0f, FText::FromName(Asset.AssetName));

        UObject* Object = nullptr;
        if (Items[Index].ContainsByPredicate([](const FItem& Item) { return RuleNeedsLoad(*Item.CheckRule); }))
        {
            Object = Asset.GetAsset();
            if (!Object)
            {
                for (const FItem& Item : Items[Index])
                {
                    Result.Issues.Add(MakeIssue(*Item.IssueRule, *Item.CheckRule, Asset, Item.Prefix + TEXT("load"), TEXT("Core.Load"),
                                                EArtCheckSeverity::Inherit, EArtFixPolicy::Manual, TEXT("资源无法加载"), nullptr, nullptr));
                }
                ++Result.AssetsChecked;
                continue;
            }
            ++LoadedSinceGC;
            if (Object->IsA<UStaticMesh>() || Object->IsA<USkinnedAsset>())
            {
                // Async mesh builds would otherwise report stale render data (4.3).
                FAssetCompilingManager::Get().FinishCompilationForObjects(MakeArrayView(&Object, 1));
            }
        }
        for (const FItem& Item : Items[Index])
        {
            CheckAsset(*Item.IssueRule, *Item.CheckRule, Item.Prefix, Asset, Object, Result.Issues);
        }
        ++Result.AssetsChecked;
        if (LoadedSinceGC >= 50)
        {
            CollectGarbage(GARBAGE_COLLECTION_KEEPFLAGS);
            LoadedSinceGC = 0;
        }
    }
    return Result;
}

TSharedRef<FJsonObject> MakeReport(const FArtAuditResult& Result, bool bIncludeWaived)
{
    int32 Counts[3] = {0, 0, 0};
    int32 Waived = 0;
    TArray<FValuePtr> Issues;
    for (const FArtAuditIssue& Issue : Result.Issues)
    {
        if (Issue.bWaived && !bIncludeWaived)
        {
            continue;
        }
        Issues.Add(MakeShared<FJsonValueObject>(IssueToJson(Issue)));
        if (Issue.bWaived)
        {
            ++Waived;
            continue;
        }
        ++Counts[Issue.Severity == TEXT("error") ? 0 : Issue.Severity == TEXT("warning") ? 1 : 2];
    }

    TSharedRef<FJsonObject> Summary = MakeShared<FJsonObject>();
    Summary->SetNumberField(TEXT("error"), Counts[0]);
    Summary->SetNumberField(TEXT("warning"), Counts[1]);
    Summary->SetNumberField(TEXT("info"), Counts[2]);
    Summary->SetNumberField(TEXT("total"), Counts[0] + Counts[1] + Counts[2]);
    if (Waived > 0)
    {
        Summary->SetNumberField(TEXT("waived"), Waived);
    }

    TSharedRef<FJsonObject> Scope = MakeShared<FJsonObject>();
    Scope->SetStringField(TEXT("kind"), Result.Kind);
    TArray<FString> RuleIds;
    TArray<FValuePtr> RuleHashes;
    for (const TPair<FString, FString>& Rule : Result.Rules)
    {
        RuleIds.Add(Rule.Key);
        TSharedRef<FJsonObject> Entry = MakeShared<FJsonObject>();
        Entry->SetStringField(TEXT("rule_id"), Rule.Key);
        Entry->SetStringField(TEXT("sha1"), Rule.Value);
        RuleHashes.Add(MakeShared<FJsonValueObject>(Entry));
    }
    Scope->SetArrayField(TEXT("rules"), Strings(RuleIds));
    Scope->SetArrayField(TEXT("paths"), Strings(Result.Paths));
    Scope->SetField(TEXT("rule_set"), Result.RuleSet.IsEmpty() ? FValuePtr(MakeShared<FJsonValueNull>())
                                                                : FValuePtr(MakeShared<FJsonValueString>(Result.RuleSet)));

    TSharedRef<FJsonObject> Run = MakeShared<FJsonObject>();
    Run->SetStringField(TEXT("run_id"), Result.RunId);
    Run->SetStringField(TEXT("tool"), TEXT("ArtPipelineTools"));
    Run->SetStringField(TEXT("tool_version"), PluginVersion());
    Run->SetStringField(TEXT("engine_version"), FEngineVersion::Current().ToString());
    Run->SetStringField(TEXT("project"), FApp::GetProjectName());
    Run->SetObjectField(TEXT("scope"), Scope);
    Run->SetArrayField(TEXT("rules"), RuleHashes);
    Run->SetNumberField(TEXT("assets_matched"), Result.Matched.Num());
    Run->SetNumberField(TEXT("assets_checked"), Result.AssetsChecked);
    Run->SetBoolField(TEXT("cancelled"), Result.bCancelled);
    Run->SetBoolField(TEXT("include_waived"), bIncludeWaived);

    const FString Name = Result.Label.IsEmpty() ? TEXT("audit:") + Result.Kind
                                                 : FString::Printf(TEXT("audit:%s:%s"), *Result.Kind, *Result.Label);

    // Key order follows shared/contracts.py make_report.
    TSharedRef<FJsonObject> Report = MakeShared<FJsonObject>();
    Report->SetNumberField(TEXT("schema_version"), 2);
    Report->SetStringField(TEXT("asset_name"), Name);
    Report->SetStringField(TEXT("source"), TEXT("ue.rule_audit"));
    Report->SetStringField(TEXT("platform"), TEXT("ue"));
    Report->SetStringField(TEXT("generated_at"), Result.GeneratedAt);
    Report->SetBoolField(TEXT("passed"), Counts[0] == 0);
    Report->SetObjectField(TEXT("summary"), Summary);
    Report->SetArrayField(TEXT("issues"), Issues);
    Report->SetObjectField(TEXT("metadata"), MakeShared<FJsonObject>());
    Report->SetObjectField(TEXT("run"), Run);
    return Report;
}

FString FormatText(const TSharedRef<FJsonObject>& Report, const FString& ReportPath)
{
    const TSharedPtr<FJsonObject> Summary = Report->GetObjectField(TEXT("summary"));
    TArray<FString> Lines{
        TEXT("Report: ") + ReportPath,
        TEXT("Asset: ") + Report->GetStringField(TEXT("asset_name")),
        TEXT("Platform: ") + Report->GetStringField(TEXT("platform")),
        TEXT("Source: ") + Report->GetStringField(TEXT("source")),
        FString::Printf(TEXT("Errors %d / Warnings %d / Info %d / Total %d"),
                        Summary->GetIntegerField(TEXT("error")), Summary->GetIntegerField(TEXT("warning")),
                        Summary->GetIntegerField(TEXT("info")), Summary->GetIntegerField(TEXT("total")))};
    if (Summary->HasField(TEXT("waived")))
    {
        Lines.Last() += FString::Printf(TEXT(" / Waived %d"), Summary->GetIntegerField(TEXT("waived")));
    }
    for (const FValuePtr& Value : Report->GetArrayField(TEXT("issues")))
    {
        const TSharedPtr<FJsonObject> Issue = Value->AsObject();
        Lines.Add(FString::Printf(TEXT("[%s] %s: %s"), *Issue->GetStringField(TEXT("severity")).ToUpper(),
                                  *Issue->GetStringField(TEXT("rule_id")), *Issue->GetStringField(TEXT("message"))));
        Lines.Add(FString::Printf(TEXT("  Asset: %s  Check: %s"), *Issue->GetStringField(TEXT("asset_path")),
                                  *Issue->GetStringField(TEXT("check_id"))));
        Lines.Add(FString::Printf(TEXT("  Current: %s -> Expected: %s"), *DisplayValue(Issue->TryGetField(TEXT("current_value"))),
                                  *DisplayValue(Issue->TryGetField(TEXT("expected_value")))));
        Lines.Add(TEXT("  Fix Level: ") + Issue->GetStringField(TEXT("fix_level")));
        if (Issue->HasField(TEXT("waived")))
        {
            Lines.Add(TEXT("  Waived: ") + Issue->GetStringField(TEXT("waiver_reason")));
        }
    }
    return FString::Join(Lines, TEXT("\n")) + TEXT("\n");
}

bool Export(const FArtAuditResult& Result, bool bIncludeWaived, bool bText, const FString& Dir, FString& OutPath, FString& OutError)
{
    if (!IFileManager::Get().MakeDirectory(*Dir, true))
    {
        OutError = FString::Printf(TEXT("cannot create %s"), *Dir);
        return false;
    }
    const TCHAR* Extension = bText ? TEXT("txt") : TEXT("json");
    OutPath = FPaths::Combine(Dir, FString::Printf(TEXT("%s.validation_report.%s"), *Result.RunId, Extension));
    for (int32 Suffix = 2; IFileManager::Get().FileExists(*OutPath); ++Suffix)
    {
        OutPath = FPaths::Combine(Dir, FString::Printf(TEXT("%s_%d.validation_report.%s"), *Result.RunId, Suffix, Extension));
    }
    const TSharedRef<FJsonObject> Report = MakeReport(Result, bIncludeWaived);
    const FString Text = bText ? FormatText(Report, OutPath) : ArtRuleJson::Serialize(Report);
    if (!FFileHelper::SaveStringToFile(Text, *OutPath, FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM))
    {
        OutError = FString::Printf(TEXT("cannot write %s"), *OutPath);
        return false;
    }
    return true;
}
}

#undef LOCTEXT_NAMESPACE
