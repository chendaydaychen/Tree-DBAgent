param(
  [int]$Reps = 3,
  [string]$ResultDir = "results\ycsb_quick_rerun",
  [string]$JavaHome = "",
  [string]$MavenHome = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Resolve-ToolDir {
  param(
    [string]$Name,
    [string]$ExplicitPath,
    [string]$EnvVarName
  )

  $candidates = New-Object System.Collections.Generic.List[string]
  if ($ExplicitPath) {
    $candidates.Add($ExplicitPath)
  }

  $envPath = [Environment]::GetEnvironmentVariable($EnvVarName)
  if ($envPath) {
    $candidates.Add($envPath)
  }

  $candidates.Add((Join-Path (Get-Location) "tools\$Name"))

  $parent = Split-Path -Parent (Get-Location)
  if ($parent -and (Test-Path -LiteralPath $parent)) {
    Get-ChildItem -LiteralPath $parent -Directory -ErrorAction SilentlyContinue |
      ForEach-Object { $candidates.Add((Join-Path $_.FullName "tools\$Name")) }
  }

  foreach ($candidate in $candidates) {
    if ($candidate -and (Test-Path -LiteralPath $candidate)) {
      return (Resolve-Path -LiteralPath $candidate).Path
    }
  }

  throw "Could not find $Name. Pass an explicit path, set $EnvVarName, or place it under tools\$Name."
}

$env:JAVA_HOME = Resolve-ToolDir "jdk-21.0.10+7" $JavaHome "JAVA_HOME"

try {
  $env:MAVEN_HOME = Resolve-ToolDir "apache-maven-3.9.14" $MavenHome "MAVEN_HOME"
  $env:PATH = "$env:JAVA_HOME\bin;$env:MAVEN_HOME\bin;$env:PATH"
} catch {
  $env:PATH = "$env:JAVA_HOME\bin;$env:PATH"
}

New-Item -ItemType Directory -Force $ResultDir | Out-Null

$cases = @(
  @{ Case = "standard_probe_baseline"; Family = "treeagent"; Scenario = "probe"; Mode = "baseline"; Workload = "external\YCSB\workloads\treeagent_probe.properties"; Threads = 4; Ops = 200; TaskMetric = "baseline-probe-TASK"; AttemptMetric = "baseline-probe-ATTEMPT"; ModeProp = "treeagent.mode" },
  @{ Case = "standard_probe_tree"; Family = "treeagent"; Scenario = "probe"; Mode = "tree"; Workload = "external\YCSB\workloads\treeagent_probe.properties"; Threads = 4; Ops = 200; TaskMetric = "tree-probe-TASK"; AttemptMetric = "tree-probe-ATTEMPT"; ModeProp = "treeagent.mode" },
  @{ Case = "standard_spec_baseline"; Family = "treeagent"; Scenario = "spec"; Mode = "baseline"; Workload = "external\YCSB\workloads\treeagent_spec.properties"; Threads = 4; Ops = 200; TaskMetric = "baseline-spec-TASK"; AttemptMetric = "baseline-spec-ATTEMPT"; ModeProp = "treeagent.mode" },
  @{ Case = "standard_spec_shortcert"; Family = "treeagent"; Scenario = "spec"; Mode = "baseline_shortcert"; Workload = "external\YCSB\workloads\treeagent_spec.properties"; Threads = 4; Ops = 200; TaskMetric = "baseline_shortcert-spec-TASK"; AttemptMetric = "baseline_shortcert-spec-ATTEMPT"; ModeProp = "treeagent.mode" },
  @{ Case = "standard_spec_tree"; Family = "treeagent"; Scenario = "spec"; Mode = "tree"; Workload = "external\YCSB\workloads\treeagent_spec.properties"; Threads = 4; Ops = 200; TaskMetric = "tree-spec-TASK"; AttemptMetric = "tree-spec-ATTEMPT"; ModeProp = "treeagent.mode" },
  @{ Case = "strong_probe_scatter_baseline"; Family = "treeagent"; Scenario = "probe_hot_scatter"; Mode = "baseline"; Workload = "external\YCSB\workloads\treeagent_probe_hot_scatter.properties"; Threads = 16; Ops = 1000; TaskMetric = "baseline-probe-TASK"; AttemptMetric = "baseline-probe-ATTEMPT"; ModeProp = "treeagent.mode" },
  @{ Case = "strong_probe_scatter_tree"; Family = "treeagent"; Scenario = "probe_hot_scatter"; Mode = "tree"; Workload = "external\YCSB\workloads\treeagent_probe_hot_scatter.properties"; Threads = 16; Ops = 1000; TaskMetric = "tree-probe-TASK"; AttemptMetric = "tree-probe-ATTEMPT"; ModeProp = "treeagent.mode" },
  @{ Case = "txninc_baseline"; Family = "txninc"; Scenario = "txnincrement"; Mode = "baseline"; Workload = "external\YCSB\workloads\txnincrement.properties"; Threads = 4; Ops = 2000; TaskMetric = "txninc-baseline-TASK"; AttemptMetric = "txninc-baseline-ATTEMPT"; ModeProp = "txnincrement.mode" },
  @{ Case = "txninc_tree"; Family = "txninc"; Scenario = "txnincrement"; Mode = "tree"; Workload = "external\YCSB\workloads\txnincrement.properties"; Threads = 4; Ops = 2000; TaskMetric = "txninc-tree-TASK"; AttemptMetric = "txninc-tree-ATTEMPT"; ModeProp = "txnincrement.mode" },
  @{ Case = "native_workloada"; Family = "native"; Scenario = "workloada"; Mode = "coreworkload"; Workload = "external\YCSB\workloads\workloada"; Threads = 4; Ops = 2000; TaskMetric = ""; AttemptMetric = ""; ModeProp = "" },
  @{ Case = "native_workloadb"; Family = "native"; Scenario = "workloadb"; Mode = "coreworkload"; Workload = "external\YCSB\workloads\workloadb"; Threads = 4; Ops = 2000; TaskMetric = ""; AttemptMetric = ""; ModeProp = "" }
)

$manifest = New-Object System.Collections.Generic.List[object]

foreach ($case in $cases) {
  for ($rep = 1; $rep -le $Reps; $rep++) {
    $stem = "$($case.Case)_rep$rep"
    $loadOut = Join-Path $ResultDir "${stem}_load.txt"
    $runOut = Join-Path $ResultDir "${stem}.txt"

    if ($case.Family -eq "native") {
      $loadCmd = "external\YCSB\bin\ycsb.bat load dataagent -P $($case.Workload) -p fieldcount=1 -p fieldlength=32 -p recordcount=1000 -p operationcount=1000 -p threadcount=1 -p requestdistribution=zipfian > `"$loadOut`" 2>&1"
      $runCmd = "external\YCSB\bin\ycsb.bat run dataagent -P $($case.Workload) -p fieldcount=1 -p fieldlength=32 -p recordcount=1000 -p operationcount=$($case.Ops) -p threadcount=$($case.Threads) -p requestdistribution=zipfian > `"$runOut`" 2>&1"
    } else {
      $loadCmd = "external\YCSB\bin\ycsb.bat load dataagent -P $($case.Workload) -p threadcount=1 > `"$loadOut`" 2>&1"
      $runCmd = "external\YCSB\bin\ycsb.bat run dataagent -P $($case.Workload) -p $($case.ModeProp)=$($case.Mode) -p threadcount=$($case.Threads) -p operationcount=$($case.Ops) > `"$runOut`" 2>&1"
    }

    Write-Host "[load] $($case.Case) rep=$rep"
    cmd /c $loadCmd
    $loadCode = $LASTEXITCODE

    Write-Host "[run]  $($case.Case) rep=$rep"
    cmd /c $runCmd
    $runCode = $LASTEXITCODE

    $manifest.Add([PSCustomObject]@{
      case = $case.Case
      family = $case.Family
      scenario = $case.Scenario
      mode = $case.Mode
      rep = $rep
      workload = $case.Workload
      threadcount = $case.Threads
      operationcount = $case.Ops
      task_metric = $case.TaskMetric
      attempt_metric = $case.AttemptMetric
      load_output = $loadOut
      run_output = $runOut
      load_exit_code = $loadCode
      run_exit_code = $runCode
    })
  }
}

$manifestPath = Join-Path $ResultDir "manifest.csv"
$manifest | Export-Csv -NoTypeInformation -Encoding UTF8 $manifestPath
python scripts\summarize_ycsb_quick_suite.py --result-dir $ResultDir
