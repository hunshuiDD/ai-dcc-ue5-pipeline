#include "Import/ArtImportCheck.h"

#include "AssetCompilingManager.h"
#include "CoreGlobals.h"
#include "AssetRegistry/AssetRegistryModule.h"
#include "Audit/ArtAuditEngine.h"
#include "Editor.h"
#include "Factories/Factory.h"
#include "Framework/Application/SlateApplication.h"
#include "Framework/Notifications/NotificationManager.h"
#include "HAL/FileManager.h"
#include "InterchangeManager.h"
#include "Logging/MessageLog.h"
#include "MessageLogModule.h"
#include "Misc/App.h"
#include "Misc/FileHelper.h"
#include "Misc/MessageDialog.h"
#include "Misc/PackageName.h"
#include "Misc/Paths.h"
#include "Misc/SecureHash.h"
#include "Misc/UObjectToken.h"
#include "ObjectTools.h"
#include "Rules/ArtRuleJson.h"
#include "Settings/ArtPipelineSettings.h"
#include "Subsystems/ImportSubsystem.h"
#include "UObject/Package.h"
#include "Widgets/Notifications/SNotificationList.h"

#define LOCTEXT_NAMESPACE "ArtImportCheck"

namespace
{
const FName LogName(TEXT("ArtPipelineTools"));

TSet<FString> RuleIds(const FArtRuleLibrary& Library)
{
    TSet<FString> Ids;
    for (const auto& Pair : Library.GetRules()) { Ids.Add(Pair.Key); }
    return Ids;
}

TSharedRef<FJsonObject> CopyObject(const TSharedPtr<FJsonObject>& Source)
{
    const TSharedRef<FJsonObject> Copy = MakeShared<FJsonObject>();
    if (Source) { Copy->Values = Source->Values; }
    return Copy;
}

bool ClassAndNameMatch(const FArtRule& Rule, const FAssetData& Asset)
{
    UClass* Class = Rule.AssetClass.TryLoadClass<UObject>();
    const UClass* ActualClass = Asset.GetClass(EResolveClass::Yes);
    return Class && ActualClass && ActualClass->IsChildOf(Class) && (Rule.NamePatterns.IsEmpty()
        || Rule.NamePatterns.ContainsByPredicate([&Asset](const FString& Pattern)
        { return ArtRuleJson::WildcardMatch(Asset.AssetName.ToString(), Pattern); }));
}

FString RuleHash(const FArtRule& Rule)
{
    const FTCHARToUTF8 Text(*ArtRuleJson::Serialize(ArtRuleJson::RuleToJson(Rule)));
    uint8 Hash[FSHA1::DigestSize];
    FSHA1::HashBuffer(Text.Get(), Text.Length(), Hash);
    return BytesToHex(Hash, UE_ARRAY_COUNT(Hash)).ToLower();
}

bool WriteReport(const FArtAuditResult& Result, FString& OutPath)
{
    const FString Dir = FPaths::Combine(FPaths::ProjectDir(), TEXT("ArtPipeline/Reports"));
    if (!IFileManager::Get().MakeDirectory(*Dir, true)) { return false; }
    const TSharedRef<FJsonObject> Report = ArtAudit::MakeReport(Result, false);
    Report->SetStringField(TEXT("source"), TEXT("ue.import_check"));
    OutPath = FPaths::Combine(Dir, Result.RunId + TEXT(".validation_report.json"));
    // GUID run id plus exclusive create: never replace another check's report.
    return FFileHelper::SaveStringToFile(ArtRuleJson::Serialize(Report), *OutPath,
        FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM, &IFileManager::Get(), FILEWRITE_NoReplaceExisting);
}
}

