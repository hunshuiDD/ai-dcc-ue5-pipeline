#include "CoreMinimal.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "HAL/FileManager.h"
#include "HAL/PlatformProcess.h"
#include "Interfaces/IPluginManager.h"
#include "Misc/AutomationTest.h"
#include "Misc/CommandLine.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Rules/ArtRuleJson.h"
#include "Rules/ArtRuleLibrary.h"
#include "Settings/ArtPipelineSettings.h"

// Shared fixtures live in the DCCTool_AI checkout (tests/fixtures/ue_rules/), so the Python and C++
// implementations are held to the same cases. Point at it with -ArtPipelineRepoRoot=<path> or the
// RepoRoot setting.

namespace
{
constexpr EAutomationTestFlags TestFlags = EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter;

bool LoadFixture(FAutomationTestBase& Test, const TCHAR* Name, TArray<TSharedPtr<FJsonValue>>& OutCases)
{
    FString Repo;
    if (!FParse::Value(FCommandLine::Get(), TEXT("ArtPipelineRepoRoot="), Repo))
    {
        Repo = GetDefault<UArtPipelineSettings>()->RepoRoot.Path;
    }
    if (Repo.IsEmpty())
    {
        Test.AddError(TEXT("Repo root unknown: pass -ArtPipelineRepoRoot=<DCCTool_AI checkout> or set Art Pipeline > RepoRoot"));
        return false;
    }
    const FString Path = FPaths::Combine(Repo, TEXT("tests/fixtures/ue_rules"), Name);
    FString Text;
    FString Error;
    if (!FFileHelper::LoadFileToString(Text, *Path))
    {
        Test.AddError(FString::Printf(TEXT("cannot read %s"), *Path));
        return false;
    }
    const TSharedPtr<FJsonValue> Value = ArtRuleJson::ParseValue(Text, Error);
    if (!Value.IsValid() || Value->Type != EJson::Array)
    {
        Test.AddError(FString::Printf(TEXT("%s is not a JSON array: %s"), *Path, *Error));
        return false;
    }
    OutCases = Value->AsArray();
    return true;
}

TArray<FString> Strings(const TSharedPtr<FJsonObject>& Object, const TCHAR* Key)
{
    TArray<FString> Result;
    const TArray<TSharedPtr<FJsonValue>>* Values = nullptr;
    if (Object->TryGetArrayField(Key, Values))
    {
        for (const TSharedPtr<FJsonValue>& Value : *Values)
        {
            Result.Add(Value->AsString());
        }
    }
    return Result;
}

FString ExamplesDir()
{
    const TSharedPtr<IPlugin> Plugin = IPluginManager::Get().FindPlugin(TEXT("ArtPipelineTools"));
    return Plugin.IsValid() ? FPaths::Combine(Plugin->GetBaseDir(), TEXT("Rules"), TEXT("Examples")) : FString();
}

FString FreshTempDir(const TCHAR* Name)
{
    const FString Dir = FPaths::Combine(FPlatformProcess::UserTempDir(), TEXT("ArtPipelineTests"), Name);
    IFileManager::Get().DeleteDirectory(*Dir, false, true);
    IFileManager::Get().MakeDirectory(*Dir, true);
    return Dir;
}
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtRuleCompareTest, "ArtPipeline.Rules.Compare", TestFlags)
bool FArtRuleCompareTest::RunTest(const FString& Parameters)
{
    TArray<TSharedPtr<FJsonValue>> Cases;
    if (!LoadFixture(*this, TEXT("compare_cases.json"), Cases))
    {
        return false;
    }
    for (int32 Index = 0; Index < Cases.Num(); ++Index)
    {
        const TSharedPtr<FJsonObject> Case = Cases[Index]->AsObject();
        const FString Label = FString::Printf(TEXT("compare_cases[%d] %s"), Index, *ArtRuleJson::SerializeValue(Cases[Index]));
        bool bResult = false;
        FString Error;
        const bool bOk = ArtRuleJson::Compare(Case->GetStringField(TEXT("op")), Case->TryGetField(TEXT("actual")),
                                              Case->TryGetField(TEXT("expected")), bResult, Error);
        const TSharedPtr<FJsonValue> Expected = Case->TryGetField(TEXT("result"));
        if (Expected->Type == EJson::String)
        {
            TestFalse(Label + TEXT(" raises"), bOk);
        }
        else
        {
            TestTrue(Label + TEXT(" compares: ") + Error, bOk);
            TestEqual(Label, bResult, Expected->AsBool());
        }
    }
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtRuleScopeTest, "ArtPipeline.Rules.Scope", TestFlags)
bool FArtRuleScopeTest::RunTest(const FString& Parameters)
{
    TArray<TSharedPtr<FJsonValue>> Cases;
    if (!LoadFixture(*this, TEXT("scope_cases.json"), Cases))
    {
        return false;
    }
    for (int32 Index = 0; Index < Cases.Num(); ++Index)
    {
        const TSharedPtr<FJsonObject> Case = Cases[Index]->AsObject();
        const TSharedPtr<FJsonObject> Rule = Case->GetObjectField(TEXT("rule"));
        const bool bResult = ArtRuleJson::InScope(Strings(Rule, TEXT("include_paths")), Strings(Rule, TEXT("exclude_paths")),
                                                  Strings(Rule, TEXT("name_patterns")), Case->GetStringField(TEXT("object_path")));
        TestEqual(FString::Printf(TEXT("scope_cases[%d] %s"), Index, *Case->GetStringField(TEXT("object_path"))),
                  bResult, Case->GetBoolField(TEXT("result")));
    }
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtRuleValidateTest, "ArtPipeline.Rules.Validate", TestFlags)
bool FArtRuleValidateTest::RunTest(const FString& Parameters)
{
    TArray<TSharedPtr<FJsonValue>> Valid;
    TArray<TSharedPtr<FJsonValue>> Invalid;
    if (!LoadFixture(*this, TEXT("valid_rules.json"), Valid) || !LoadFixture(*this, TEXT("invalid_rules.json"), Invalid))
    {
        return false;
    }
    for (const TSharedPtr<FJsonValue>& Rule : Valid)
    {
        const TArray<FString> Errors = ArtRuleJson::ValidateRule(Rule->AsObject());
        TestTrue(Rule->AsObject()->GetStringField(TEXT("rule_id")) + TEXT(": ") + FString::Join(Errors, TEXT("; ")), Errors.IsEmpty());
    }
    for (const TSharedPtr<FJsonValue>& CaseValue : Invalid)
    {
        const TSharedPtr<FJsonObject> Case = CaseValue->AsObject();
        const FString Needle = Case->GetStringField(TEXT("error_contains"));
        const TArray<FString> Errors = ArtRuleJson::ValidateRule(Case->GetObjectField(TEXT("rule")));
        TestTrue(FString::Printf(TEXT("%s -> [%s] contains '%s'"), *Case->GetStringField(TEXT("name")),
                                 *FString::Join(Errors, TEXT("; ")), *Needle),
                 Errors.ContainsByPredicate([&Needle](const FString& Error) { return Error.Contains(Needle, ESearchCase::CaseSensitive); }));
    }
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtRuleRoundTripTest, "ArtPipeline.Rules.RoundTrip", TestFlags)
bool FArtRuleRoundTripTest::RunTest(const FString& Parameters)
{
    // Fixture rules: struct round trip keeps unknown keys and is stable after one normalization.
    TArray<TSharedPtr<FJsonValue>> Valid;
    if (LoadFixture(*this, TEXT("valid_rules.json"), Valid))
    {
        for (const TSharedPtr<FJsonValue>& Value : Valid)
        {
            const TSharedRef<FJsonObject> Once = ArtRuleJson::RuleToJson(ArtRuleJson::RuleFromJson(Value->AsObject()));
            const TSharedRef<FJsonObject> Twice = ArtRuleJson::RuleToJson(ArtRuleJson::RuleFromJson(Once));
            const FString Id = Once->GetStringField(TEXT("rule_id"));
            TestTrue(Id + TEXT(" still valid"), ArtRuleJson::ValidateRule(Once).IsEmpty());
            TestEqual(Id + TEXT(" stable"), ArtRuleJson::Serialize(Twice), ArtRuleJson::Serialize(Once));
            if (Value->AsObject()->HasField(TEXT("x_future_field")))
            {
                TestTrue(Id + TEXT(" keeps unknown keys"), Once->HasField(TEXT("x_future_field")));
            }
        }
    }

    // Generator output (plugin examples) carries every key, so the round trip must be exact.
    const FString Examples = ExamplesDir();
    FArtRuleLibrary Library;
    Library.Load(Examples);
    TestEqual(TEXT("examples load without errors: ") + FString::Join(Library.GetErrors(), TEXT("; ")), Library.GetErrors().Num(), 0);
    TestEqual(TEXT("example rules"), Library.GetRules().Num(), 6);
    TestEqual(TEXT("example sets"), Library.GetSets().Num(), 2);
    if (const FArtRuleSetEntry* Mobile = Library.GetSets().Find(TEXT("platform_mobile")))
    {
        TestEqual(TEXT("platform_mobile expands"), FString::Join(Library.ExpandRuleSet(Mobile->Set), TEXT(",")),
                  FString(TEXT("Budget_Mobile_SkeletalMesh,Budget_Mobile_StaticMesh,Budget_Mobile_Texture")));
    }
    for (const TPair<FString, FArtRuleEntry>& Pair : Library.GetRules())
    {
        FString Text;
        FString Error;
        FFileHelper::LoadFileToString(Text, *FPaths::Combine(Examples, Pair.Value.RelPath));
        const TSharedPtr<FJsonObject> Original = ArtRuleJson::ParseObject(Text, Error);
        const TSharedRef<FJsonObject> Written = ArtRuleJson::RuleToJson(Pair.Value.Rule);
        TestTrue(Pair.Key + TEXT(" round-trips exactly"),
                 Original.IsValid() && FJsonValue::CompareEqual(FJsonValueObject(Original), FJsonValueObject(Written)));
        // Byte-identical to tools/generate_ue_rules.py output, so regeneration does not report a format-only diff.
        TestEqual(Pair.Key + TEXT(" text matches the generator"), ArtRuleJson::Serialize(Written), Text.Replace(TEXT("\r\n"), TEXT("\n")));
    }

    // Single-line form matches Python json.dumps(ensure_ascii=False).
    FString ValueError;
    const FString PyText = TEXT("[0.1, 1e-05, 3, 2.5e+20, {\"a\": \"x\\ny\"}, []]");
    TestEqual(TEXT("value text matches json.dumps"), ArtRuleJson::SerializeValue(ArtRuleJson::ParseValue(PyText, ValueError)), PyText);

    // Write them through SaveRule so shared/ue_rules.py can check what C++ writes (see SPEC 11.3).
    const FString OutDir = FreshTempDir(TEXT("RoundTrip"));
    FArtRuleLibrary Target;
    Target.Load(OutDir);
    for (const TPair<FString, FArtRuleEntry>& Pair : Library.GetRules())
    {
        TArray<FString> Errors;
        TestTrue(Pair.Key + TEXT(" saved: ") + FString::Join(Errors, TEXT("; ")), Target.SaveRule(Pair.Value.Rule, FString(), Errors));
    }
    Target.Load(OutDir);
    TestEqual(TEXT("saved copies reload"), Target.GetRules().Num(), Library.GetRules().Num());
    AddInfo(FString::Printf(TEXT("C++-written rules for the Python check: %s"), *OutDir));
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtRuleLibrarySaveTest, "ArtPipeline.Rules.LibrarySave", TestFlags)
bool FArtRuleLibrarySaveTest::RunTest(const FString& Parameters)
{
    TArray<TSharedPtr<FJsonValue>> Valid;
    if (!LoadFixture(*this, TEXT("valid_rules.json"), Valid))
    {
        return false;
    }
    const FString Root = FreshTempDir(TEXT("LibrarySave"));
    FArtRuleLibrary Library;
    Library.Load(Root);

    FArtRule Rule = ArtRuleJson::RuleFromJson(Valid[0]->AsObject());
    Rule.Folder = TEXT("textures");
    TArray<FString> Errors;
    TestTrue(TEXT("new rule saved"), Library.SaveRule(Rule, FString(), Errors));
    Library.Load(Root);
    TestTrue(TEXT("saved under folder"), IFileManager::Get().FileExists(*FPaths::Combine(Root, TEXT("textures/TEX_Manual_RGID.json"))));
    TestTrue(TEXT("unknown key on disk"), Library.GetRules().Contains(TEXT("TEX_Manual_RGID"))
        && Library.GetRules()[TEXT("TEX_Manual_RGID")].Rule.Source->HasField(TEXT("x_future_field")));

    Errors.Reset();
    TestFalse(TEXT("second new rule with the same id refused"), Library.SaveRule(Rule, FString(), Errors));

    FArtRule BadValue = Library.GetRules()[TEXT("TEX_Manual_RGID")].Rule;
    BadValue.Checks[0].ValueJson = TEXT("[1,");
    Errors.Reset();
    TestFalse(TEXT("invalid threshold JSON refused"), Library.SaveRule(BadValue, TEXT("TEX_Manual_RGID"), Errors));
    TestTrue(TEXT("threshold error named"), Errors.ContainsByPredicate([](const FString& E) { return E.Contains(TEXT("not valid JSON")); }));

    FArtRule BadFolder = Library.GetRules()[TEXT("TEX_Manual_RGID")].Rule;
    BadFolder.Folder = TEXT("../outside");
    Errors.Reset();
    TestFalse(TEXT("folder outside root refused"), Library.SaveRule(BadFolder, TEXT("TEX_Manual_RGID"), Errors));

    FArtRule Moved = Library.GetRules()[TEXT("TEX_Manual_RGID")].Rule;
    Moved.RuleId = TEXT("TEX_Manual_RGID_v2");
    Moved.Folder = TEXT("data/maps");
    Errors.Reset();
    TestTrue(TEXT("rename + move saved"), Library.SaveRule(Moved, TEXT("TEX_Manual_RGID"), Errors));
    TestFalse(TEXT("old file removed"), IFileManager::Get().FileExists(*FPaths::Combine(Root, TEXT("textures/TEX_Manual_RGID.json"))));
    Library.Load(Root);
    TestTrue(TEXT("moved rule loads"), Library.GetRules().Contains(TEXT("TEX_Manual_RGID_v2"))
        && Library.GetRules()[TEXT("TEX_Manual_RGID_v2")].RelPath == TEXT("data/maps/TEX_Manual_RGID_v2.json"));
    TestEqual(TEXT("unique id"), Library.MakeUniqueRuleId(TEXT("TEX_Manual_RGID_v2")), FString(TEXT("TEX_Manual_RGID_v2_2")));

    FArtRule Composite = ArtRuleJson::RuleFromJson(Valid[1]->AsObject());
    Errors.Reset();
    TestFalse(TEXT("composite with unknown child refused"), Library.SaveRule(Composite, FString(), Errors));

    FString Error;
    TestTrue(TEXT("delete"), Library.DeleteRule(TEXT("TEX_Manual_RGID_v2"), Error));
    Library.Load(Root);
    TestEqual(TEXT("library empty after delete"), Library.GetRules().Num(), 0);
    IFileManager::Get().DeleteDirectory(*Root, false, true);
    return true;
}

#endif
