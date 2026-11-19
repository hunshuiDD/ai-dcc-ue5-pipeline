#include "CoreMinimal.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "AssetRegistry/AssetRegistryModule.h"
#include "Audit/ArtAuditEngine.h"
#include "Audit/ArtCapabilities.h"
#include "Engine/StaticMesh.h"
#include "Engine/Texture2D.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformProcess.h"
#include "Misc/AutomationTest.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Rules/ArtRuleJson.h"
#include "Rules/ArtRuleLibrary.h"
#include "UObject/Package.h"

// M3 engine tests (docs/UE_EDITOR_PANEL_SPEC.md 4-5, 8). The Report test leaves its files in
// %TEMP%/ArtPipelineTests/Report so shared.contracts.validate_report can check them (11.3).

namespace
{
constexpr EAutomationTestFlags TestFlags = EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter;

FString FreshTempDir(const TCHAR* Name)
{
    const FString Dir = FPaths::Combine(FPlatformProcess::UserTempDir(), TEXT("ArtPipelineTests"), Name);
    IFileManager::Get().DeleteDirectory(*Dir, false, true);
    IFileManager::Get().MakeDirectory(*Dir, true);
    return Dir;
}

UTexture2D* MakeTexture(int32 Width, int32 Height, bool bSRGB)
{
    UTexture2D* Texture = NewObject<UTexture2D>(GetTransientPackage(), NAME_None, RF_Transient);
    Texture->Source.Init(Width, Height, 1, 1, TSF_BGRA8);
    Texture->SRGB = bSRGB;
    return Texture;
}

FArtCheck MakeCheck(const TCHAR* Id, const TCHAR* Capability, EArtCompareOp Op, const TCHAR* Value, const TCHAR* Target = TEXT(""))
{
    FArtCheck Check;
    Check.CheckId = Id;
    Check.Capability = Capability;
    Check.Op = Op;
    Check.ValueJson = Value;
    Check.Target = Target;
    return Check;
}

FArtRule MakeRule(const TCHAR* Id, const TCHAR* Class)
{
    FArtRule Rule;
    Rule.RuleId = Id;
    Rule.AssetClass = FSoftClassPath(Class);
    Rule.bActive = true;
    return Rule;
}

const FArtAuditIssue* FindIssue(const TArray<FArtAuditIssue>& Issues, const FString& CheckId)
{
    return Issues.FindByPredicate([&CheckId](const FArtAuditIssue& Issue) { return Issue.CheckId == CheckId; });
}

FString Read(const FArtCapabilityDesc* Desc, UObject* Object, const TCHAR* Target = TEXT(""))
{
    const FAssetData Asset(Object);
    const FArtCapResult Result = Desc->Read(FArtCapContext{Asset, Object, Target});
    return Result.Error.IsEmpty() ? ArtRuleJson::SerializeValue(Result.Value) : TEXT("error: ") + Result.Error;
}
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtAuditCapabilitiesTest, "ArtPipeline.Audit.Capabilities", TestFlags)
bool FArtAuditCapabilitiesTest::RunTest(const FString& Parameters)
{
    const FArtCapabilityRegistry& Registry = FArtCapabilityRegistry::Get();
    UTexture2D* Texture = MakeTexture(64, 32, false);

    const FArtCapabilityDesc* Dimensions = Registry.Find(TEXT("Texture.SourceDimensions"));
    if (!TestNotNull(TEXT("Texture.SourceDimensions registered"), Dimensions))
    {
        return false;
    }
    TestEqual(TEXT("dimensions"), Read(Dimensions, Texture), FString(TEXT("[64, 32]")));
    TestEqual(TEXT("max_side"), Read(Dimensions, Texture, TEXT("max_side")), FString(TEXT("64")));
    TestEqual(TEXT("height"), Read(Dimensions, Texture, TEXT("height")), FString(TEXT("32")));
    TestEqual(TEXT("pow2"), Read(Dimensions, MakeTexture(64, 48, false), TEXT("pow2")), FString(TEXT("false")));
    TestEqual(TEXT("SRGB alias"), Read(Registry.Find(TEXT("Texture.SRGB")), Texture), FString(TEXT("false")));
    TestEqual(TEXT("enum by name"), Read(Registry.Find(TEXT("Texture.CompressionSettings")), Texture), FString(TEXT("\"TC_Default\"")));
    TestEqual(TEXT("asset name without load"), Read(Registry.Find(TEXT("Core.AssetName")), Texture),
              FString::Printf(TEXT("\"%s\""), *Texture->GetName()));
    TestEqual(TEXT("class is child of"), Read(Registry.Find(TEXT("Core.ClassIsChildOf")), Texture, TEXT("/Script/Engine.Texture")),
              FString(TEXT("true")));
    TestNull(TEXT("unknown capability"), Registry.Find(TEXT("Texture.Nope")));

    const TArray<FArtCapabilityDesc> ForTexture = Registry.ForClass(UTexture2D::StaticClass());
    auto Has = [&ForTexture](const TCHAR* Id) { return ForTexture.ContainsByPredicate([Id](const FArtCapabilityDesc& Desc) { return Desc.Id == Id; }); };
    TestTrue(TEXT("inherits Texture.*"), Has(TEXT("Texture.SRGB")));
    TestTrue(TEXT("inherits Core.*"), Has(TEXT("Core.AssetName")));
    TestTrue(TEXT("reflection Prop.*"), Has(TEXT("Prop.AddressX")));
    TestFalse(TEXT("no StaticMesh.*"), Has(TEXT("StaticMesh.Triangles")));

    const FArtCapResult Address = FArtCapabilityRegistry::ReadPropertyPath(Texture, TEXT("AddressX"));
    TestEqual(TEXT("Prop enum"), ArtRuleJson::SerializeValue(Address.Value), FString(TEXT("\"TA_Wrap\"")));
    TestFalse(TEXT("missing property is an error"), FArtCapabilityRegistry::ReadPropertyPath(Texture, TEXT("NoSuchProperty")).Error.IsEmpty());
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtAuditCheckAssetTest, "ArtPipeline.Audit.CheckAsset", TestFlags)
bool FArtAuditCheckAssetTest::RunTest(const FString& Parameters)
{
    UTexture2D* Texture = MakeTexture(64, 32, true);
    const FAssetData Asset(Texture);

    FArtRule Rule = MakeRule(TEXT("TEX_Test"), TEXT("/Script/Engine.Texture2D"));
    Rule.Checks.Add(MakeCheck(TEXT("srgb_pass"), TEXT("Texture.SRGB"), EArtCompareOp::Eq, TEXT("true")));
    Rule.Checks.Add(MakeCheck(TEXT("srgb_fail"), TEXT("Texture.SRGB"), EArtCompareOp::Eq, TEXT("false")));
    Rule.Checks.Add(MakeCheck(TEXT("size"), TEXT("Texture.SourceDimensions"), EArtCompareOp::Le, TEXT("32"), TEXT("max_side")));
    Rule.Checks.Add(MakeCheck(TEXT("bad_json"), TEXT("Texture.SRGB"), EArtCompareOp::Eq, TEXT("{")));
    Rule.Checks.Add(MakeCheck(TEXT("unknown"), TEXT("Texture.Nope"), EArtCompareOp::Eq, TEXT("1")));
    Rule.Checks.Add(MakeCheck(TEXT("mismatch"), TEXT("StaticMesh.LODCount"), EArtCompareOp::Ge, TEXT("1")));
    Rule.Checks.Add(MakeCheck(TEXT("type"), TEXT("Texture.SRGB"), EArtCompareOp::Lt, TEXT("3")));
    Rule.Checks.Add(MakeCheck(TEXT("off"), TEXT("Texture.SRGB"), EArtCompareOp::Eq, TEXT("false")));
    Rule.Checks.Last().bEnabled = false;
    Rule.Checks.Add(MakeCheck(TEXT("warn"), TEXT("Texture.SRGB"), EArtCompareOp::Eq, TEXT("false")));
    Rule.Checks.Last().Severity = EArtCheckSeverity::Warning;
    Rule.Checks.Last().FixPolicy = EArtFixPolicy::AutoSafe;

    TArray<FArtAuditIssue> Issues;
    ArtAudit::CheckAsset(Rule, Rule, FString(), Asset, Texture, Issues);
    TestEqual(TEXT("issue count"), Issues.Num(), 7);
    TestNull(TEXT("passing check"), FindIssue(Issues, TEXT("srgb_pass")));
    TestNull(TEXT("disabled check"), FindIssue(Issues, TEXT("off")));
    if (const FArtAuditIssue* Fail = FindIssue(Issues, TEXT("srgb_fail")))
    {
        TestEqual(TEXT("rule severity"), Fail->Severity, FString(TEXT("error")));
        TestEqual(TEXT("category"), Fail->Category, FString(TEXT("texture")));
        TestEqual(TEXT("current"), ArtRuleJson::SerializeValue(Fail->Current), FString(TEXT("true")));
        TestEqual(TEXT("expected"), ArtRuleJson::SerializeValue(Fail->Expected), FString(TEXT("false")));
        TestEqual(TEXT("asset path"), Fail->AssetPath, Texture->GetPathName());
        TestFalse(TEXT("not trial"), Fail->bTrial);
    }
    else
    {
        AddError(TEXT("srgb_fail not reported"));
    }
    if (const FArtAuditIssue* Size = FindIssue(Issues, TEXT("size")))
    {
        TestEqual(TEXT("max_side value"), ArtRuleJson::SerializeValue(Size->Current), FString(TEXT("64")));
    }
    TestNotNull(TEXT("bad JSON threshold"), FindIssue(Issues, TEXT("bad_json")));
    TestNotNull(TEXT("unknown capability"), FindIssue(Issues, TEXT("unknown")));
    TestNotNull(TEXT("class mismatch"), FindIssue(Issues, TEXT("mismatch")));
    TestNotNull(TEXT("bool vs number cannot compare"), FindIssue(Issues, TEXT("type")));
    if (const FArtAuditIssue* Warn = FindIssue(Issues, TEXT("warn")))
    {
        TestEqual(TEXT("check severity overrides rule"), Warn->Severity, FString(TEXT("warning")));
        TestEqual(TEXT("fix level"), Warn->FixLevel, FString(TEXT("auto_safe")));
    }

    // Trial run: inactive rule reports info + trial.
    FArtRule Trial = Rule;
    Trial.bActive = false;
    Issues.Reset();
    ArtAudit::CheckAsset(Trial, Trial, FString(), Asset, Texture, Issues);
    TestTrue(TEXT("trial issues are info"), Issues.Num() > 0 && !Issues.ContainsByPredicate([](const FArtAuditIssue& Issue)
    {
        return Issue.Severity != TEXT("info") || !Issue.bTrial;
    }));

    // Waivers: by package path + check id; expired ones do not apply.
    FArtRule Waived = Rule;
    FArtWaiver& Live = Waived.Waivers.AddDefaulted_GetRef();
    Live.Asset = Texture->GetPackage()->GetName();
    Live.CheckId = TEXT("srgb_fail");
    Live.Reason = TEXT("test");
    FArtWaiver& Expired = Waived.Waivers.AddDefaulted_GetRef();
    Expired.Asset = TEXT("*");
    Expired.CheckId = TEXT("size");
    Expired.Reason = TEXT("old");
    Expired.Expires = TEXT("2000-01-01");
    Issues.Reset();
    ArtAudit::CheckAsset(Waived, Waived, FString(), Asset, Texture, Issues);
    const FArtAuditIssue* WaivedIssue = FindIssue(Issues, TEXT("srgb_fail"));
    TestTrue(TEXT("waiver applies"), WaivedIssue && WaivedIssue->bWaived && WaivedIssue->WaiverReason == TEXT("test"));
    const FArtAuditIssue* ExpiredIssue = FindIssue(Issues, TEXT("size"));
    TestTrue(TEXT("expired waiver ignored"), ExpiredIssue && !ExpiredIssue->bWaived);

    // LOD capabilities on a mesh without LODs: all_lods is an issue, LOD0 a read error.
    UStaticMesh* Mesh = NewObject<UStaticMesh>(GetTransientPackage(), NAME_None, RF_Transient);
    FArtRule MeshRule = MakeRule(TEXT("SM_Test"), TEXT("/Script/Engine.StaticMesh"));
    MeshRule.Checks.Add(MakeCheck(TEXT("all"), TEXT("StaticMesh.Triangles"), EArtCompareOp::Le, TEXT("1000"), TEXT("all_lods")));
    MeshRule.Checks.Add(MakeCheck(TEXT("lod0"), TEXT("StaticMesh.Triangles"), EArtCompareOp::Le, TEXT("1000")));
    Issues.Reset();
    ArtAudit::CheckAsset(MeshRule, MeshRule, TEXT("child/"), FAssetData(Mesh), Mesh, Issues);
    TestNotNull(TEXT("no LODs reported, prefixed"), FindIssue(Issues, TEXT("child/all")));
    TestNotNull(TEXT("LOD0 out of range"), FindIssue(Issues, TEXT("child/lod0")));
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtAuditReportTest, "ArtPipeline.Audit.Report", TestFlags)
bool FArtAuditReportTest::RunTest(const FString& Parameters)
{
    UTexture2D* Texture = MakeTexture(64, 32, true);
    FArtRule Rule = MakeRule(TEXT("TEX_Report"), TEXT("/Script/Engine.Texture2D"));
    Rule.Checks.Add(MakeCheck(TEXT("srgb"), TEXT("Texture.SRGB"), EArtCompareOp::Eq, TEXT("false")));
    Rule.Checks.Add(MakeCheck(TEXT("size"), TEXT("Texture.SourceDimensions"), EArtCompareOp::Between, TEXT("[1, 32]"), TEXT("max_side")));
    Rule.Checks.Add(MakeCheck(TEXT("note"), TEXT("Core.AssetName"), EArtCompareOp::Wildcard, TEXT("\"T_*\"")));
    Rule.Checks.Last().Severity = EArtCheckSeverity::Info;
    FArtWaiver& Waiver = Rule.Waivers.AddDefaulted_GetRef();
    Waiver.Asset = TEXT("/Engine/Transient*");
    Waiver.CheckId = TEXT("size");
    Waiver.Reason = TEXT("approved \"oversize\"");

    FArtAuditResult Result;
    Result.RunId = TEXT("20261027T000000Z");
    Result.GeneratedAt = TEXT("2026-10-27T00:00:00+00:00");
    Result.Kind = TEXT("rule");
    Result.Label = Rule.RuleId;
    Result.Rules.Emplace(Rule.RuleId, TEXT("0000000000000000000000000000000000000000"));
    Result.Matched.Add(FAssetData(Texture));
    Result.AssetsChecked = 1;
    ArtAudit::CheckAsset(Rule, Rule, FString(), Result.Matched[0], Texture, Result.Issues);
    TestEqual(TEXT("three issues"), Result.Issues.Num(), 3);

    const TSharedRef<FJsonObject> Plain = ArtAudit::MakeReport(Result, false);
    TestEqual(TEXT("waived left out"), Plain->GetArrayField(TEXT("issues")).Num(), 2);
    TestFalse(TEXT("passed"), Plain->GetBoolField(TEXT("passed")));
    TestFalse(TEXT("no waived count"), Plain->GetObjectField(TEXT("summary"))->HasField(TEXT("waived")));
    TestEqual(TEXT("asset_name"), Plain->GetStringField(TEXT("asset_name")), FString(TEXT("audit:rule:TEX_Report")));

    const TSharedRef<FJsonObject> Full = ArtAudit::MakeReport(Result, true);
    const TSharedPtr<FJsonObject> Summary = Full->GetObjectField(TEXT("summary"));
    TestEqual(TEXT("summary.error"), Summary->GetIntegerField(TEXT("error")), 1);
    TestEqual(TEXT("summary.info"), Summary->GetIntegerField(TEXT("info")), 1);
    TestEqual(TEXT("summary.total excludes waived"), Summary->GetIntegerField(TEXT("total")), 2);
    TestEqual(TEXT("summary.waived"), Summary->GetIntegerField(TEXT("waived")), 1);
    TestEqual(TEXT("schema 2"), Full->GetIntegerField(TEXT("schema_version")), 2);

    const FString Dir = FreshTempDir(TEXT("Report"));
    FString JsonPath;
    FString SecondPath;
    FString TextPath;
    FString Error;
    TestTrue(TEXT("export json"), ArtAudit::Export(Result, true, false, Dir, JsonPath, Error));
    TestTrue(TEXT("export again"), ArtAudit::Export(Result, false, false, Dir, SecondPath, Error));
    TestTrue(TEXT("export txt"), ArtAudit::Export(Result, true, true, Dir, TextPath, Error));
    TestNotEqual(TEXT("never overwrites"), JsonPath, SecondPath);
    TestTrue(TEXT("second name"), SecondPath.EndsWith(TEXT("20261027T000000Z_2.validation_report.json")));

    FString Text;
    FFileHelper::LoadFileToString(Text, *JsonPath);
    FString ParseError;
    const TSharedPtr<FJsonObject> Parsed = ArtRuleJson::ParseObject(Text, ParseError);
    TestTrue(TEXT("exported JSON parses"), Parsed.IsValid());
    TestEqual(TEXT("exported text = serializer"), Text, ArtRuleJson::Serialize(Full));
    FString Lines;
    FFileHelper::LoadFileToString(Lines, *TextPath);
    TestTrue(TEXT("txt header"), Lines.StartsWith(TEXT("Report: ") + TextPath + TEXT("\nAsset: audit:rule:TEX_Report\n")));
    TestTrue(TEXT("txt asset/check line"), Lines.Contains(TEXT("  Asset: ") + Texture->GetPathName() + TEXT("  Check: srgb")));
    TestTrue(TEXT("txt waived line"), Lines.Contains(TEXT("  Waived: approved \"oversize\"")));
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtAuditRegistryTest, "ArtPipeline.Audit.Registry", TestFlags)
bool FArtAuditRegistryTest::RunTest(const FString& Parameters)
{
    IAssetRegistry& Registry = FModuleManager::LoadModuleChecked<FAssetRegistryModule>(TEXT("AssetRegistry")).Get();
    Registry.ScanPathsSynchronous({TEXT("/Engine/EngineMaterials")}, true);

    // Engine content: WorldGridMaterial hard-references its two grid textures.
    FArtRule Root = MakeRule(TEXT("MAT_Chain"), TEXT("/Script/Engine.Material"));
    Root.IncludePaths = {TEXT("/Engine/EngineMaterials")};
    Root.NamePatterns = {TEXT("WorldGridMaterial")};
    const TArray<FAssetData> Roots = ArtAudit::MatchAssets(Root, {});
    if (!TestEqual(TEXT("one root"), Roots.Num(), 1))
    {
        return false;
    }
    Root.bComposite = true;
    Root.Children = {TEXT("TEX_Grid")};
    Root.Chain.AddDefaulted_GetRef().Class = FSoftClassPath(TEXT("/Script/Engine.Texture"));
    const TArray<FAssetData> Expanded = ArtAudit::ExpandChain(Root, Roots);
    auto Contains = [&Expanded](const TCHAR* Name)
    {
        return Expanded.ContainsByPredicate([Name](const FAssetData& Asset) { return Asset.AssetName == FName(Name); });
    };
    TestTrue(TEXT("root kept"), Contains(TEXT("WorldGridMaterial")));
    TestTrue(TEXT("grid M"), Contains(TEXT("T_Default_Material_Grid_M")));
    TestTrue(TEXT("grid N"), Contains(TEXT("T_Default_Material_Grid_N")));

    // Composite run: children filter by class + names only, issues belong to the composite.
    const FString Dir = FreshTempDir(TEXT("Registry"));
    FArtRuleLibrary Library;
    Library.Load(Dir);
    FArtRule Child = MakeRule(TEXT("TEX_Grid"), TEXT("/Script/Engine.Texture"));
    Child.IncludePaths = {TEXT("/Game/Nowhere")};
    Child.NamePatterns = {TEXT("T_Default_Material_Grid_*")};
    Child.Checks.Add(MakeCheck(TEXT("name"), TEXT("Core.AssetName"), EArtCompareOp::Eq, TEXT("\"nope\"")));
    TArray<FString> Errors;
    if (!TestTrue(TEXT("child saved"), Library.SaveRule(Child, FString(), Errors)))
    {
        AddError(FString::Join(Errors, TEXT("; ")));
        return false;
    }
    Library.Load(Dir);

    FArtAuditRequest Request;
    Request.Kind = TEXT("rule");
    Request.Label = Root.RuleId;
    Request.Rules = {Root};
    const FArtAuditResult Preview = ArtAudit::Run(Request, Library, true);
    TestEqual(TEXT("preview matches the two textures"), Preview.Matched.Num(), 2);
    TestEqual(TEXT("preview checks nothing"), Preview.Issues.Num(), 0);

    const FArtAuditResult Result = ArtAudit::Run(Request, Library, false);
    TestEqual(TEXT("two issues"), Result.Issues.Num(), 2);
    TestEqual(TEXT("checked"), Result.AssetsChecked, 2);
    for (const FArtAuditIssue& Issue : Result.Issues)
    {
        TestEqual(TEXT("rule_id = composite"), Issue.RuleId, Root.RuleId);
        TestEqual(TEXT("check_id = child/check"), Issue.CheckId, FString(TEXT("TEX_Grid/name")));
    }
    TestEqual(TEXT("run records the rule hash"), Result.Rules.Num() == 1 ? Result.Rules[0].Value.Len() : 0, 40);
    return true;
}

#endif