namespace ArtImport
{
FString ActionToken(EArtImportAction Action)
{
    switch (Action)
    {
    case EArtImportAction::Popup: return TEXT("Popup");
    case EArtImportAction::Block: return TEXT("Block");
    default: return TEXT("MessageLog");
    }
}

TSharedRef<FJsonObject> ToJson(const FArtImportSettings& Settings)
{
    const TSharedRef<FJsonObject> Json = CopyObject(Settings.Source);
    Json->SetStringField(TEXT("schema"), ArtRuleJson::ImportCheckSchema);
    Json->SetBoolField(TEXT("enabled"), Settings.bEnabled);
    TArray<TSharedPtr<FJsonValue>> Entries;
    for (const FArtImportEntry& Entry : Settings.Entries)
    {
        const TSharedRef<FJsonObject> Row = CopyObject(Entry.Source);
        Row->SetStringField(TEXT("rule_id"), Entry.RuleId);
        Row->SetStringField(TEXT("action"), ActionToken(Entry.Action));
        Entries.Add(MakeShared<FJsonValueObject>(Row));
    }
    Json->SetArrayField(TEXT("entries"), Entries);
    return Json;
}

bool Parse(const TSharedPtr<FJsonObject>& Json, const TSet<FString>& KnownRules,
           FArtImportSettings& OutSettings, TArray<FString>& OutErrors)
{
    OutSettings = FArtImportSettings();
    OutErrors = ArtRuleJson::ValidateImportCheck(Json, &KnownRules);
    if (!OutErrors.IsEmpty()) { return false; }
    OutSettings.Source = Json;
    OutSettings.bEnabled = Json->GetBoolField(TEXT("enabled"));
    for (const TSharedPtr<FJsonValue>& Value : Json->GetArrayField(TEXT("entries")))
    {
        const TSharedPtr<FJsonObject> Row = Value->AsObject();
        FArtImportEntry Entry;
        Entry.RuleId = Row->GetStringField(TEXT("rule_id"));
        Entry.Source = Row;
        const FString Action = Row->GetStringField(TEXT("action"));
        Entry.Action = Action == TEXT("Block") ? EArtImportAction::Block
            : Action == TEXT("Popup") ? EArtImportAction::Popup : EArtImportAction::MessageLog;
        OutSettings.Entries.Add(MoveTemp(Entry));
    }
    return true;
}

EArtImportAction EffectiveAction(EArtImportAction Requested, const FArtRule& Rule, const FArtImportContext& Context,
                                const FArtRule* Child, bool bTrialIssue)
{
    if (Context.bUnattended || Context.bControlled) { return EArtImportAction::MessageLog; }
    if (Requested == EArtImportAction::Block)
    {
        if (!Rule.bActive || Rule.Policy == EArtRulePolicy::Observe || bTrialIssue
            || (Child && (!Child->bActive || Child->Policy == EArtRulePolicy::Observe))) { return EArtImportAction::MessageLog; }
        if (Context.bReimport || !Context.bProvenNew) { return EArtImportAction::Popup; }
    }
    return Requested;
}

void MergeContext(FArtImportContext& Into, const FArtImportContext& Incoming)
{
    Into.bReimport |= Incoming.bReimport;
    Into.bControlled |= Incoming.bControlled;
    Into.bUnattended |= Incoming.bUnattended;
    Into.bProvenNew = (Into.bProvenNew || Incoming.bProvenNew) && !Into.bReimport;
}
}

FArtImportCheck& FArtImportCheck::Get()
{
    static FArtImportCheck Instance;
    return Instance;
}

FString FArtImportCheck::GetSettingsPath() const
{
    return FPaths::Combine(FPaths::ProjectDir(), TEXT("ArtPipeline/import_check.json"));
}

