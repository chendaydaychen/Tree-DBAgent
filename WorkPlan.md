# WorkPlan

## 1. 已实现

- 实现了 TREE 事务协议接口：支持 `TSTART`、`TBRANCH`、`TGET`、`TGETS`、`TPUT`、`TWINNER`、`TCOMMIT` 等命令，使客户端可以显式创建分支、读取分支私有状态、选择 winner 并提交 TREE 事务。
- 在服务端维护 TREE 事务状态：每个事务包含 root branch、多个 child branch、branch-local staged writes、普通读依赖和边界读依赖。
- 实现了分支可见性规则：分支读取时可以看到本分支及父分支上的 staged writes，避免每个候选分支都必须真正写入主表。
- 实现了 winner-only commit：提交时只合并 root 到 winner branch 路径上的读写依赖和最终写入，loser branch 的 staged writes 不进入主表。
- 保留高隔离提交验证：TREE commit 仍会基于 winner path 的读依赖做 OCC 验证。
- 构造 Agent 风格 YCSB 负载，编写 quick suite 脚本和汇总脚本：可自动执行多组 workload、重复实验并输出 `manifest.csv`、`runs.csv`、`summary.csv`。

## 2. 实验结果

实验配置为每组重复 3 次，所有 load/run 均成功完成。主要对比结果如下：


| 实验场景                 | baseline 成功 TPS | TREE 成功 TPS | TREE / baseline | 说明                                     |
| -------------------- | --------------- | ----------- | --------------- | -------------------------------------- |
| standard probe       | 186.42          | 447.70      | 2.40x           | 标准多分支探测负载，8 个分支，只读探测后提交 winner         |
| standard spec        | 145.29          | 325.76      | 2.24x           | 标准多分支 speculative write 负载，每个分支会产生候选写入 |
| strong probe scatter | 105.07          | 571.90      | 5.44x           | 高并发热点冲突负载，16 线程、2 个 hot buckets、分支分散访问 |
| txninc               | 4312.50         | 3597.50     | 0.83x           | 单路径读改写事务，用于测量 TREE 事务框架自身开销            |


实验参数：


| 场景                   | 分支数 | 线程数 | 每轮操作数 | 热点规模          | 关键特征                                                      |
| -------------------- | --- | --- | ----- | ------------- | --------------------------------------------------------- |
| standard probe       | 8   | 4   | 200   | 8 hot buckets | 每个任务读 8 个共享上下文 key，每个分支读候选和辅助 key，最后只提交 winner            |
| standard spec        | 8   | 4   | 200   | 8 hot buckets | 在 probe 基础上，每个候选分支还会产生 speculative write                  |
| strong probe scatter | 8   | 16  | 1000  | 2 hot buckets | 更强热点冲突，分支访问分散到不同 bucket，用于放大 baseline 的 abort 和 replay 成本 |
| txninc               | 单路径 | 4   | 2000  | 8 hot keys    | 普通 `GET -> PUT -> COMMIT` 与 TREE root-only 流程对比           |


- 在多分支 Agent 探测类负载中，TREE 明显优于 baseline。
- 在 speculative write 场景中，TREE 仍然有明显收益。loser branch 的 speculative writes 不进入最终提交路径，因此减少了无效写入和冲突放大。
- 在强热点 scatter 场景中，TREE 提升最大。baseline 在热点冲突下出现大量 abort，而 TREE 能把 loser branch 的影响限制在事务内部，成功 TPS 提升到约 5.44 倍。
- 在单路径 txninc 场景中，TREE 不占优势。因为没有多分支 loser 可以消除，TREE 反而多了 `TSTART/TWINNER/TCOMMIT` 等控制流程，因此表现为约 0.83 倍 baseline。

## 3. 下一步工作

在保持最终结果高可串行隔离的前提下，让其他事务可以受控地读取 Agent 分支探索过程中产生的中间状态。Agent 任务往往不是一次性生成一个确定结果，而是会同时探索多个候选分支。如果系统只能等最终 winner 提交后才能被其他任务读取，那么很多可以并行推进的工作都会被阻塞；但如果简单采用传统“读未提交”，又会带来级联回滚问题，也就是一个事务读到了后来失败分支的数据，随后它自己的结果也必须撤销。

因此，下一步要在 TREE 事务和主表之间增加一层“试探状态层”。这层状态允许被读取，但它不会直接污染主表；它表示的是“候选结果”或“可补偿的中间结果”，而不是已经确定的最终事实。等 winner 分支选出后，只有 winner 的结果会被提升为正式提交结果，loser 分支的结果会被标记为丢弃。

### 一：引入试探状态层

当前系统中的 staged writes 只存在于单个 TREE 事务内部，外部事务看不到这些中间结果。这可以保证隔离性，但也限制了 Agent 之间的协作：一个 Agent 已经探索出的候选信息，其他 Agent 不能提前利用。

计划新增一个独立的试探状态层，用于保存每个分支产生的候选结果。

主表仍然只保存已经提交的正式数据，试探状态单独存放。其他事务如果读取试探状态，读到的是“这个分支提出了一个候选结果”，而不是“主表已经被这个分支修改”。因此，即使某个 loser 分支最后被丢弃，也只需要把试探状态标记为无效，不需要回滚主表，也不会迫使已经提交的事务连锁回滚。

### 二：补偿事务和 CRDT 冲突合并

