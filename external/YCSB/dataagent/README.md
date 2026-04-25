# DataAgent Binding

This binding connects the official YCSB framework to DataAgentDB over the
existing text protocol.

## Current scope

The first version intentionally keeps the mapping minimal:

- `read` -> `START -> GET -> COMMIT`
- `update` -> `START -> PUT -> COMMIT`
- `insert` -> `START -> PUT -> COMMIT`
- `scan` -> not implemented
- `delete` -> not implemented

It also now includes a custom agent workload class:

- `site.ycsb.workloads.TreeAgentWorkload`
- `site.ycsb.workloads.TxnIncrementWorkload`

The custom workloads model agent-style multi-probe transactions: one logical
task explores several speculative branches, may expose branch-local tentative
state in a Saga-like way, and then commits only the selected winner path. The
experiment is meant to evaluate whether CRDT-inspired speculative state handling
can preserve high serializable final outcomes while avoiding cascading rollbacks
from loser branches.

This workload can drive:

- `treeagent.mode=tree`
- `treeagent.mode=baseline`
- `treeagent.mode=baseline_shortcert`

and the first supported scenarios are:

- `treeagent.scenario=probe`
- `treeagent.scenario=spec`

`TxnIncrementWorkload` is a small official-YCSB-based single-path transaction
workload for measuring normal OCC and TREE skeleton overhead:

- `txnincrement.mode=baseline`
  - `START -> GET -> PUT -> COMMIT`
- `txnincrement.mode=tree`
  - `TSTART -> TGET(root) -> TPUT(root) -> TWINNER(root) -> TCOMMIT`

It now supports two task layouts:

- `treeagent.layout=single`
  - one logical task picks one bucket
  - shared reads, branch reads, and the final object all stay on that bucket
- `treeagent.layout=scatter`
  - one logical task still reads shared context from one bucket
  - each branch probes its own bucket and the winner writes the winner bucket's real object key

## Current limitation

DataAgentDB currently exposes a single string value per key through the text
protocol. Therefore, this binding currently expects:

- `fieldcount=1`

and maps the only stored value to:

- `field0`

## Recommended quick start

Use a property file containing at least:

```properties
db=site.ycsb.db.DataAgentDBClient
dataagent.host=127.0.0.1
dataagent.port=19090
fieldcount=1
recordcount=1000
operationcount=1000
```

Then run:

```bat
bin\ycsb.bat load dataagent -P workloads\workloada -p fieldcount=1
bin\ycsb.bat run dataagent -P workloads\workloada -p fieldcount=1
```

## TreeAgent quick start

Use the included templates:

```bat
bin\ycsb.bat load dataagent -P workloads\treeagent_spec.properties
bin\ycsb.bat run dataagent -P workloads\treeagent_spec.properties
```

or:

```bat
bin\ycsb.bat load dataagent -P workloads\treeagent_probe.properties
bin\ycsb.bat run dataagent -P workloads\treeagent_probe.properties
```

For the scatter variant, use:

```bat
bin\ycsb.bat load dataagent -P workloads\treeagent_spec_scatter.properties
bin\ycsb.bat run dataagent -P workloads\treeagent_spec_scatter.properties
```

or:

```bat
bin\ycsb.bat load dataagent -P workloads\treeagent_probe_scatter.properties
bin\ycsb.bat run dataagent -P workloads\treeagent_probe_scatter.properties
```

For the single-path transaction workload, use:

```bat
bin\ycsb.bat load dataagent -P workloads\txnincrement.properties
bin\ycsb.bat run dataagent -P workloads\txnincrement.properties -p txnincrement.mode=baseline
bin\ycsb.bat run dataagent -P workloads\txnincrement.properties -p txnincrement.mode=tree
```

`TreeAgentWorkload` uses a custom keyspace:

- `ctx:<bucket>:<i>` for shared context
- `cand:<bucket>:<branch>` for winner-scoring reads
- `aux:<bucket>:<branch>:<i>` for retouch/auxiliary reads
- `obj:<bucket>` for the final business object key