void FArtImportCheck::Startup()
{
    check(IsInGameThread());
    if (TickHandle.IsValid() || !GEditor) { return; }
    UImportSubsystem* Import = GEditor->GetEditorSubsystem<UImportSubsystem>();
    if (!Import) { return; }
    Subsystem = Import;
    FModuleManager::LoadModuleChecked<FMessageLogModule>(TEXT("MessageLog"))
        .RegisterLogListing(LogName, LOCTEXT("LogTitle", "Art Pipeline"));
    Reload();
    PreHandle = Import->OnAssetPreImport.AddRaw(this, &FArtImportCheck::OnPreImport);
    PostHandle = Import->OnAssetPostImport.AddRaw(this, &FArtImportCheck::OnPostImport);
    ReimportHandle = Import->OnAssetReimport.AddRaw(this, &FArtImportCheck::OnReimport);
    TickHandle = FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateRaw(this, &FArtImportCheck::Tick));
}

void FArtImportCheck::Shutdown()
{
    if (UImportSubsystem* Import = Subsystem.Get())
    {
        Import->OnAssetPreImport.Remove(PreHandle);
        Import->OnAssetPostImport.Remove(PostHandle);
        Import->OnAssetReimport.Remove(ReimportHandle);
    }
    FTSTicker::GetCoreTicker().RemoveTicker(TickHandle);
    TickHandle.Reset();
    Subsystem.Reset();
    Pending.Empty();
    Before.Empty();
    ControlledDepth = 0;
    bControlledDrain = false;
    if (FModuleManager::Get().IsModuleLoaded(TEXT("MessageLog")))
    {
        FModuleManager::GetModuleChecked<FMessageLogModule>(TEXT("MessageLog")).UnregisterLogListing(LogName);
    }
}

void FArtImportCheck::Reload()
{
    Library.Load(GetDefault<UArtPipelineSettings>()->GetRulesRootDir());
    Settings = FArtImportSettings();
    Errors = Library.GetErrors();
    if (!IFileManager::Get().FileExists(*GetSettingsPath())) { return; }
    FString Text, Error;
    if (!FFileHelper::LoadFileToString(Text, *GetSettingsPath()))
    {
        Errors.Add(TEXT("cannot read ") + GetSettingsPath());
    }
    else
    {
        const TSharedPtr<FJsonObject> Json = ArtRuleJson::ParseObject(Text, Error);
        TArray<FString> ParseErrors;
        ArtImport::Parse(Json, RuleIds(Library), Settings, ParseErrors);
        if (!Error.IsEmpty()) { Errors.Add(Error); }
        Errors.Append(ParseErrors);
    }
    if (!Errors.IsEmpty())
    {
        Settings.bEnabled = false;
        FMessageLog(LogName).Error(FText::FromString(TEXT("导入检查已停用：") + FString::Join(Errors, TEXT("; "))));
    }
}

bool FArtImportCheck::Save(const FArtImportSettings& NewSettings, TArray<FString>& OutErrors)
{
    FArtRuleLibrary Current;
    Current.Load(GetDefault<UArtPipelineSettings>()->GetRulesRootDir());
    OutErrors = Current.GetErrors();
    const TSharedRef<FJsonObject> Json = ArtImport::ToJson(NewSettings);
    const TSet<FString> KnownRules = RuleIds(Current);
    OutErrors.Append(ArtRuleJson::ValidateImportCheck(Json, &KnownRules));
    if (!OutErrors.IsEmpty()) { return false; }
    const FString Path = GetSettingsPath();
    if (!IFileManager::Get().MakeDirectory(*FPaths::GetPath(Path), true)
        || !FFileHelper::SaveStringToFile(ArtRuleJson::Serialize(Json), *Path, FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM))
    {
        OutErrors.Add(TEXT("cannot write ") + Path);
        return false;
    }
    Reload();
    OutErrors = Errors;
    return OutErrors.IsEmpty();
}

void FArtImportCheck::BeginControlledImport()
{
    check(IsInGameThread());
    ++ControlledDepth;
    bControlledDrain = true;
    // Checks already queued in this call stack must also remain noninteractive.
    for (auto& Pair : Pending) { Pair.Value.bControlled = true; }
}

