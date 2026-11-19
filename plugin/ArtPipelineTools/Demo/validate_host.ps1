[CmdletBinding()]
param(
    [ValidateSet('Check', 'Build', 'Automation')][string]$Mode = 'Check',
    [Parameter(Mandatory)][string]$EngineRoot,
    [Parameter(Mandatory)][string]$Project,
    [string]$RepoRoot = '',
    [string]$EvidenceRoot = ''
)
$ErrorActionPreference = 'Stop'
if (!$RepoRoot) { $RepoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../..')) }
$RepoRoot = (Resolve-Path -LiteralPath $RepoRoot).Path
$projectFile = Get-Item -LiteralPath $Project
$version = Get-Content -LiteralPath (Join-Path $EngineRoot 'Engine/Build/Build.version') -Raw | ConvertFrom-Json
if ("$($version.MajorVersion).$($version.MinorVersion).$($version.PatchVersion)" -ne '5.8.3') {
    throw 'This handoff targets UE 5.8.3. Verify the target version before changing it.'
}
$sourcePlugin = Join-Path $RepoRoot 'plugin/ArtPipelineTools'
$installedPlugin = Join-Path $projectFile.DirectoryName 'Plugins/ArtPipelineTools'
$sourceFiles = @(Get-Item -LiteralPath (Join-Path $sourcePlugin 'ArtPipelineTools.uplugin'))
foreach ($folder in @('Source', 'Content/Python', 'Config', 'Rules')) {
    $sourceFiles += Get-ChildItem -LiteralPath (Join-Path $sourcePlugin $folder) -File -Recurse |
        Where-Object { $_.Extension -in @('.h', '.cpp', '.cs', '.py', '.ini', '.json') -and $_.FullName -notmatch '[\\/](__pycache__|Binaries|Intermediate)[\\/]' }
}
$differences = @()
foreach ($file in $sourceFiles) {
    $relative = $file.FullName.Substring($sourcePlugin.Length).TrimStart('\', '/')
    $installed = Join-Path $installedPlugin $relative
    if (!(Test-Path -LiteralPath $installed -PathType Leaf) -or
        (Get-FileHash -LiteralPath $file.FullName).Hash -ne (Get-FileHash -LiteralPath $installed).Hash) { $differences += $relative }
}
Write-Output "UE 5.8.3 CL $($version.Changelist); mode=$Mode; project=$Project"
if ($differences.Count) {
    Write-Output 'HOST_SOURCE_SYNC_REQUIRED: compare and manually merge these files into the installed plugin:'
    $differences | Write-Output
    if ($Mode -ne 'Check') { throw 'Plugin source differs. Nothing was compiled or launched.' }
    return
}
Write-Output 'HOST_SOURCE_MATCH: source files match; this does not prove compiled binaries or UI acceptance.'
if ($Mode -eq 'Check') { return }
if (Get-Process -Name UnrealEditor,UnrealEditor-Cmd -ErrorAction SilentlyContinue) { throw 'Close Unreal Editor before this full build or automation run.' }
if (!$EvidenceRoot) { $EvidenceRoot = Join-Path $RepoRoot 'local_exports/ue_host_evidence' }
$runDir = Join-Path $EvidenceRoot ((Get-Date -Format 'yyyyMMdd_HHmmss') + '_' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $runDir -ErrorAction Stop | Out-Null
if ($Mode -eq 'Build') {
    & (Join-Path $EngineRoot 'Engine/Build/BatchFiles/Build.bat') ($projectFile.BaseName + 'Editor') Win64 Development "-Project=$Project" -WaitMutex 2>&1 |
        Tee-Object -FilePath (Join-Path $runDir 'build.log')
    $result = $LASTEXITCODE
    if ($result -ne 0) { throw "Build failed ($result). See $runDir. Stop; do not repeatedly retry Live Coding conflicts." }
    Write-Output "BUILD_EXIT_ZERO: $runDir. Next run Automation, then the UI checklist."
} else {
    $reportDir = Join-Path $runDir 'automation'
    $logPath = Join-Path $runDir 'automation.log'
    & (Join-Path $EngineRoot 'Engine/Binaries/Win64/UnrealEditor-Cmd.exe') $Project `
        '-ExecCmds=Automation RunTests ArtPipeline' '-TestExit=Automation Test Queue Empty' `
        -unattended -nullrhi -nosplash "-ArtPipelineRepoRoot=$RepoRoot" "-ReportExportPath=$reportDir" "-abslog=$logPath"
    $result = $LASTEXITCODE
    $indexPath = Join-Path $reportDir 'index.json'
    if ($result -ne 0 -or !(Test-Path -LiteralPath $indexPath)) { throw "Automation did not produce a usable report ($result). Inspect $runDir." }
    $log = Get-Content -LiteralPath $logPath -Raw
    if ($log -notmatch 'Automation Test Queue Empty') { throw "Automation completion marker missing: $runDir" }
    Write-Output "AUTOMATION_REPORT_READY: $indexPath"
    Write-Output 'Inspect all ArtPipeline test states and failure count in index.json; this marker alone is not a test-pass or UI acceptance claim.'
}
