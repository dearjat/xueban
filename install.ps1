<#
.SYNOPSIS
  Install the XueBan study-companion skill.

.DESCRIPTION
  Copies the files the skill needs at runtime (SKILL.md, scripts, references,
  assets, LICENSE) into "<skills root>\xueban". Your study data lives in your
  study folder (.xueban\), not in the skill folder, so reinstalling is safe.

.PARAMETER Target
  dsh     -> $env:DSH_HOME\skills or ~\.dsh\skills        (DeepSeek Harness, default)
  agents  -> $env:DSH_AGENTS_HOME\skills or ~\.agents\skills
  claude  -> ~\.claude\skills                             (Claude Code)
  codex   -> ~\.codex\skills                              (Codex CLI)
  <path>  -> any skills root directory

.PARAMETER Force
  Replace an existing installation.

.EXAMPLE
  .\install.ps1
.EXAMPLE
  .\install.ps1 -Target agents -Force
#>
param(
    [string]$Target = "dsh",
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$src = $PSScriptRoot
$userHome = [Environment]::GetFolderPath("UserProfile")

switch ($Target.ToLower()) {
    "dsh" {
        if ($env:DSH_HOME) { $root = Join-Path $env:DSH_HOME "skills" } else { $root = Join-Path $userHome ".dsh\skills" }
    }
    "agents" {
        if ($env:DSH_AGENTS_HOME) { $root = Join-Path $env:DSH_AGENTS_HOME "skills" } else { $root = Join-Path $userHome ".agents\skills" }
    }
    "claude" { $root = Join-Path $userHome ".claude\skills" }
    "codex"  { $root = Join-Path $userHome ".codex\skills" }
    default  { $root = $Target }
}

$dest = Join-Path $root "xueban"
$srcFull = (Resolve-Path $src).Path.TrimEnd('\')
if ((Test-Path $dest) -and ((Resolve-Path $dest).Path.TrimEnd('\') -eq $srcFull)) {
    Write-Host "Already installed here (this folder is the skill itself): $dest"
    exit 0
}

if (Test-Path $dest) {
    if (-not $Force) {
        Write-Host "Target already exists: $dest"
        Write-Host "Re-run with -Force to update it (your study data is stored elsewhere and is not touched)."
        exit 1
    }
    Remove-Item -Recurse -Force -LiteralPath $dest
}

New-Item -ItemType Directory -Force -Path $dest | Out-Null
foreach ($item in @("SKILL.md", "scripts", "references", "assets", "LICENSE")) {
    $from = Join-Path $src $item
    if (-not (Test-Path $from)) { throw "Missing $item next to install.ps1 - run this script from the repository root." }
    Copy-Item -Recurse -Force -LiteralPath $from -Destination $dest
}

Write-Host "Installed XueBan to: $dest"
Write-Host "DeepSeek Harness picks up new skills automatically. Open a study folder and say '/xueban' or ask it to quiz you."