void FArtImportCheck::EndControlledImport()
{
    check(IsInGameThread());
    check(ControlledDepth > 0);
    --ControlledDepth;
    LastEventTime = FPlatformTime::Seconds();
}

void FArtImportCheck::OnPreImport(UFactory* Factory, UClass* Class, UObject* Parent, const FName& Name, const TCHAR* Type)
{
    check(IsInGameThread());
    if (!Parent || Name.IsNone() || !Settings.bEnabled) { return; }
    // A factory supplies the exact future outer/name. Reject existing disk packages as well as
    // loaded/registry objects; package presence alone is conservatively treated as existing.
    const FString Path = Parent->GetPathName() + TEXT(".") + Name.ToString();
    const FString Package = Parent->GetOutermost()->GetName();
    IAssetRegistry& Registry = FModuleManager::LoadModuleChecked<FAssetRegistryModule>(TEXT("AssetRegistry")).Get();
    FBeforeImport Snapshot;
    Snapshot.bAbsent = Parent->IsA<UPackage>() && Package.StartsWith(TEXT("/Game/"))
        && !Registry.IsLoadingAssets() && !FPackageName::DoesPackageExist(Package)
        && !StaticFindObject(UObject::StaticClass(), Parent, *Name.ToString())
        && !Registry.GetAssetByObjectPath(FSoftObjectPath(Path)).IsValid();
    Snapshot.bControlled = ControlledDepth > 0 || bControlledDrain;
    Snapshot.bUnattended = IsRunningCommandlet() || FApp::IsUnattended() || GIsRunningUnattendedScript;
    Snapshot.Time = FPlatformTime::Seconds();
    Snapshot.Factory = Factory;
    // Repeated pre-imports for one destination destroy confidence in a creation proof.
    if (Before.Contains(Path)) { Snapshot.bAbsent = false; }
    Before.Add(Path, Snapshot);
}

void FArtImportCheck::OnPostImport(UFactory* Factory, UObject* Object) { Enqueue(Object, false, Factory); }
void FArtImportCheck::OnReimport(UObject* Object) { Enqueue(Object, true); }

void FArtImportCheck::Enqueue(UObject* Object, bool bReimport, UFactory* Factory)
{
    check(IsInGameThread());
    if (!IsValid(Object) || !Object->IsAsset() || !Settings.bEnabled || !Errors.IsEmpty()) { return; }
    FArtImportContext Context;
    Context.bReimport = bReimport;
    Context.bControlled = ControlledDepth > 0 || bControlledDrain;
    Context.bUnattended = IsRunningCommandlet() || FApp::IsUnattended() || GIsRunningUnattendedScript;
    LastEventTime = FPlatformTime::Seconds();
    if (const FBeforeImport* Snapshot = Before.Find(Object->GetPathName()))
    {
        Context.bProvenNew = Factory && Snapshot->Factory.Get() == Factory && Snapshot->bAbsent
            && LastEventTime - Snapshot->Time < 300.0 && !bReimport;
        Context.bControlled |= Snapshot->bControlled;
        Context.bUnattended |= Snapshot->bUnattended;
        // The creation proof is single-use, bound to the factory that supplied its pre event.
        // A later unrelated import at the same path must not inherit it.
        Before.Remove(Object->GetPathName());
    }
    ArtImport::MergeContext(Pending.FindOrAdd(TWeakObjectPtr<UObject>(Object)), Context);
}

