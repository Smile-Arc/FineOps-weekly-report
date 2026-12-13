param([string]$CompilerPath)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    if (!$CompilerPath) {
        $compilerCandidates = @(
            (Join-Path $projectRoot '.tools\inno\ISCC.exe'),
            "${env:ProgramFiles}\Inno Setup 7\ISCC.exe",
            "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
            "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
        )
        $CompilerPath = $compilerCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    }
    if (!$CompilerPath -or !(Test-Path -LiteralPath $CompilerPath)) {
        throw 'Install Inno Setup 7, or pass -CompilerPath with the full ISCC.exe path.'
    }
    $payload = Join-Path $projectRoot 'release\FineOps-2.0.0'
    $manifest = Get-Content -LiteralPath (Join-Path $payload 'build-manifest.json') -Raw | ConvertFrom-Json
    foreach ($exe in $manifest.exe_sha256.PSObject.Properties) {
        $actualHash = (Get-FileHash -LiteralPath (Join-Path $payload $exe.Name) -Algorithm SHA256).Hash
        if ($actualHash -ine $exe.Value) { throw "Release executable hash mismatch: $($exe.Name)" }
    }
    foreach ($sum in Get-Content -LiteralPath (Join-Path $payload 'SHA256SUMS.txt')) {
        $expectedHash, $relativeName = $sum -split '  ', 2
        if ((Get-FileHash -LiteralPath (Join-Path $payload $relativeName) -Algorithm SHA256).Hash -ine $expectedHash) {
            throw "Release file hash mismatch: $relativeName"
        }
    }
    $compilerOutput = & $CompilerPath (Join-Path $PSScriptRoot 'FineOpsSetup.iss')
    $compilerExit = $LASTEXITCODE
    $compilerOutput | Write-Output
    if ($compilerExit) { throw 'Installer compilation failed' }
    $compilerVersion = [regex]::Match(($compilerOutput -join "`n"), 'Compiler engine version:\s+Inno Setup\s+([0-9.]+)').Groups[1].Value
    if (!$compilerVersion) { throw 'Compiler did not report its engine version' }
    $installer = Join-Path $projectRoot 'release\FineOps-2.0.0-Setup-x64.exe'
    $digest = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
    "$digest  $(Split-Path -Leaf $installer)" | Set-Content -LiteralPath "$installer.sha256" -Encoding utf8
    $installerInputs = @(
        (Join-Path $PSScriptRoot 'FineOpsSetup.iss'),
        (Join-Path $PSScriptRoot 'installer-theme.iss'),
        (Join-Path $PSScriptRoot 'installer-info.txt'),
        (Join-Path $PSScriptRoot 'generate-installer-assets.py'),
        (Join-Path $PSScriptRoot 'build-installer.ps1')
    ) + @(Get-ChildItem -LiteralPath (Join-Path $projectRoot 'assets\installer') -File | Select-Object -ExpandProperty FullName)
    $installerSources = [ordered]@{}
    foreach ($inputFile in $installerInputs) {
        $installerSources[[IO.Path]::GetRelativePath($projectRoot, $inputFile)] = (Get-FileHash -LiteralPath $inputFile -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    $installerManifest = [ordered]@{
        version = '2.0.0'
        interface_revision = 'FineOps 2.0.0 periodic peak statistics and timestamp coverage'
        setup_sha256 = $digest
        compiler_version = $compilerVersion
        installer_sources_sha256 = $installerSources
        payload_checksums_sha256 = (Get-FileHash -LiteralPath (Join-Path $payload 'SHA256SUMS.txt') -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    $installerManifest | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $projectRoot 'release\FineOps-2.0.0-Setup-x64.build.json') -Encoding utf8
    Get-Item -LiteralPath $installer | Select-Object FullName, Length
    Write-Output "SHA256: $digest"
} finally { Pop-Location }