SAGA 和 CRDT 主要发生在多个 TREE 根事务之间。单个 TREE 根事务内部解决的是“多个分支谁是 winner”的问题；多个根事务之间解决的是“一个根事务发布的候选状态，其他根事务能否提前读取，以及原事务失败或选出 winner 后如何确认或补偿”的问题。

*当前 TREE 已经实现单根事务内部 loser 分支不写主表。下一步是：在不破坏这一点的基础上，把分支候选状态以受控方式暴露给其他根事务，并通过 SAGA 补偿和 CRDT 合并避免跨根事务级联回滚。*

这里的补偿事务不是把主表改回去。我们的设计要求 loser 分支的中间结果一开始就不进入主表，而是进入试探状态层。因此，补偿事务补偿的是试探状态和依赖试探状态产生的派生结果：

- 如果某个分支失败或没有成为 winner，补偿事务向试探状态层追加一条 `drop` 记录，表示该分支候选项失效。
- 如果其他根事务基于这个候选项生成了派生候选，补偿事务继续追加 `invalidate` 或 `recompute` 记录，表示派生结果失效或需要基于 winner 重新计算。
- 如果某个下游事务想把派生结果提升为主表正式值，提交前必须检查它依赖的候选项是否已经变成 `WINNER`；如果依赖项是 `DROPPED`，它不能提交正式值，只能走补偿或重算。

CRDT 体现在试探状态层的合并方式上。我们不让多个分支覆盖同一个正式 key，例如都写 `task42.result = value`；而是把每个分支的输出表示成带唯一标识的候选项，并把状态变化表示成只追加的操作日志。这样不同副本、不同线程或不同根事务产生的操作可以按任意顺序合并，合并结果都一致。

可以把 `candidate_set(task42)` 设计成一个操作型 CRDT：

```text
add(dot, payload)        // 增加一个候选项
decide(root_txn, winner) // 记录某个根事务最终选择的 winner
drop(dot, reason)        // 标记某个候选项失效
invalidate(dot, reason)  // 标记某个派生候选失效
```

其中 `dot = <root_txn_id, branch_id, seq>` 是候选项的唯一标识。CRDT 合并时对这些操作取并集：

```text
merge(state_a, state_b) = union(ops_a, ops_b)
```

因为操作都有唯一标识，所以同一条操作重复到达不会重复生效；不同顺序到达也不会改变最终物化结果。读取时再根据确定性规则物化当前候选集合：有 `drop` 或被 loser 决策排除的候选项不再作为有效候选；被 `decide(root_txn, winner)` 选中的候选项可以显示为 `WINNER`；还没有决策的候选项显示为 `ACTIVE`。

例子如下。根事务 `T1` 是 Agent A 对 `task42` 的一次多分支探索：

```text
T1.branch1 -> candidate A, score = 30
T1.branch2 -> candidate B, score = 12
T1.branch3 -> candidate C, score = 20
```

`T1` 内部仍然由 TREE 机制选择 winner。与此同时，`T1` 的三个分支先把候选项发布到试探状态层：

```text
add(<T1, branch1, 1>, {value = A, score = 30})
add(<T1, branch2, 1>, {value = B, score = 12})
add(<T1, branch3, 1>, {value = C, score = 20})
```

CRDT 合并后，读取到的候选集合是：

```text
candidate_set(task42) = {
  <T1, branch1, 1> -> {value = A, score = 30, status = ACTIVE},
  <T1, branch2, 1> -> {value = B, score = 12, status = ACTIVE},
  <T1, branch3, 1> -> {value = C, score = 20, status = ACTIVE}
}
```

此时另一个根事务 `T2` 可以提前读取这个候选集合，并基于当前分数最低的 candidate B 生成派生候选：

```text
T2 reads <T1, branch2, 1>
add(<T2, branch1, 1>, {
  value = plan_based_on_B,
  depends_on = <T1, branch2, 1>
})
```

如果 `T1` 最终选择 `branch2` 为 winner，`T1` 追加决策操作：

```text
decide(T1, branch2)
```

规则会把 `<T1, branch2, 1>` 标记为 `WINNER`，把 `<T1, branch1, 1>` 和 `<T1, branch3, 1>` 视为 loser。因为 `T2` 依赖的是 winner candidate B，所以 `T2` 的派生结果可以继续确认，后续才允许提升为主表正式结果。

如果 `T1` 最终选择的不是 `branch2`，例如 winner 是 `branch3`，那么 `T2` 依赖的 `<T1, branch2, 1>` 会变成 loser。此时补偿事务不回滚主表，而是追加补偿操作：

```text
decide(T1, branch3)
invalidate(<T2, branch1, 1>, reason = "dependency <T1, branch2, 1> dropped")
```

`T2` 的派生候选 `plan_based_on_B` 因为依赖 loser 分支而失效。之后 `T2` 可以选择基于 winner candidate C 重新计算：

```text
add(<T2, branch2, 1>, {
  value = plan_based_on_C,
  depends_on = <T1, branch3, 1>
})
```

如果同时还有另一个根事务 `T4` 也为 `task42` 发布候选项，例如 `T4.branch1 -> candidate D`，它只是追加另一条 `add` 操作：

```text
add(<T4, branch1, 1>, {value = D, score = 18})
```

CRDT 合并会把 `T1` 和 `T4` 的候选项合并到同一个 `candidate_set(task42)` 中，冲突不再表现为多个事务争抢同一个主表写入，而是表现为多个候选操作的可交换、幂等合并；最终主表只接受已经通过 winner 决策和依赖检查的正式结果。