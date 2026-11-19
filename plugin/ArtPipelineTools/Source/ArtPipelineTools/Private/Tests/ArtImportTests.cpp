#include "CoreMinimal.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Import/ArtImportCheck.h"
#include "Misc/AutomationTest.h"
#include "Rules/ArtRuleJson.h"

namespace
{
constexpr EAutomationTestFlags ImportTestFlags = EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter;

TSharedPtr<FJsonObject> SettingsJson(const TCHAR* Text)
{
    FString Error;
    return ArtRuleJson::ParseObject(Text, Error);
}
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtImportSettingsTest, "ArtPipeline.Import.Settings", ImportTestFlags)
bool FArtImportSettingsTest::RunTest(const FString& Parameters)
{
    const TSet<FString> Known{TEXT("A"), TEXT("B")};
    const auto Valid = SettingsJson(TEXT(R"({"schema":"art_pipeline.import_check.v1","enabled":true,"future":7,"entries":[{"rule_id":"A","action":"Block","note":"keep"},{"rule_id":"B","action":"Popup"}]})"));
    FArtImportSettings Settings;
    TArray<FString> Errors;
    TestTrue(TEXT("valid document"), ArtImport::Parse(Valid, Known, Settings, Errors));
    TestTrue(TEXT("enabled"), Settings.bEnabled);
    TestEqual(TEXT("entries"), Settings.Entries.Num(), 2);
    if (Settings.Entries.Num() != 2) { return false; }
    TestTrue(TEXT("Block parsed"), Settings.Entries[0].Action == EArtImportAction::Block);
    Settings.Entries[0].Action = EArtImportAction::MessageLog;
    const auto RoundTrip = ArtImport::ToJson(Settings);
    TestEqual(TEXT("unknown root field retained"), RoundTrip->GetIntegerField(TEXT("future")), 7);
    TestEqual(TEXT("unknown entry field retained"), RoundTrip->GetArrayField(TEXT("entries"))[0]->AsObject()->GetStringField(TEXT("note")), FString(TEXT("keep")));
    TestTrue(TEXT("roundtrip validation"), ArtImport::Parse(RoundTrip, Known, Settings, Errors));
    TestTrue(TEXT("edited action saved"), Settings.Entries[0].Action == EArtImportAction::MessageLog);

    const TCHAR* Invalid[] = {
        TEXT(R"({"schema":"art_pipeline.import_check.v1","enabled":true,"entries":[{"rule_id":"A","action":"Delete"}]})"),
        TEXT(R"({"schema":"art_pipeline.import_check.v1","enabled":true,"entries":[{"rule_id":"A","action":"Block"},{"rule_id":"A","action":"Popup"}]})"),
        TEXT(R"({"schema":"art_pipeline.import_check.v1","enabled":true,"entries":[{"rule_id":"Missing","action":"Block"}]})"),
        TEXT(R"({"schema":"art_pipeline.import_check.v1","enabled":"true","entries":[]})"),
        TEXT(R"({"schema":"wrong","enabled":true,"entries":[]})"),
        TEXT(R"({"schema":"art_pipeline.import_check.v1","enabled":true,"entries":[null]})"),
        TEXT(R"({"schema":"art_pipeline.import_check.v1","enabled":true,"entries":{}})"),
        TEXT("{bad json")
    };
    for (const TCHAR* Text : Invalid)
    {
        Settings.bEnabled = true;
        TestFalse(TEXT("invalid settings rejected"), ArtImport::Parse(SettingsJson(Text), Known, Settings, Errors));
        TestFalse(TEXT("invalid settings disabled"), Settings.bEnabled);
        TestTrue(TEXT("invalid entries cleared"), Settings.Entries.IsEmpty());
        TestFalse(TEXT("validation errors supplied"), Errors.IsEmpty());
    }
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtImportPolicyTest, "ArtPipeline.Import.Policy", ImportTestFlags)
bool FArtImportPolicyTest::RunTest(const FString& Parameters)
{
    FArtRule Rule;
    Rule.bActive = true;
    Rule.Policy = EArtRulePolicy::Enforce;
    FArtImportContext Context;
    FArtRule Child = Rule;
    Context.bProvenNew = true;
    Child.bActive = false;
    TestTrue(TEXT("composite trial child cannot acquire parent's delete permission"),
        ArtImport::EffectiveAction(EArtImportAction::Block, Rule, Context, &Child) == EArtImportAction::MessageLog);
    Child.bActive = true; Child.Policy = EArtRulePolicy::Observe;
    TestTrue(TEXT("composite Observe child cannot acquire parent's delete permission"),
        ArtImport::EffectiveAction(EArtImportAction::Block, Rule, Context, &Child) == EArtImportAction::MessageLog);
    Child.Policy = EArtRulePolicy::Enforce;
    TestTrue(TEXT("a trial issue always prevents deletion"),
        ArtImport::EffectiveAction(EArtImportAction::Block, Rule, Context, &Child, true) == EArtImportAction::MessageLog);
    TestTrue(TEXT("fully active enforced composite can block proven new import"),
        ArtImport::EffectiveAction(EArtImportAction::Block, Rule, Context, &Child) == EArtImportAction::Block);
    Rule.Policy = EArtRulePolicy::Observe;
    TestTrue(TEXT("Observe parent cannot acquire child's delete permission"),
        ArtImport::EffectiveAction(EArtImportAction::Block, Rule, Context, &Child) == EArtImportAction::MessageLog);
    Rule.Policy = EArtRulePolicy::Enforce;
    Context.bProvenNew = true;
    const auto Action = [&Rule, &Context](EArtImportAction Requested) { return ArtImport::EffectiveAction(Requested, Rule, Context); };
    TestTrue(TEXT("proven new active enforce may ask for deletion"), Action(EArtImportAction::Block) == EArtImportAction::Block);
    Context.bReimport = true;
    TestTrue(TEXT("reimport never deletes even if creation flag is stale"), Action(EArtImportAction::Block) == EArtImportAction::Popup);
    Context.bReimport = false; Context.bProvenNew = false;
    TestTrue(TEXT("unknown identity never deletes"), Action(EArtImportAction::Block) == EArtImportAction::Popup);
    Rule.Policy = EArtRulePolicy::Observe;
    TestTrue(TEXT("Observe block only logs"), Action(EArtImportAction::Block) == EArtImportAction::MessageLog);
    Rule.Policy = EArtRulePolicy::Enforce; Rule.bActive = false;
    TestTrue(TEXT("trial block only logs"), Action(EArtImportAction::Block) == EArtImportAction::MessageLog);
    Rule.bActive = true;
    for (EArtImportAction Requested : {EArtImportAction::MessageLog, EArtImportAction::Popup, EArtImportAction::Block})
    {
        Context.bUnattended = true;
        TestTrue(TEXT("unattended suppresses every action"), Action(Requested) == EArtImportAction::MessageLog);
        Context.bUnattended = false; Context.bControlled = true;
        TestTrue(TEXT("controlled suppresses every action"), Action(Requested) == EArtImportAction::MessageLog);
        Context.bControlled = false;
    }
    TestTrue(TEXT("ordinary Popup remains Popup"), Action(EArtImportAction::Popup) == EArtImportAction::Popup);
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtImportMergeTest, "ArtPipeline.Import.CallbackMerge", ImportTestFlags)
bool FArtImportMergeTest::RunTest(const FString& Parameters)
{
    const FArtImportContext New{true, false, false, false};
    const FArtImportContext Reimport{false, true, false, false};
    const FArtImportContext Controlled{false, false, true, false};
    const FArtImportContext Unattended{false, false, false, true};
    FArtImportContext First;
    ArtImport::MergeContext(First, New);
    ArtImport::MergeContext(First, Reimport);
    ArtImport::MergeContext(First, New);
    TestTrue(TEXT("paired callbacks retain reimport"), First.bReimport);
    TestFalse(TEXT("later post-import cannot restore creation proof"), First.bProvenNew);
    FArtImportContext Reverse;
    ArtImport::MergeContext(Reverse, Reimport);
    ArtImport::MergeContext(Reverse, New);
    TestTrue(TEXT("callback order independent"), Reverse.bReimport && !Reverse.bProvenNew);
    ArtImport::MergeContext(First, Controlled);
    ArtImport::MergeContext(First, Unattended);
    ArtImport::MergeContext(First, New);
    TestTrue(TEXT("controlled marker remains after scope closes"), First.bControlled);
    TestTrue(TEXT("unattended marker remains"), First.bUnattended);
    return true;
}

#endif
