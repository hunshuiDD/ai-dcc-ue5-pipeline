#pragma once
#include "CoreMinimal.h"
#include "Dom/JsonObject.h"

struct FArtPipelineRow
{
    TArray<FString> Cells;
    bool bError = false;
};

/** Display projection only; no gate evaluation or filesystem mutation. */
struct FArtPipelineData
{
    TArray<TSharedPtr<FString>> Assets, Pairs;
    TArray<TSharedPtr<FArtPipelineRow>> Stages, Checks, Runs;
    FString Notice, Raw, Errors;
    void Read(const TSharedPtr<FJsonObject>& Snapshot);
    static FString JsonText(const TSharedPtr<FJsonObject>& Object);
    static FString Field(const TSharedPtr<FJsonObject>& Object, const FString& Key);
};
