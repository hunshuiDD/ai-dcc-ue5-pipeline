#pragma once

#include "CoreMinimal.h"
#include "Containers/Ticker.h"
#include "Rules/ArtRuleLibrary.h"

class UFactory;
class UImportSubsystem;

enum class EArtImportAction : uint8 { MessageLog, Popup, Block };

struct FArtImportEntry
{
    FString RuleId;
    EArtImportAction Action = EArtImportAction::MessageLog;
    TSharedPtr<FJsonObject> Source;
};

struct FArtImportSettings
{
    bool bEnabled = false;
    TArray<FArtImportEntry> Entries;
    TSharedPtr<FJsonObject> Source;
};

/** A post-import callback alone never proves creation. */
struct FArtImportContext
{
    bool bProvenNew = false;
    bool bReimport = false;
    bool bControlled = false;
    bool bUnattended = false;
};

namespace ArtImport
{
    FString ActionToken(EArtImportAction Action);
    TSharedRef<FJsonObject> ToJson(const FArtImportSettings& Settings);
    /** Invalid documents leave OutSettings disabled and empty. */
    bool Parse(const TSharedPtr<FJsonObject>& Json, const TSet<FString>& KnownRules,
               FArtImportSettings& OutSettings, TArray<FString>& OutErrors);
    EArtImportAction EffectiveAction(EArtImportAction Requested, const FArtRule& Rule, const FArtImportContext& Context,
                                    const FArtRule* Child = nullptr, bool bTrialIssue = false);
    /** Reimport/controlled evidence can only become stronger across duplicate callbacks. */
    void MergeContext(FArtImportContext& Into, const FArtImportContext& Incoming);
}

/** Module-owned editor service. Game thread only; opening a tab does not own the hook lifetime. */
class FArtImportCheck
{
public:
    static FArtImportCheck& Get();
    void Startup();
    void Shutdown();
    void Reload();
    bool Save(const FArtImportSettings& Settings, TArray<FString>& OutErrors);
    const FArtImportSettings& GetSettings() const { return Settings; }
    const TArray<FString>& GetErrors() const { return Errors; }
    FString GetSettingsPath() const;
    const FString& GetLastReportPath() const { return LastReportPath; }
    void BeginControlledImport();
    void EndControlledImport();

private:
    void OnPreImport(UFactory* Factory, UClass* Class, UObject* Parent, const FName& Name, const TCHAR* Type);
    void OnPostImport(UFactory* Factory, UObject* Object);
    void OnReimport(UObject* Object);
    void Enqueue(UObject* Object, bool bReimport, UFactory* Factory = nullptr);
    bool Tick(float DeltaTime);
    void Check(UObject* Object, const FArtImportContext& Context);

    struct FBeforeImport
    {
        bool bAbsent = false;
        bool bControlled = false;
        bool bUnattended = false;
        double Time = 0;
        TWeakObjectPtr<UFactory> Factory;
    };
    TWeakObjectPtr<UImportSubsystem> Subsystem;
    FDelegateHandle PreHandle, PostHandle, ReimportHandle;
    FTSTicker::FDelegateHandle TickHandle;
    TMap<FString, FBeforeImport> Before;
    TMap<TWeakObjectPtr<UObject>, FArtImportContext> Pending;
    FArtRuleLibrary Library;
    FArtImportSettings Settings;
    TArray<FString> Errors;
    FString LastReportPath;
    int32 ControlledDepth = 0;
    bool bControlledDrain = false;
    bool bProcessing = false;
    double LastEventTime = 0;
};

/** Retains suppression for deferred Interchange callbacks and queued checks. */
class FArtScopedControlledImport
{
public:
    FArtScopedControlledImport() { FArtImportCheck::Get().BeginControlledImport(); }
    ~FArtScopedControlledImport() { FArtImportCheck::Get().EndControlledImport(); }
    FArtScopedControlledImport(const FArtScopedControlledImport&) = delete;
    FArtScopedControlledImport& operator=(const FArtScopedControlledImport&) = delete;
};
