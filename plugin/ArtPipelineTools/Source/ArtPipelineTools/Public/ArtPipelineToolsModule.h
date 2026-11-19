#pragma once

#include "CoreMinimal.h"
#include "Modules/ModuleManager.h"

class SDockTab;
class FSpawnTabArgs;

class FArtPipelineToolsModule final : public IModuleInterface
{
public:
    virtual void StartupModule() override;
    virtual void ShutdownModule() override;

    static const FName AuditTabName;
    static const FName ImportCheckTabName;
    static const FName PipelineTabName;

private:
    void RegisterMenus();
    TSharedRef<SDockTab> SpawnAuditTab(const FSpawnTabArgs& Args);
    TSharedRef<SDockTab> SpawnImportCheckTab(const FSpawnTabArgs& Args);
    TSharedRef<SDockTab> SpawnPipelineTab(const FSpawnTabArgs& Args);
};
