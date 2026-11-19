#pragma once

#include "CoreMinimal.h"
#include "Engine/DeveloperSettings.h"
#include "ArtPipelineSettings.generated.h"

/** Per-user paths for the Art Pipeline panels (Editor Preferences > Plugins > Art Pipeline). */
UCLASS(Config = EditorPerProjectUserSettings, meta = (DisplayName = "Art Pipeline"))
class UArtPipelineSettings : public UDeveloperSettings
{
    GENERATED_BODY()

public:
    /** Rule library root. Empty = <Project>/ArtPipeline/Rules. */
    UPROPERTY(EditAnywhere, Config, Category = "Paths")
    FDirectoryPath RulesRoot;

    /** DCCTool_AI checkout (tools/, specs/, tests/fixtures/). Needed by the pipeline panel and the C++ tests. */
    UPROPERTY(EditAnywhere, Config, Category = "Paths")
    FDirectoryPath RepoRoot;

    /** Pipeline outputs root, one sub-folder per asset with manifest.json. */
    UPROPERTY(EditAnywhere, Config, Category = "Paths")
    FDirectoryPath PipelineOutputsRoot;

    virtual FName GetContainerName() const override { return TEXT("Editor"); }
    virtual FName GetCategoryName() const override { return TEXT("Plugins"); }

    /** Absolute, normalized rules root with the default applied. */
    FString GetRulesRootDir() const;
};
