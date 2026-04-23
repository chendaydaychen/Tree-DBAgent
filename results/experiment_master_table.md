# 实验总表

更新时间：2026-04-22

说明：

- `原生 YCSB` 是官方 `CoreWorkload`
- `普通事务` 是单事务读改写
- `TREE Agent` 是多分支任务级 benchmark。
- `single_bucket` 表示一个任务内所有 branch 围绕同一个 bucket。
- `scatter` 表示共享上下文集中、branch 探测分散、winner 再落到 winner bucket。

| 层次 | workload / 场景 | 布局 | 模式 | 平均吞吐 (ops/s) | 成功率 | 成功吞吐 (ops/s) | P95 (ms) | 补充指标 | 备注 |
|---|---|---|---|---:|---:|---:|---:|---|---|
| 原生 YCSB | `workloada` | 官方原生 | `CoreWorkload` | 4416.5 | - | - | READ 1.165 / UPDATE 1.205 | READ 100% / UPDATE 100% | 50% read / 50% update |
| 原生 YCSB | `workloadb` | 官方原生 | `CoreWorkload` | 4929.3 | - | - | READ 0.995 / UPDATE 1.107 | READ 100% / UPDATE 100% | 95% read / 5% update |
| 普通事务 | `TxnIncrementWorkload` | 单路径 | baseline | 2937.4 | 98.6% | 2895.5 | 2.560 | 尝试/任务 1.254 | `START -> GET -> PUT -> COMMIT` |
| 普通事务 | `TxnIncrementWorkload` | 单路径 | tree | 2889.2 | 98.6% | 2848.2 | 2.648 | 尝试/任务 1.225 | `TSTART -> TGET -> TPUT -> TWINNER -> TCOMMIT` |
| TREE Agent | probe | `single_bucket` | baseline | 181.4 | 99.5% | 180.4 | 33.498 | 尝试/任务 1.062 | 高冲突上界版本 |
| TREE Agent | probe | `single_bucket` | tree | 430.5 | 100.0% | 430.5 | 12.559 | 尝试/任务 1.028 | 高冲突上界版本 |
| TREE Agent | speculative | `single_bucket` | baseline | 140.7 | 98.0% | 137.9 | 50.911 | 尝试/任务 1.310 | loser 真写后 abort |
| TREE Agent | speculative | `single_bucket` | baseline_shortcert | 152.5 | 98.7% | 150.5 | 43.146 | 尝试/任务 1.283 | winner 只重放 truly strict 依赖 |
| TREE Agent | speculative | `single_bucket` | tree | 304.4 | 99.3% | 302.3 | 25.764 | 尝试/任务 1.208 | loser 写留在私有写集 |
| TREE Agent | probe-scatter | scatter | baseline | 142.7 | 99.5% | 141.9 | 46.954 | 尝试/任务 1.068 | 更接近原始 `tree_db_test.py` 任务形状 |
| TREE Agent | probe-scatter | scatter | tree | 361.7 | 100.0% | 361.7 | 17.524 | 尝试/任务 1.045 | 更接近真实 agent probing |
| TREE Agent | spec-scatter | scatter | baseline | 146.1 | 97.7% | 142.9 | 46.100 | 尝试/任务 1.325 | branch 在真实业务 key 上 speculative write |
| TREE Agent | spec-scatter | scatter | baseline_shortcert | 159.0 | 99.2% | 157.7 | 40.682 | 尝试/任务 1.283 | 短认证基线 |
| TREE Agent | spec-scatter | scatter | tree | 316.4 | 97.5% | 308.4 | 27.535 | 尝试/任务 1.180 | winner-path merge + private writes |

## 对比

| 对比项 | 结果 |
|---|---|
| 原生 `workloada` -> 普通事务 baseline | 吞吐保留约 `66.5%` |
| 普通事务 baseline -> 普通事务 tree | 成功吞吐保留约 `98.4%` |
| `single_bucket probe` 中 tree / baseline 成功吞吐 | `2.385x` |
| `single_bucket speculative` 中 tree / baseline 成功吞吐 | `2.193x` |
| `single_bucket speculative` 中 tree / `baseline_shortcert` 成功吞吐 | `2.009x` |
| `scatter probe` 中 tree / baseline 成功吞吐 | `2.548x` |
| `scatter speculative` 中 tree / baseline 成功吞吐 | `2.158x` |
| `scatter speculative` 中 tree / `baseline_shortcert` 成功吞吐 | `1.956x` |
