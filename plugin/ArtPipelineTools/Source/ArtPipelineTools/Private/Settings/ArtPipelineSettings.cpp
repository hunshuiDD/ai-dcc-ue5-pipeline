#include "Settings/ArtPipelineSettings.h"

#include "Misc/Paths.h"

FString UArtPipelineSettings::GetRulesRootDir() const
{
    FString Root = RulesRoot.Path.IsEmpty()
        ? FPaths::Combine(FPaths::ProjectDir(), TEXT("ArtPipeline"), TEXT("Rules"))
        : RulesRoot.Path;
    if (FPaths::IsRelative(Root))
    {
        Root = FPaths::Combine(FPaths::ProjectDir(), Root);
    }
    Root = FPaths::ConvertRelativePathToFull(Root);
    FPaths::NormalizeDirectoryName(Root);
    return Root;
}
