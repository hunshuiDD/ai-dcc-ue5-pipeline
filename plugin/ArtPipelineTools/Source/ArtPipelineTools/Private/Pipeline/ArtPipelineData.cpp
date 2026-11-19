#include "Pipeline/ArtPipelineData.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"

FString FArtPipelineData::JsonText(const TSharedPtr<FJsonObject>& Object)
{
    FString Text;
    if (Object) FJsonSerializer::Serialize(Object.ToSharedRef(), TJsonWriterFactory<>::Create(&Text));
    return Text;
}

FString FArtPipelineData::Field(const TSharedPtr<FJsonObject>& Object, const FString& Key)
{
    if (!Object) return TEXT("—");
    const TSharedPtr<FJsonValue> Value = Object->TryGetField(Key);
    if (!Value || Value->IsNull()) return TEXT("—");
    if (Value->Type == EJson::String) return Value->AsString();
    if (Value->Type == EJson::Boolean) return Value->AsBool() ? TEXT("pass") : TEXT("fail");
    FString Text;
    FJsonSerializer::Serialize(Value.ToSharedRef(), TEXT(""), TJsonWriterFactory<>::Create(&Text));
    return Text;
}

void FArtPipelineData::Read(const TSharedPtr<FJsonObject>& Snapshot)
{
    *this = FArtPipelineData();
    if (!Snapshot) return;
    Raw = JsonText(Snapshot);
    Notice = Field(Snapshot, TEXT("notice")) + TEXT("；最后写入时间 ") + Field(Snapshot, TEXT("last_written"))
        + TEXT("；最新版本 ") + Field(Snapshot, TEXT("latest_version"));
    const TArray<TSharedPtr<FJsonValue>>* Values = nullptr;
    if (Snapshot->TryGetArrayField(TEXT("assets"), Values))
        for (const auto& Value : *Values)
            if (Value && Value->Type == EJson::Object)
                Assets.Add(MakeShared<FString>(Field(Value->AsObject(), TEXT("path"))));
    if (Snapshot->TryGetArrayField(TEXT("pairs"), Values))
        for (const auto& Value : *Values)
            if (Value && Value->Type == EJson::String) Pairs.Add(MakeShared<FString>(Value->AsString()));
    auto ReadRows = [Snapshot](const TCHAR* Name, const TArray<FString>& Keys, TArray<TSharedPtr<FArtPipelineRow>>& Rows)
    {
        const TArray<TSharedPtr<FJsonValue>>* Entries = nullptr;
        if (!Snapshot->TryGetArrayField(Name, Entries)) return;
        for (const auto& Value : *Entries)
        {
            if (!Value || Value->Type != EJson::Object) continue;
            const auto Object = Value->AsObject();
            auto Row = MakeShared<FArtPipelineRow>();
            for (const FString& Key : Keys)
            {
                bool bHumanGate;
                if (Key == TEXT("human_gate") && Object->TryGetBoolField(Key, bHumanGate))
                    Row->Cells.Add(bHumanGate ? TEXT("是") : TEXT("否"));
                else Row->Cells.Add(Field(Object, Key));
            }
            Row->bError = Object->HasField(TEXT("error")) || Field(Object, TEXT("auto")) == TEXT("fail")
                || Field(Object, TEXT("ok")) == TEXT("fail");
            if (Object->HasField(TEXT("error")) && Row->Cells.Num() > 1) Row->Cells[1] = Field(Object, TEXT("error"));
            Rows.Add(Row);
        }
    };
    ReadRows(TEXT("stages"), {TEXT("stage"), TEXT("name"), TEXT("auto"), TEXT("human_gate"), TEXT("signoff"),
        TEXT("rounds"), TEXT("max_rounds"), TEXT("blockers")}, Stages);
    ReadRows(TEXT("runs"), {TEXT("ts"), TEXT("tool"), TEXT("class"), TEXT("stage"), TEXT("ok"),
        TEXT("duration_s"), TEXT("agent")}, Runs);
    const TSharedPtr<FJsonObject>* ChecksObject = nullptr;
    if (Snapshot->TryGetObjectField(TEXT("checks"), ChecksObject))
    {
        for (const auto& Pair : (*ChecksObject)->Values)
        {
            auto Row = MakeShared<FArtPipelineRow>();
            const auto Object = Pair.Value->Type == EJson::Object ? Pair.Value->AsObject() : nullptr;
            Row->Cells = {FString(*Pair.Key), Field(Object, TEXT("ok")), Field(Object, TEXT("topo_hash")), Field(Object, TEXT("issues"))};
            Row->bError = !Object || Field(Object, TEXT("ok")) == TEXT("fail");
            Checks.Add(Row);
        }
    }
    if (Snapshot->TryGetArrayField(TEXT("errors"), Values) && !Values->IsEmpty())
    {
        Errors = Field(Snapshot, TEXT("errors"));
        for (const auto& Row : Stages) Row->bError = true;
    }
}
