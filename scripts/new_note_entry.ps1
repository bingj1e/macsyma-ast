param(
    [string]$Date = (Get-Date -Format "yyyy-MM-dd"),
    [string]$IterationId = "",
    [string]$Goal = "TBD",
    [string]$Changes = "TBD",
    [string]$Why = "TBD",
    [string]$Risks = "TBD",
    [string]$Verification = "TBD",
    [string]$Next = "TBD"
)

$ErrorActionPreference = "Stop"

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$notesDir = Join-Path $repoRoot "notes"
if (-not (Test-Path $notesDir)) {
    New-Item -Path $notesDir -ItemType Directory | Out-Null
}

$noteFile = Join-Path $notesDir "$Date.md"
if (-not (Test-Path $noteFile)) {
    $header = @(
        "# Iteration Notes - $Date",
        "",
        "This file records important points for each implementation iteration.",
        ""
    )
    Set-Content -Path $noteFile -Value ($header -join "`n") -Encoding utf8
}

if ([string]::IsNullOrWhiteSpace($IterationId)) {
    $existing = Select-String -Path $noteFile -Pattern "^##\s+" -ErrorAction SilentlyContinue
    $seq = if ($existing) { $existing.Count + 1 } else { 1 }
    $IterationId = "{0}-{1:D2}" -f $Date, $seq
}

$entry = @(
    "",
    "## $IterationId",
    "- Iteration ID: $IterationId",
    "- Goal: $Goal",
    "- Changes: $Changes",
    "- Why: $Why",
    "- Risks: $Risks",
    "- Verification: $Verification",
    "- Next: $Next",
    ""
)

Add-Content -Path $noteFile -Value ($entry -join "`n") -Encoding utf8

Write-Output "Note updated: $noteFile"
Write-Output "Iteration ID: $IterationId"
