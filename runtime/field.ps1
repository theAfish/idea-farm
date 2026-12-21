$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not $args.Count) { $args = @('doctor') }
    & wsl.exe -d Ubuntu -- bash ./launch.sh @args
    if ($LASTEXITCODE) { throw "Idea Farm exited with $LASTEXITCODE" }
} finally { Pop-Location }
