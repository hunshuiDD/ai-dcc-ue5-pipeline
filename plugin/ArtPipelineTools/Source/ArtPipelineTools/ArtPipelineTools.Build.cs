using UnrealBuildTool;

public class ArtPipelineTools : ModuleRules
{
    public ArtPipelineTools(ReadOnlyTargetRules Target) : base(Target)
    {
        PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

        PublicDependencyModuleNames.AddRange(new[]
        {
            "Core",
            "CoreUObject",
            "DeveloperSettings"
        });

        // Rule library, asset audit, deferred import checks and the Python-backed pipeline view.
        PrivateDependencyModuleNames.AddRange(new[]
        {
            "ApplicationCore",
            "AssetDefinition",
            "AssetRegistry",
            "ContentBrowser",
            "ContentBrowserData",
            "Engine",
            "InputCore",
            "InterchangeEngine",
            "Json",
            "MessageLog",
            "Projects",
            "PropertyEditor",
            "PythonScriptPlugin",
            "Slate",
            "SlateCore",
            "ToolMenus",
            "UnrealEd"
        });
    }
}
