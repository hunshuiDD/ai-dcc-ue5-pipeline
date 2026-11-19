#include "CoreMinimal.h"

#if WITH_DEV_AUTOMATION_TESTS
#include "Misc/AutomationTest.h"
#include "Pipeline/ArtPipelineData.h"
#include "Pipeline/ArtPipelineImportRunner.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtPipelinePanelDataTest, "ArtPipeline.Panel.DisplayProjection",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FArtPipelinePanelDataTest::RunTest(const FString& Parameters)
{
    TSharedPtr<FJsonObject> Snapshot;
    const FString Json = TEXT(R"({"assets":[{"path":"B:/outputs/sample"}],"pairs":["B:/outputs/sample/export/fbx"],
        "stages":[{"stage":"S2","auto":"incomplete","blockers":2}],
        "checks":{"topology":{"ok":false,"issues":["open edge"]}},
        "runs":[{"error":"Malformed JSON","raw":"{broken}"}],"errors":[{"file":"manifest.json","error":"Invalid JSON"}]})");
    TestTrue(TEXT("Fixture parsed"), FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json), Snapshot));
    FArtPipelineData Data;
    Data.Read(Snapshot);
    TestEqual(TEXT("Asset option"), Data.Assets.Num(), 1);
    TestEqual(TEXT("Pair option"), Data.Pairs.Num(), 1);
    TestEqual(TEXT("Stage row"), Data.Stages.Num(), 1);
    if (Data.Stages.Num() == 1)
    {
        TestEqual(TEXT("Recorded status retained"), Data.Stages[0]->Cells[2], FString(TEXT("incomplete")));
        TestEqual(TEXT("Missing field is a dash"), Data.Stages[0]->Cells[1], FString(TEXT("—")));
        TestTrue(TEXT("Broken source marks summary red"), Data.Stages[0]->bError);
    }
    TestEqual(TEXT("Check row"), Data.Checks.Num(), 1);
    if (Data.Checks.Num() == 1) TestTrue(TEXT("Fail check red"), Data.Checks[0]->bError);
    TestEqual(TEXT("Broken run retained"), Data.Runs.Num(), 1);
    if (Data.Runs.Num() == 1) TestTrue(TEXT("Broken run red"), Data.Runs[0]->bError);
    TestTrue(TEXT("Raw JSON retained"), Data.Raw.Contains(TEXT("{broken}")));
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FArtPipelinePanelCommandTest, "ArtPipeline.Panel.JsonTransport",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FArtPipelinePanelCommandTest::RunTest(const FString& Parameters)
{
    const FString Payload = TEXT("{\"pair\":\"B:/中文/quote'\\\\line\\n;raise Exception()\"}");
    const FString Command = FArtPipelineImportRunner::MakeCommand(Payload);
    TestTrue(TEXT("In-process dispatch"), Command.Contains(TEXT("pipeline_panel.dispatch(bytes.fromhex('")));
    TestFalse(TEXT("Paths are not executable Python text"), Command.Contains(TEXT("raise Exception()")));
    TestFalse(TEXT("Payload is not interpolated into command"), Command.Contains(Payload));
    TestTrue(TEXT("No read-only bytecode writes"), Command.Contains(TEXT("sys.dont_write_bytecode = True")));
    return true;
}
#endif