bool FArtImportCheck::Tick(float DeltaTime)
{
    if (bProcessing || UInterchangeManager::IsImporting() || ControlledDepth > 0) { return true; }
    // A quiet period coalesces the paired Interchange reimport/post-import broadcasts.
    if (FPlatformTime::Seconds() - LastEventTime < 0.1) { return true; }
    TGuardValue<bool> Processing(bProcessing, true);
    auto Batch = MoveTemp(Pending);
    Pending.Empty();
    if (!Batch.IsEmpty()) { Reload(); }
    if (Settings.bEnabled && Errors.IsEmpty())
    {
        for (const auto& Pair : Batch)
        {
            if (UObject* Object = Pair.Key.Get())
            {
                UObject* Objects[] = {Object};
                FAssetCompilingManager::Get().FinishCompilationForObjects(MakeArrayView(Objects));
                Check(Object, Pair.Value);
            }
        }
    }
    // Failed imports have no post callback; do not keep a stale creation proof indefinitely.
    for (auto It = Before.CreateIterator(); It; ++It)
    {
        if (FPlatformTime::Seconds() - It.Value().Time > 300.0) { It.RemoveCurrent(); }
    }
    if (Pending.IsEmpty() && FPlatformTime::Seconds() - LastEventTime > 1.0) { bControlledDrain = false; }
    return true;
}

