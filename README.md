# DB-Agent TREE Transaction Demo

This repository contains a small database demo for evaluating a TREE-style multi-branch transaction model for agent workloads. The experiments target a new class of agent transactions where one logical task probes many candidate branches before choosing a winner. Under a high serializable isolation target, the goal is to let branch-local intermediate results be observed in a Saga-like way without turning every loser branch into a cascading rollback risk.

The design explores CRDT-inspired semantics for speculative branch state: tentative branch effects can be represented, compared, and discarded or merged deterministically, while the final commit exposes only the selected winner path. This lets the benchmark study whether multi-branch agent exploration can keep serializable final outcomes while reducing aborts and replay work compared with ordinary single-path OCC transactions.

## What Is Included

- `Server/`, `Storage/`, `main.cpp`, `CMakeLists.txt`: C++ `rundb` server and TREE transaction implementation.
- `external/YCSB/dataagent/`: YCSB DataAgent binding and custom workloads.
- `external/YCSB/workloads/treeagent*.properties`: YCSB workload configs for standard, scatter, and strong-hot experiments.
- `scripts/`: experiment scan, aggregation, and paper-figure scripts.
- `results/all_ycsb_experiments_detailed.csv`: compact aggregated experiment data.
- `results/paper_figures/*.svg`: vector figures generated from the aggregated data.

Large local dependencies such as JDK, Maven, CMake build output, raw YCSB logs, and temporary experiment files are intentionally not tracked.

## Requirements

- Windows with WSL2 Ubuntu.
- In WSL: `cmake`, `g++`, `make`, `python3`.
- On Windows: JDK 21 and Maven 3.9+ available in `PATH`.
- Python 3.10+ for result aggregation/plot scripts.

Example WSL dependency install:

```bash
sudo apt update
sudo apt install -y build-essential cmake python3
```

## Build `rundb` In WSL

From a WSL shell:

```bash
cd /mnt/c/path/to/DB-Agent
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
```

Or from Windows PowerShell, replace the path with your local repository path:

```powershell
wsl bash -lc "cd /mnt/c/path/to/DB-Agent && cmake -S . -B build -DCMAKE_BUILD_TYPE=Release"
wsl bash -lc "cd /mnt/c/path/to/DB-Agent && cmake --build build -j"
```

Start the database server in WSL:

```bash
cd /mnt/c/path/to/DB-Agent
./build/rundb
```

Or from Windows PowerShell:

```powershell
wsl bash -lc "cd /mnt/c/path/to/DB-Agent && ./build/rundb"
```

The server listens on `127.0.0.1:19090` by default.

## Build YCSB DataAgent Binding

In a second Windows PowerShell terminal:

```powershell
cd external\YCSB
mvn -pl dataagent -am -DskipTests package
mvn -Psource-run -pl site.ycsb:dataagent-binding -am -DskipTests package
cd ..\..
```

## Quick Test

```powershell
cmd /c "external\YCSB\bin\ycsb.bat load dataagent -P external\YCSB\workloads\treeagent_probe.properties -p threadcount=1 -p operationcount=20"
cmd /c "external\YCSB\bin\ycsb.bat run dataagent -P external\YCSB\workloads\treeagent_probe.properties -p treeagent.mode=tree -p threadcount=4 -p operationcount=200"
```

## Reproduce Main Experiments

Run a compact three-curve scan:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_ycsb_param_scan.ps1 `
  -Profile curves `
  -Scenario probe `
  -Layout scatter `
  -CandidateSource hint `
  -Reps 3 `
  -OperationCount 1000 `
  -ResultDir results\ycsb_param_curves
```

Run a six-dimensional one-factor scan:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_ycsb_param_scan.ps1 `
  -Profile onefactor `
  -Scenario probe `
  -Layout scatter `
  -CandidateSource hint `
  -Reps 1 `
  -OperationCount 1000 `
  -ResultDir results\ycsb_param_scan
```

Aggregate result CSV:

```powershell
python scripts\build_all_ycsb_experiments_csv.py
```

Generate paper-ready SVG figures:

```powershell
python scripts\plot_paper_ycsb_results.py
```

Outputs:

- `results/all_ycsb_experiments_detailed.csv`
- `results/paper_figures/*.svg`

## Main Parameters

- `treeagent.branches`: number of candidate branches.
- `treeagent.sharedreads`: root/shared context reads.
- `treeagent.auxreads`: branch-private auxiliary reads.
- `treeagent.hotbuckets`: number of hot objects; smaller means stronger conflict.
- `treeagent.maxretries`: retry budget after abort.
- `treeagent.candidatesource=hint`: strong-hot mutable candidate source.
- `treeagent.layout=scatter`: branches are distributed across hot buckets.

## GitHub Packaging Note

If this repository history already contains large dependency bundles, deleting them in a later commit may not be enough for GitHub. The easiest clean upload path is:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\create_github_export.ps1
cd ..\DB-Agent-github-export
git add .
git commit -m "Initial clean TREE transaction demo"
```

Alternatively, rewrite history with `git filter-repo` before pushing.
