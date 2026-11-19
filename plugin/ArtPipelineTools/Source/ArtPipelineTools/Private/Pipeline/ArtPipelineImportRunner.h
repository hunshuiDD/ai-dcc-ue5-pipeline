#pragma once
#include "CoreMinimal.h"
#include "Dom/JsonObject.h"

/** In-process JSON bridge; owns one approval session. No shell or MCP. */
class FArtPipelineImportRunner
{
public:
    FArtPipelineImportRunner();
    static bool IsAvailable();
    static FString MakeCommand(const FString& RequestJson);
    bool Execute(const FString& Action, const FString& Asset, const FString& Pair,
        TSharedPtr<FJsonObject>& OutData, FString& OutError, const FString& Token = FString()) const;
    void Invalidate() const;
private:
    FString Session;
};
