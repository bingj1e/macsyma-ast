param(
    [string]$Goal = "Run round iteration pipeline",
    [string]$Changes = "AST-first dispatch and core migration checks",
    [string]$Why = "Keep iteration quality and records consistent",
    [string]$Risks = "TBD",
    [string]$Next = "Continue next planned migration step"
)

$ErrorActionPreference = "Stop"
if ($PSVersionTable.PSVersion.Major -ge 7) {
    $PSNativeCommandUseErrorActionPreference = $false
}

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$start = Get-Date

Push-Location $repoRoot
try {
    Write-Output "[1/5] Running regression tests..."
    $testOutput = & cmd /c "python -m unittest -q 2>&1"
    $testExit = $LASTEXITCODE
    $testText = ($testOutput | Out-String).TrimEnd()
    if ($testText) {
        Write-Output $testText
    }
    if ($testExit -ne 0) {
        Write-Error "Regression tests failed."
        exit $testExit
    }

    $testCount = 0
    if ($testText -match "Ran\s+(\d+)\s+tests") {
        $testCount = [int]$Matches[1]
    }

    Write-Output "[2/5] Running py_compile checks..."
    $compileTargets = @("Macsyma.py") + (Get-ChildItem -Path "macsyma" -Filter "*.py" | ForEach-Object { $_.FullName }) + @("test_macsyma.py")
    $compileOutput = & python -m py_compile @compileTargets 2>&1
    $compileExit = $LASTEXITCODE
    $compileText = ($compileOutput | Out-String).TrimEnd()
    if ($compileText) {
        Write-Output $compileText
    }
    if ($compileExit -ne 0) {
        Write-Error "py_compile failed."
        exit $compileExit
    }

    $elapsed = (Get-Date) - $start
    $seconds = [Math]::Round($elapsed.TotalSeconds, 2)
    $verification = "python -m unittest -q passed ($testCount tests); py_compile passed; elapsed=${seconds}s"

    Write-Output "[3/5] Measuring AST-native coverage..."
    $rawTextOutput = & python scripts\measure_rawtext.py 2>&1
    $rawTextExit = $LASTEXITCODE
    $rawTextText = ($rawTextOutput | Out-String).TrimEnd()
    if ($rawTextText) {
        Write-Output $rawTextText
    }
    if ($rawTextExit -ne 0) {
        Write-Error "RawTextNode measurement failed."
        exit $rawTextExit
    }
    $rawTextSummary = ($rawTextOutput | Select-Object -First 1 | Out-String).Trim()

    Write-Output "[4/5] Appending iteration note (UTF-8)..."
    $noteScript = Join-Path $PSScriptRoot "new_note_entry.ps1"
    $verification = "$verification; $rawTextSummary"
    & $noteScript -Goal $Goal -Changes $Changes -Why $Why -Risks $Risks -Verification $verification -Next $Next

    Write-Output "[5/5] Summary"
    Write-Output "Regression: PASS"
    Write-Output "Compile: PASS"
    Write-Output "AST-native coverage: PASS"
    Write-Output "Elapsed: ${seconds}s"
    Write-Output "Suggested next version: 4.5.0"
}
finally {
    Pop-Location
}
