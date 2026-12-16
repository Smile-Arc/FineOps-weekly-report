param(
    [switch]$Run,
    [switch]$CompileOnly,
    [switch]$KeepInstalled,
    [switch]$Finish,
    [switch]$IsolatedIdentity,
    [string]$IsolatedSetupPath,
    [ValidatePattern('^installer-smoke(?:-[a-z0-9]+)*$')]
    [string]$TestName = 'installer-smoke'
)
$ErrorActionPreference = 'Stop'
if ($PSBoundParameters.ContainsKey('IsolatedSetupPath')) { throw 'External setup paths are not allowed.' }
if ($CompileOnly) {
    if ($Run -or $Finish -or $KeepInstalled) { throw 'CompileOnly cannot be combined with lifecycle switches.' }
} elseif (!$Run -or !$IsolatedIdentity) {
    throw 'Actual lifecycle checks require both -Run and -IsolatedIdentity.'
}
if ($Finish -and $KeepInstalled) { throw 'Finish and KeepInstalled are mutually exclusive.' }
if ($PSVersionTable.PSVersion.Major -lt 7) { throw 'Use PowerShell 7 for installer verification.' }
$projectRoot = Split-Path -Parent $PSScriptRoot
$testRoot = Join-Path (Join-Path $projectRoot 'test-results') $TestName
$installDir = Join-Path $testRoot '安装位置'
$isolatedDataDir = Join-Path $testRoot 'isolated-user-data'
$appTitle = 'FineOps Cron验收'
$appId = 'FineOpsWeeklyReport.CronVerification'
$registryPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\${appId}_is1"
$groupName = 'FineOps Cron安装验收'
$buildDir = Join-Path $testRoot 'isolated-setup'
$setup = Join-Path $buildDir 'FineOps-2.1.0-Setup-x64.exe'
$payload = Join-Path $projectRoot 'release\FineOps-2.1.0'
foreach ($dir in @((Split-Path -Parent $testRoot), $testRoot, $buildDir, $installDir, $isolatedDataDir)) {
    if ((Test-Path -LiteralPath $dir) -and ((Get-Item -LiteralPath $dir -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Refusing redirected test directory.'
    }
}
if (!$Finish) {
    if (Test-Path -LiteralPath $testRoot) { throw 'Use a fresh TestName for every build.' }
    $compiler = @(
        (Join-Path $projectRoot '.tools\inno\ISCC.exe'),
        "${env:ProgramFiles}\Inno Setup 7\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
    ) | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
    if (!$compiler) { throw 'Inno Setup compiler not found.' }
    $source = Join-Path $projectRoot 'build\FineOpsSetup.iss'
    $settings = @(Get-Content -LiteralPath $source -Encoding utf8 | Where-Object { $_ -match '^\s*AppId\s*=' })
    if ($settings.Count -ne 1 -or $settings[0] -cne 'AppId={#InstallerAppId}') { throw 'Unexpected AppId directive.' }
    New-Item -ItemType Directory -Path $buildDir | Out-Null
    & $compiler /Q '/DVerificationBuild=1' "/DInstallerAppId=$appId" "/DAppTitle=$appTitle" "/DOutputPath=$buildDir" $source
    if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $setup -PathType Leaf)) { throw 'Isolated build failed.' }
}
if ([Diagnostics.FileVersionInfo]::GetVersionInfo($setup).FileDescription.TrimEnd() -cne "$appTitle 安装程序") {
    throw 'Unexpected installer identity.'
}
if ($CompileOnly) { Write-Output "Isolated build verified: $setup"; return }
$shellFolders = Get-ItemProperty -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders'
$desktopLink = Join-Path $shellFolders.Desktop "$appTitle.lnk"
$groupDir = Join-Path $shellFolders.Programs $groupName
if (!$Finish) {
    if (Test-Path -LiteralPath $registryPath) { throw 'An existing FineOps installation is registered; refusing to touch it.' }
    if ((Test-Path -LiteralPath $desktopLink) -or (Test-Path -LiteralPath $groupDir)) { throw 'Test shortcut paths already exist; refusing to overwrite them.' }
    if (Test-Path -LiteralPath $installDir) { throw 'Test install directory already exists; use a fresh test directory.' }
}
New-Item -ItemType Directory -Path $testRoot -Force | Out-Null
$proof = [ordered]@{
    setup_sha256 = (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash.ToLowerInvariant()
    release_setup_sha256 = (Get-FileHash -LiteralPath (Join-Path $projectRoot 'release\FineOps-2.1.0-Setup-x64.exe') -Algorithm SHA256).Hash.ToLowerInvariant()
    isolated_identity = [bool]$IsolatedIdentity
    installer_identity = $appId
    time_beijing = [TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([DateTimeOffset]::UtcNow, 'China Standard Time').ToString('o')
    scope = 'Actual setup; isolated Chinese install path; temporary named shortcuts; HKCU app registration; no business data or scheduled tasks'
    test_directory = $testRoot
    upgrade_scope = 'Same-version overwrite installation; not a cross-version migration test'
    checks = [ordered]@{}
    success = $false
}
function Check([bool]$Condition, [string]$Name) {
    if (!$Condition) { throw "Installer verification failed: $Name" }
    $proof.checks[$Name] = $true
}
function Invoke-Setup([string]$LogName) {
    Check ((Get-FileHash -LiteralPath $setup).Hash -eq $proof.setup_sha256) "$LogName verified setup hash"
    $setupArgs = @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-',
        "/DIR=`"$installDir`"", "/GROUP=`"$groupName`"", '/TASKS=desktopicon',
        "/LOG=`"$(Join-Path $testRoot $LogName)`"")
    $process = Start-Process -FilePath $setup -ArgumentList $setupArgs -WindowStyle Hidden -PassThru -Wait
    Check ($process.ExitCode -eq 0) "$LogName exit zero"
}
$uninstaller = Join-Path $installDir 'unins000.exe'
$appExe = Join-Path $installDir 'FineOps周报助手.exe'
$reportMarker = Join-Path $installDir '用户生成文件保留.txt'
$configMarker = Join-Path $isolatedDataDir 'config.json'
if (!$Finish) {
Invoke-Setup 'install.log'
Check (Test-Path -LiteralPath $registryPath) 'current user uninstall registration'
$registration = Get-ItemProperty -LiteralPath $registryPath
Check ($registration.DisplayVersion -eq '2.1.0') 'installed version'
Check ([IO.Path]::GetFullPath($registration.InstallLocation).TrimEnd('\') -eq $installDir.TrimEnd('\')) 'selected install directory'
function Check-Payload([string]$Stage) {
    foreach ($source in Get-ChildItem -LiteralPath $payload -File -Recurse) {
        $relative = [IO.Path]::GetRelativePath($payload, $source.FullName)
        Check ((Get-FileHash -LiteralPath (Join-Path $installDir $relative)).Hash -eq (Get-FileHash -LiteralPath $source.FullName).Hash) "$Stage payload $relative"
    }
}
Check-Payload 'install'
$wshShell = New-Object -ComObject WScript.Shell
$shortcut = $wshShell.CreateShortcut($desktopLink)
Check ($shortcut.TargetPath -eq $appExe) 'desktop shortcut target'
$demoLink = Join-Path $groupDir "${appTitle}（演示模式）.lnk"
$demo = $wshShell.CreateShortcut($demoLink)
Check (($demo.TargetPath -eq $appExe) -and ($demo.Arguments -eq '--demo')) 'start menu demo shortcut'
Check ($wshShell.CreateShortcut((Join-Path $groupDir "$appTitle.lnk")).TargetPath -eq $appExe) 'start menu app shortcut'
Check ($wshShell.CreateShortcut((Join-Path $groupDir '使用说明.lnk')).TargetPath -eq (Join-Path $installDir '使用说明.md')) 'start menu guide shortcut'
Check (Test-Path -LiteralPath (Join-Path $groupDir "卸载 $appTitle.lnk")) 'start menu uninstall shortcut'
'synthetic user generated report marker' | Set-Content -LiteralPath $reportMarker -Encoding utf8
$reportMarkerHash = (Get-FileHash -LiteralPath $reportMarker).Hash
New-Item -ItemType Directory -Path $isolatedDataDir -Force | Out-Null
'{"synthetic":true,"not_a_real_credential":true}' | Set-Content -LiteralPath $configMarker -Encoding utf8
$markerHash = (Get-FileHash -LiteralPath $configMarker).Hash
Invoke-Setup 'upgrade.log'
Check-Payload 'upgrade'
Check ((Get-FileHash -LiteralPath $reportMarker).Hash -eq $reportMarkerHash) 'upgrade preserves generated files'
Check ((Get-FileHash -LiteralPath $configMarker).Hash -eq $markerHash) 'upgrade preserves isolated config'
$previousDataDir = $env:FINEOPS_DATA_DIR
try {
    $env:FINEOPS_DATA_DIR = $isolatedDataDir
    $cliOutput = & (Join-Path $installDir 'FineOpsCLI.exe') --version
} finally { $env:FINEOPS_DATA_DIR = $previousDataDir }
$proof['uninstaller_sha256'] = (Get-FileHash -LiteralPath $uninstaller).Hash
Check (($LASTEXITCODE -eq 0) -and ($cliOutput -match '2.1.0')) 'installed CLI launches'
if ($KeepInstalled) {
    $proof['kept_for_desktop_check'] = $true
    $proof['config_marker_hash'] = $markerHash
    $proof['report_marker_hash'] = $reportMarkerHash
    $proof | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $testRoot 'evidence-before-uninstall.json') -Encoding utf8
    Write-Output "Ready for desktop check: $appExe"
    exit 0
}
} else {
    $savedProof = Get-Content -LiteralPath (Join-Path $testRoot 'evidence-before-uninstall.json') -Raw | ConvertFrom-Json -AsHashtable
    if ($savedProof.setup_sha256 -ne $proof.setup_sha256) { throw 'Installer changed after install verification' }
    if (!$savedProof.isolated_identity -or $savedProof.installer_identity -cne $appId -or
        $savedProof.test_directory -ne $testRoot -or !$savedProof.kept_for_desktop_check -or
        $savedProof.release_setup_sha256 -ne $proof.release_setup_sha256) { throw 'Wrong verification evidence.' }
    $proof = $savedProof
    $markerHash = $proof.config_marker_hash
    $reportMarkerHash = $proof.report_marker_hash
}
$registration = Get-ItemProperty -LiteralPath $registryPath
if ([IO.Path]::GetFullPath($registration.InstallLocation).TrimEnd('\') -ne $installDir.TrimEnd('\')) { throw 'Unexpected registered location; refusing to uninstall' }
Check ((Get-FileHash -LiteralPath $uninstaller).Hash -eq $proof.uninstaller_sha256) 'verified uninstaller hash'
$process = Start-Process -FilePath $uninstaller -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',"/LOG=`"$(Join-Path $testRoot 'uninstall.log')`"") -WindowStyle Hidden -PassThru -Wait
Check ($process.ExitCode -eq 0) 'uninstall exits zero'
Check (!(Test-Path -LiteralPath $registryPath)) 'uninstall removes registration'
Check (!(Test-Path -LiteralPath $desktopLink)) 'uninstall removes desktop shortcut'
Check (!(Test-Path -LiteralPath $groupDir)) 'uninstall removes start menu group'
Check (!(Test-Path -LiteralPath $appExe)) 'uninstall removes program'
foreach ($source in Get-ChildItem -LiteralPath $payload -File -Recurse) {
    $relative = [IO.Path]::GetRelativePath($payload, $source.FullName)
    Check (!(Test-Path -LiteralPath (Join-Path $installDir $relative))) "uninstall removes payload $relative"
}
Check (!(Test-Path -LiteralPath $uninstaller)) 'uninstall removes uninstaller'
Check ((Get-FileHash -LiteralPath $reportMarker).Hash -eq $reportMarkerHash) 'uninstall preserves generated files'
Check ((Get-FileHash -LiteralPath $configMarker).Hash -eq $markerHash) 'uninstall preserves isolated config'
$proof.success = $true
$proof | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $testRoot 'installer-verification.json') -Encoding utf8
Write-Output "Installer checks passed. Evidence: $testRoot\installer-verification.json"
