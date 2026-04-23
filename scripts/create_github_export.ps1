param(
  [string]$OutputDir = "..\DB-Agent-github-export"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$root = (Resolve-Path ".").Path
$output = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDir)

if (Test-Path -LiteralPath $output) {
  Write-Host "Removing existing export directory: $output"
  Remove-Item -LiteralPath $output -Recurse -Force
}

New-Item -ItemType Directory -Force $output | Out-Null

$excludeDirs = @(
  ".git",
  ".idea",
  ".m2",
  "build",
  "cmake-build-debug",
  "cmake-build-release",
  "tools",
  "__pycache__",
  "target"
)

$excludeFiles = @(
  ".env",
  "*.pyc",
  "*.pyo",
  "*.log",
  "*.out",
  "*.err"
)

function Should-SkipDir($name) {
  foreach ($pattern in $excludeDirs) {
    if ($name -eq $pattern) {
      return $true
    }
  }
  return $false
}

function Should-SkipFile($name) {
  foreach ($pattern in $excludeFiles) {
    if ($name -like $pattern) {
      return $true
    }
  }
  return $false
}

function Copy-CleanTree($src, $dst) {
  foreach ($item in Get-ChildItem -LiteralPath $src -Force) {
    if ($item.PSIsContainer) {
      if (Should-SkipDir $item.Name) {
        continue
      }

      $childDst = Join-Path $dst $item.Name
      New-Item -ItemType Directory -Force $childDst | Out-Null
      Copy-CleanTree $item.FullName $childDst
    } else {
      if (Should-SkipFile $item.Name) {
        continue
      }
      Copy-Item -LiteralPath $item.FullName -Destination (Join-Path $dst $item.Name)
    }
  }
}

Copy-CleanTree $root $output

Write-Host "Created clean export: $output"
Write-Host "Next steps:"
Write-Host "  cd `"$output`""
Write-Host "  git init"
Write-Host "  git add ."
Write-Host "  git commit -m `"Initial clean TREE transaction demo`""
