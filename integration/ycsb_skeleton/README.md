# YCSB 接入骨架

这个目录不是当前 C++ 工程的一部分，也不会参与 `CMakeLists.txt` 构建。

它的用途是：

1. 提前固化接入官方 YCSB 时要新增的核心类。
2. 让后续把代码迁入官方 YCSB 仓库时，有一套现成骨架可以直接补全。
3. 避免在还没准备好 Java/Maven/YCSB 仓库之前，接口命名和执行流反复变化。

当前目录中的文件定位是“实现模板”而不是“已编译通过的正式代码”。

## 建议迁入位置

拉取官方 YCSB 仓库后，建议按以下方式迁移：

```text
YCSB/
  dataagent-binding/
    src/main/java/site/ycsb/db/DataAgentProtocolClient.java
    src/main/java/site/ycsb/db/DataAgentDBClient.java
  core/
    src/main/java/site/ycsb/workloads/TreeAgentWorkload.java
  workloads/
    treeagent_spec.properties
```

## 当前包含内容

- `DataAgentProtocolClient.java`
  文本协议客户端骨架，封装 `START/GET/PUT/COMMIT` 与 TREE 命令。
- `DataAgentDBClient.java`
  标准 YCSB CRUD binding 骨架。
- `TreeAgentWorkload.java`
  TreeAgent workload 的第一版执行流模板。
- `treeagent_spec.properties`
  speculative TREE 场景的参数模板。

## 当前硬阻塞

要把这些模板变成可运行实现，还需要：

1. 官方 YCSB 源码
2. Java 运行时
3. Maven 构建环境

在这些条件满足前，本目录中的代码用于提前锁定接口与分层结构。
