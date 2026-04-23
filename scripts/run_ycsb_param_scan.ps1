param(
  [ValidateSet("onefactor", "curves", "full")]
  [string]$Profile = "onefactor",
  [ValidateSet("probe", "spec")]
  [string]$Scenario = "probe",
  [ValidateSet("single", "scatter")]
  [string]$Layout = "scatter",
  [ValidateSet("cand", "hint")]
  [string]$CandidateSource = "hint",
  [ValidateSet("uniform", "zipfian")]
  [string]$RequestDistribution = "zipfian",
  [int]$Reps = 1,
  [int]$OperationCount = 1000,
  [string]$ResultDir = "results\ycsb_param_scan",
  [int]$BaseBranches = 8,
  [int]$BaseThreadCount = 16,
  [int]$BaseHotBuckets = 2,
  [int]$BaseSharedReads = 8,
  [int]$BaseAuxReads = 2,
  [int]$BaseMaxRetries = 2,
  [switch]$IncludeShortCert,
  [switch]$SkipLoad,
  [switch]$AllowFullGrid,
  [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Get-WorkloadPath {
  $hotSuffix = ""
  if ($CandidateSource -eq "hint") {
    $hotSuffix = "_hot"
  }

  $scatterSuffix = ""
  if ($Layout -eq "scatter") {
    $scatterSuffix = "_scatter"
  }

  return "external\YCSB\workloads\treeagent_${Scenario}${hotSuffix}${scatterSuffix}.properties"
}

function Get-RecordCount($branches, $hotBuckets, $sharedReads, $auxReads) {
  $perBucket = $sharedReads + ($branches * $auxReads) + 1
  if ($CandidateSource -eq "cand") {
    $perBucket += $branches
  }
  return $hotBuckets * $perBucket
}

function New-Case($dimension, $value, $branches, $threadCount, $hotBuckets, $sharedReads, $auxReads, $maxRetries) {
  return [PSCustomObject]@{
    dimension = $dimension
    scan_value = $value
    scenario = $Scenario
    layout = $Layout
    candidate_source = $CandidateSource
    request_distribution = $RequestDistribution
    branches = $branches
    threadcount = $threadCount
    hotbuckets = $hotBuckets
    sharedreads = $sharedReads
    auxreads = $auxReads
    maxretries = $maxRetries
    operationcount = $OperationCount
    recordcount = (Get-RecordCount $branches $hotBuckets $sharedReads $auxReads)
  }
}

function Add-OneFactorCases {
  $cases = New-Object System.Collections.Generic.List[object]

  foreach ($value in 2, 4, 8, 16, 32) {
    $cases.Add((New-Case "branches" $value $value $BaseThreadCount $BaseHotBuckets $BaseSharedReads $BaseAuxReads $BaseMaxRetries))
  }
  foreach ($value in 1, 4, 8, 16, 32) {
    $cases.Add((New-Case "threadcount" $value $BaseBranches $value $BaseHotBuckets $BaseSharedReads $BaseAuxReads $BaseMaxRetries))
  }
  foreach ($value in 1, 2, 4, 8, 16) {
    $cases.Add((New-Case "hotbuckets" $value $BaseBranches $BaseThreadCount $value $BaseSharedReads $BaseAuxReads $BaseMaxRetries))
  }
  foreach ($value in 0, 4, 8, 16) {
    $cases.Add((New-Case "sharedreads" $value $BaseBranches $BaseThreadCount $BaseHotBuckets $value $BaseAuxReads $BaseMaxRetries))
  }
  foreach ($value in 0, 2, 4, 8) {
    $cases.Add((New-Case "auxreads" $value $BaseBranches $BaseThreadCount $BaseHotBuckets $BaseSharedReads $value $BaseMaxRetries))
  }
  foreach ($value in 0, 1, 2, 4) {
    $cases.Add((New-Case "maxretries" $value $BaseBranches $BaseThreadCount $BaseHotBuckets $BaseSharedReads $BaseAuxReads $value))
  }

  return $cases
}

function Add-CurveCases {
  $cases = New-Object System.Collections.Generic.List[object]

  foreach ($value in 2, 4, 8, 16, 32) {
    $cases.Add((New-Case "branches" $value $value $BaseThreadCount $BaseHotBuckets $BaseSharedReads $BaseAuxReads $BaseMaxRetries))
  }
  foreach ($value in 0, 4, 8, 16) {
    $cases.Add((New-Case "sharedreads" $value $BaseBranches $BaseThreadCount $BaseHotBuckets $value $BaseAuxReads $BaseMaxRetries))
  }
  foreach ($value in 1, 2, 4, 8, 16) {
    $cases.Add((New-Case "hotbuckets" $value $BaseBranches $BaseThreadCount $value $BaseSharedReads $BaseAuxReads $BaseMaxRetries))
  }

  return $cases
}

function Add-FullGridCases {
  if (-not $AllowFullGrid) {
    throw "Profile full expands to 8000 parameter points before modes/reps. Re-run with -AllowFullGrid if this is intentional."
  }

  $cases = New-Object System.Collections.Generic.List[object]
  foreach ($branches in 2, 4, 8, 16, 32) {
    foreach ($threadCount in 1, 4, 8, 16, 32) {
      foreach ($hotBuckets in 1, 2, 4, 8, 16) {
        foreach ($sharedReads in 0, 4, 8, 16) {
          foreach ($auxReads in 0, 2, 4, 8) {
            foreach ($maxRetries in 0, 1, 2, 4) {
              $value = "b${branches}_t${threadCount}_h${hotBuckets}_s${sharedReads}_a${auxReads}_r${maxRetries}"
              $cases.Add((New-Case "full" $value $branches $threadCount $hotBuckets $sharedReads $auxReads $maxRetries))
            }
          }
        }
      }
    }
  }
  return $cases
}

function Invoke-Ycsb($phase, $workloadPath, $mode, $case, $outputPath) {
  $recordCount = [int]$case.recordcount
  $operationCount = $OperationCount
  if ($phase -eq "load") {
    $operationCount = $recordCount
  }

  $command = "external\YCSB\bin\ycsb.bat $phase dataagent -P $workloadPath " +
    "-p treeagent.mode=$mode " +
    "-p treeagent.scenario=$($case.scenario) " +
    "-p treeagent.layout=$($case.layout) " +
    "-p treeagent.candidatesource=$($case.candidate_source) " +
    "-p treeagent.branches=$($case.branches) " +
    "-p treeagent.sharedreads=$($case.sharedreads) " +
    "-p treeagent.auxreads=$($case.auxreads) " +
    "-p treeagent.hotbuckets=$($case.hotbuckets) " +
    "-p treeagent.maxretries=$($case.maxretries) " +
    "-p requestdistribution=$($case.request_distribution) " +
    "-p recordcount=$recordCount " +
    "-p operationcount=$operationCount " +
    "-p threadcount=$($case.threadcount) " +
    "> `"$outputPath`" 2>&1"

  if ($DryRun) {
    Write-Host "[dry-run] cmd /c $command"
    return 0
  }

  Write-Host "[$phase] $mode $($case.dimension)=$($case.scan_value) rep output=$outputPath"
  cmd /c $command
  return $LASTEXITCODE
}

New-Item -ItemType Directory -Force $ResultDir | Out-Null
$workloadPath = Get-WorkloadPath
if (-not (Test-Path $workloadPath)) {
  throw "Workload file not found: $workloadPath"
}

if ($Profile -eq "onefactor") {
  $cases = Add-OneFactorCases
} elseif ($Profile -eq "curves") {
  $cases = Add-CurveCases
} else {
  $cases = Add-FullGridCases
}

$modes = @("baseline", "tree")
if ($IncludeShortCert -and $Scenario -eq "spec") {
  $modes = @("baseline", "baseline_shortcert", "tree")
}

$manifest = New-Object System.Collections.Generic.List[object]
$caseIndex = 0
foreach ($case in $cases) {
  $caseIndex += 1
  foreach ($mode in $modes) {
    for ($rep = 1; $rep -le $Reps; $rep++) {
      $stem = "{0:D4}_{1}_{2}_b{3}_t{4}_h{5}_s{6}_a{7}_r{8}_{9}_rep{10}" -f `
        $caseIndex, $case.dimension, $case.scan_value, $case.branches, $case.threadcount, `
        $case.hotbuckets, $case.sharedreads, $case.auxreads, $case.maxretries, $mode, $rep
      $loadOut = Join-Path $ResultDir "${stem}_load.txt"
      $runOut = Join-Path $ResultDir "${stem}.txt"

      $loadExitCode = 0
      if (-not $SkipLoad) {
        $loadExitCode = Invoke-Ycsb "load" $workloadPath $mode $case $loadOut
      }

      $runExitCode = Invoke-Ycsb "run" $workloadPath $mode $case $runOut

      $manifest.Add([PSCustomObject]@{
        profile = $Profile
        dimension = $case.dimension
        scan_value = $case.scan_value
        scenario = $case.scenario
        layout = $case.layout
        candidate_source = $case.candidate_source
        request_distribution = $case.request_distribution
        branches = $case.branches
        threadcount = $case.threadcount
        hotbuckets = $case.hotbuckets
        sharedreads = $case.sharedreads
        auxreads = $case.auxreads
        maxretries = $case.maxretries
        operationcount = $case.operationcount
        recordcount = $case.recordcount
        mode = $mode
        rep = $rep
        load_output = $loadOut
        run_output = $runOut
        load_exit_code = $loadExitCode
        run_exit_code = $runExitCode
      })
    }
  }
}

$manifestPath = Join-Path $ResultDir "scan_manifest.csv"
$manifest | Export-Csv -NoTypeInformation -Encoding UTF8 $manifestPath

if (-not $DryRun) {
  python scripts\summarize_ycsb_param_scan.py --result-dir $ResultDir
  python scripts\plot_ycsb_param_scan.py --result-dir $ResultDir
}

Write-Host "Wrote manifest: $manifestPath"
