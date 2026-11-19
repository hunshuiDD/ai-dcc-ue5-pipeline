#include "Pipeline/ArtPipelineImportRunner.h"
#include "Import/ArtImportCheck.h"
#include "IPythonScriptPlugin.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "Settings/ArtPipelineSettings.h"

FArtPipelineImportRunner::FArtPipelineImportRunner()
    : Session(FGuid::NewGuid().ToString(EGuidFormats::Digits)) {}

bool FArtPipelineImportRunner::IsAvailable()
{
    const IPythonScriptPlugin* Python = IPythonScriptPlugin::Get();
    return Python && Python->IsPythonAvailable() && Python->IsPythonInitialized();
}

FString FArtPipelineImportRunner::MakeCommand(const FString& RequestJson)
{
    // Hex-encoded UTF-8 keeps quotes/newlines/backslashes in paths as JSON data.
    FTCHARToUTF8 Utf8(*RequestJson);
    FString Hex;
    Hex.Reserve(Utf8.Length() * 2);
    for (int32 Index = 0; Index < Utf8.Length(); ++Index)
        Hex += FString::Printf(TEXT("%02x"), static_cast<uint8>(Utf8.Get()[Index]));
    // Suppress bytecode writes even on the first read-only refresh.
    return FString::Printf(TEXT(
        "import sys\n_art_old_bytecode = sys.dont_write_bytecode\n"
        "sys.dont_write_bytecode = True\ntry:\n"
        "    from art_pipeline import pipeline_panel\n"
        "    pipeline_panel.dispatch(bytes.fromhex('%s').decode('utf-8'))\n"
        "finally:\n    sys.dont_write_bytecode = _art_old_bytecode\n"), *Hex);
}

bool FArtPipelineImportRunner::Execute(const FString& Action, const FString& Asset,
    const FString& Pair, TSharedPtr<FJsonObject>& OutData, FString& OutError, const FString& Token) const
{
    OutData.Reset();
    OutError.Reset();
    if (!IsAvailable())
    {
        OutError = TEXT("PythonScriptPlugin 未初始化；请启用项目 Python 插件。");
        return false;
    }
    const UArtPipelineSettings* Settings = GetDefault<UArtPipelineSettings>();
    TSharedRef<FJsonObject> Request = MakeShared<FJsonObject>();
    Request->SetStringField(TEXT("action"), Action);
    Request->SetStringField(TEXT("session"), Session);
    Request->SetStringField(TEXT("repo_root"), Settings->RepoRoot.Path);
    Request->SetStringField(TEXT("outputs_root"), Settings->PipelineOutputsRoot.Path);
    Request->SetStringField(TEXT("asset"), Asset);
    Request->SetStringField(TEXT("pair"), Pair);
    Request->SetStringField(TEXT("token"), Token);
    FString Json;
    FJsonSerializer::Serialize(Request, TJsonWriterFactory<>::Create(&Json));
    FPythonCommandEx Command;
    Command.ExecutionMode = EPythonCommandExecutionMode::ExecuteFile;
    Command.FileExecutionScope = EPythonFileExecutionScope::Private;
    Command.Command = MakeCommand(Json);
    bool bExecuted;
    if (Action == TEXT("apply"))
    {
        FArtScopedControlledImport ControlledImport;
        bExecuted = IPythonScriptPlugin::Get()->ExecPythonCommandEx(Command);
    }
    else bExecuted = IPythonScriptPlugin::Get()->ExecPythonCommandEx(Command);
    if (!bExecuted)
    {
        OutError = Command.CommandResult;
        return false;
    }
    const FString Prefix(TEXT("ART_PIPELINE_JSON:"));
    for (int32 Index = Command.LogOutput.Num() - 1; Index >= 0; --Index)
    {
        FString Output = Command.LogOutput[Index].Output;
        if (!Output.StartsWith(Prefix)) continue;
        Output.RightChopInline(Prefix.Len());
        TSharedPtr<FJsonObject> Result;
        if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Output), Result) || !Result) break;
        bool bOk = false;
        if (!Result->TryGetBoolField(TEXT("ok"), bOk) || !bOk)
        {
            Result->TryGetStringField(TEXT("error"), OutError);
            return false;
        }
        const TSharedPtr<FJsonObject>* Data = nullptr;
        if (Result->TryGetObjectField(TEXT("data"), Data))
        {
            OutData = *Data;
            return true;
        }
    }
    OutError = TEXT("Python 未返回有效的面板 JSON 响应；请查看 Output Log。");
    return false;
}

void FArtPipelineImportRunner::Invalidate() const
{
    TSharedPtr<FJsonObject> Ignored;
    FString Error;
    Execute(TEXT("invalidate"), FString(), FString(), Ignored, Error);
}
