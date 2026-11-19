#include "ArtPipelineToolsModule.h"

#include "Framework/Application/SlateApplication.h"
#include "Framework/Commands/UIAction.h"
#include "Framework/Docking/TabManager.h"
#include "ToolMenus.h"
#include "Import/ArtImportCheck.h"
#include "UI/SArtAuditTab.h"
#include "UI/SArtImportCheckTab.h"
#include "UI/SArtPipelineTab.h"
#include "Widgets/Docking/SDockTab.h"

#define LOCTEXT_NAMESPACE "FArtPipelineToolsModule"

const FName FArtPipelineToolsModule::AuditTabName(TEXT("ArtPipelineAudit"));
const FName FArtPipelineToolsModule::ImportCheckTabName(TEXT("ArtPipelineImportCheck"));
const FName FArtPipelineToolsModule::PipelineTabName(TEXT("ArtPipelinePipeline"));

void FArtPipelineToolsModule::StartupModule()
{
    FArtImportCheck::Get().Startup();
    FGlobalTabmanager::Get()->RegisterNomadTabSpawner(
        AuditTabName, FOnSpawnTab::CreateRaw(this, &FArtPipelineToolsModule::SpawnAuditTab))
        .SetDisplayName(LOCTEXT("AuditTabTitle", "资源审查"))
        .SetMenuType(ETabSpawnerMenuType::Hidden);
    FGlobalTabmanager::Get()->RegisterNomadTabSpawner(
        ImportCheckTabName, FOnSpawnTab::CreateRaw(this, &FArtPipelineToolsModule::SpawnImportCheckTab))
        .SetDisplayName(LOCTEXT("ImportCheckTabTitle", "资源导入检查"))
        .SetMenuType(ETabSpawnerMenuType::Hidden);
    FGlobalTabmanager::Get()->RegisterNomadTabSpawner(
        PipelineTabName, FOnSpawnTab::CreateRaw(this, &FArtPipelineToolsModule::SpawnPipelineTab))
        .SetDisplayName(LOCTEXT("PipelineTabTitle", "管线"))
        .SetMenuType(ETabSpawnerMenuType::Hidden);

    UToolMenus::RegisterStartupCallback(
        FSimpleMulticastDelegate::FDelegate::CreateRaw(this, &FArtPipelineToolsModule::RegisterMenus));
}

void FArtPipelineToolsModule::ShutdownModule()
{
    FArtImportCheck::Get().Shutdown();
    UToolMenus::UnRegisterStartupCallback(this);
    UToolMenus::UnregisterOwner(this);
    if (FSlateApplication::IsInitialized())
    {
        FGlobalTabmanager::Get()->UnregisterNomadTabSpawner(AuditTabName);
        FGlobalTabmanager::Get()->UnregisterNomadTabSpawner(ImportCheckTabName);
        FGlobalTabmanager::Get()->UnregisterNomadTabSpawner(PipelineTabName);
    }
}

void FArtPipelineToolsModule::RegisterMenus()
{
    FToolMenuOwnerScoped OwnerScoped(this);
    UToolMenu* ToolsMenu = UToolMenus::Get()->ExtendMenu(TEXT("LevelEditor.MainMenu.Tools"));
    FToolMenuSection& Section = ToolsMenu->FindOrAddSection(TEXT("ArtPipelineTools"));
    Section.AddSubMenu(
        TEXT("ArtPipelineTools"),
        LOCTEXT("ArtPipelineMenu", "Art Pipeline"),
        LOCTEXT("ArtPipelineMenuTooltip", "资源审查、导入检查与管线面板"),
        FNewToolMenuDelegate::CreateLambda([](UToolMenu* SubMenu)
        {
            FToolMenuSection& Tabs = SubMenu->AddSection(TEXT("Tabs"));
            const TPair<FName, FText> Entries[] = {
                {AuditTabName, LOCTEXT("OpenAudit", "资源审查")},
                {ImportCheckTabName, LOCTEXT("OpenImportCheck", "资源导入检查")},
                {PipelineTabName, LOCTEXT("OpenPipeline", "管线")},
            };
            for (const TPair<FName, FText>& Entry : Entries)
            {
                const FName TabName = Entry.Key;
                Tabs.AddMenuEntry(
                    TabName,
                    Entry.Value,
                    FText::GetEmpty(),
                    FSlateIcon(),
                    FUIAction(FExecuteAction::CreateLambda([TabName]()
                    {
                        FGlobalTabmanager::Get()->TryInvokeTab(TabName);
                    })));
            }
        }));
}

TSharedRef<SDockTab> FArtPipelineToolsModule::SpawnAuditTab(const FSpawnTabArgs& Args)
{
    return SNew(SDockTab)
        .TabRole(ETabRole::NomadTab)
        [
            SNew(SArtAuditTab)
        ];
}

TSharedRef<SDockTab> FArtPipelineToolsModule::SpawnImportCheckTab(const FSpawnTabArgs& Args)
{
    return SNew(SDockTab).TabRole(ETabRole::NomadTab)[SNew(SArtImportCheckTab)];
}

TSharedRef<SDockTab> FArtPipelineToolsModule::SpawnPipelineTab(const FSpawnTabArgs& Args)
{
    return SNew(SDockTab).TabRole(ETabRole::NomadTab)[SNew(SArtPipelineTab)];
}

IMPLEMENT_MODULE(FArtPipelineToolsModule, ArtPipelineTools)

#undef LOCTEXT_NAMESPACE
