$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    if (!(Test-Path '.venv\Scripts\python.exe')) { python -m venv .venv }
    & '.venv\Scripts\python.exe' -m pip install --index-url https://pypi.org/simple -r requirements-build.txt
    if ($LASTEXITCODE) { throw 'Dependency installation failed' }
    New-Item -ItemType Directory -Force -Path 'test-results' | Out-Null
    $testLog = Join-Path $projectRoot 'test-results\unittest.log'
    & '.venv\Scripts\python.exe' -X utf8 -c "import subprocess,sys; log=open(sys.argv[1], 'wb'); sys.exit(subprocess.call([sys.executable, '-X', 'utf8', '-m', 'unittest', 'discover', '-s', 'tests', '-v'], stdout=log, stderr=log))" $testLog
    $testExit = $LASTEXITCODE
    Get-Content -LiteralPath $testLog -Encoding utf8 -Tail 30
    if ($testExit) { throw "Tests failed. See $testLog" }
    & '.venv\Scripts\python.exe' -m PyInstaller --clean --noconfirm --workpath build_exe --distpath dist 'build\FineOps周报填报.spec'
    if ($LASTEXITCODE) { throw 'Build failed' }
} finally { Pop-Location }