void FArtImportCheck::Check(UObject* Object, const FArtImportContext& Context)
{
    FArtAuditResult Result;
    const FDateTime Now = FDateTime::UtcNow();
    Result.RunId = Now.ToString(TEXT("%Y%m%dT%H%M%SZ_")) + FGuid::NewGuid().ToString(EGuidFormats::Digits);
    Result.GeneratedAt = Now.ToString(TEXT("%Y-%m-%dT%H:%M:%S+00:00"));
    Result.Kind = TEXT("import_check");
    Result.Label = Object->GetPathName();
    EArtImportAction Combined = EArtImportAction::MessageLog;
    FString BlockDetails;
    const FAssetData Asset(Object);
    TSet<FSoftObjectPath> CheckedPaths;
    auto RecordChecked = [&Result, &CheckedPaths](const FAssetData& Checked)
    {
        if (!CheckedPaths.Contains(Checked.GetSoftObjectPath()))
        {
            CheckedPaths.Add(Checked.GetSoftObjectPath());
            Result.Matched.Add(Checked);
            ++Result.AssetsChecked;
        }
    };
    for (const FArtImportEntry& Entry : Settings.Entries)
    {
        const FArtRuleEntry* Found = Library.GetRules().Find(Entry.RuleId);
        if (!Found || !Found->Rule.bEnabled) { continue; }
        const FArtRule& Rule = Found->Rule;
        if (!ClassAndNameMatch(Rule, Asset)
            || !ArtRuleJson::InScope(Rule.IncludePaths, Rule.ExcludePaths, Rule.NamePatterns, Object->GetPathName())) { continue; }
        Result.Rules.Emplace(Rule.RuleId, RuleHash(Rule));
        const int32 Start = Result.Issues.Num();
        if (!Rule.bComposite)
        {
            ArtAudit::CheckAsset(Rule, Rule, FString(), Asset, Object, Result.Issues);
            RecordChecked(Asset);
        }
        else
        {
            for (const FAssetData& Related : ArtAudit::ExpandChain(Rule, {Asset}))
            {
                UObject* RelatedObject = Related.GetAsset();
                if (RelatedObject)
                {
                    UObject* Objects[] = {RelatedObject};
                    FAssetCompilingManager::Get().FinishCompilationForObjects(MakeArrayView(Objects));
                }
                for (const FString& ChildId : Rule.Children)
                {
                    const FArtRuleEntry* Child = Library.GetRules().Find(ChildId);
                    if (Child && Child->Rule.bEnabled && !Child->Rule.bComposite && ClassAndNameMatch(Child->Rule, Related))
                    {
                        // A failed load is passed to the audit reader, which reports unavailable
                        // properties/LOD data instead of silently accepting the dependency.
                        ArtAudit::CheckAsset(Rule, Child->Rule, ChildId + TEXT("/"), Related, RelatedObject, Result.Issues);
                        RecordChecked(Related);
                    }
                }
            }
        }
        bool bDowngraded = false;
        for (int32 Index = Start; Index < Result.Issues.Num(); ++Index)
        {
            const FArtAuditIssue& Issue = Result.Issues[Index];
            if (Issue.bWaived) { continue; }
            const FArtRule* CheckRule = &Rule;
            if (Rule.bComposite)
            {
                FString ChildId, CheckId;
                Issue.CheckId.Split(TEXT("/"), &ChildId, &CheckId);
                const FArtRuleEntry* Child = Library.GetRules().Find(ChildId);
                CheckRule = Child ? &Child->Rule : nullptr;
            }
            // Every rule in a composite path must permit enforcement. A child trial/Observe
            // failure cannot acquire delete permission from an Active + Enforce parent.
            const EArtImportAction Action = CheckRule
                ? ArtImport::EffectiveAction(Entry.Action, Rule, Context, CheckRule, Issue.bTrial)
                : EArtImportAction::MessageLog;
            bDowngraded |= Action != Entry.Action;
            const EMessageSeverity::Type Severity = Issue.Severity == TEXT("error") ? EMessageSeverity::Error
                : Issue.Severity == TEXT("warning") ? EMessageSeverity::Warning : EMessageSeverity::Info;
            FMessageLog(LogName).Message(Severity, FText::FromString(Issue.RuleId + TEXT(": ") + Issue.Message))
                ->AddToken(FUObjectToken::Create(FindObject<UObject>(nullptr, *Issue.AssetPath)));
            Combined = static_cast<EArtImportAction>(FMath::Max(static_cast<uint8>(Combined), static_cast<uint8>(Action)));
            BlockDetails += Issue.RuleId + TEXT(": ") + Issue.Message + TEXT("\n");
        }
        if (bDowngraded && Entry.Action == EArtImportAction::Block)
        {
            const FString Reason = Context.bControlled || Context.bUnattended ? TEXT("受控或无人值守导入，只写日志")
                : !Rule.bActive || Rule.Policy == EArtRulePolicy::Observe ? TEXT("Observe / 试运行规则，只写日志")
                : Rule.bComposite ? TEXT("组合规则子项为 Observe / 试运行或缺失，或导入身份不允许删除；已降级")
                : Context.bReimport ? TEXT("重导入保留原资产，不提供删除") : TEXT("缺少导入前新建证据，不提供删除");
            FMessageLog(LogName).Info(FText::FromString(Reason))->AddToken(FUObjectToken::Create(Object));
        }
    }
    LastReportPath.Empty();
    if (!WriteReport(Result, LastReportPath))
    {
        FMessageLog(LogName).Error(FText::FromString(TEXT("无法写入导入检查报告：") + LastReportPath));
        LastReportPath.Empty();
    }
    if (Combined == EArtImportAction::MessageLog || Context.bControlled || Context.bUnattended
        || !FSlateApplication::IsInitialized()) { return; }
    FNotificationInfo Notification(FText::FromString(TEXT("导入检查发现问题：") + Object->GetName()));
    Notification.ExpireDuration = 10.0f;
    Notification.HyperlinkText = LOCTEXT("ShowResults", "查看导入检查结果");
    Notification.Hyperlink = FSimpleDelegate::CreateLambda([] { FMessageLog(LogName).Open(); });
    FSlateNotificationManager::Get().AddNotification(Notification);
    if (Combined == EArtImportAction::Block && Context.bProvenNew && !Context.bReimport)
    {
        const FString Prompt = Object->GetPathName() + TEXT("\n\n") + BlockDetails
            + TEXT("\n删除刚导入的资产？将继续进入引擎的引用检查与删除确认。");
        if (FMessageDialog::Open(EAppMsgType::YesNo, FText::FromString(Prompt)) == EAppReturnType::Yes)
        {
            TArray<UObject*> Objects{Object};
            ObjectTools::DeleteObjects(Objects, true);
        }
    }
}

#undef LOCTEXT_NAMESPACE
