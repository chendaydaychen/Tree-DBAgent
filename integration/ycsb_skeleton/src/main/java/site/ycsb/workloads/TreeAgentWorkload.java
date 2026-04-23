package site.ycsb.workloads;

import java.util.Properties;
import java.util.concurrent.ThreadLocalRandom;
import site.ycsb.DB;
import site.ycsb.Workload;

/**
 * TreeAgentWorkload 第一版骨架。
 *
 * 说明：
 * 1. 本类用于提前锁定 TreeAgent workload 的分层和参数命名。
 * 2. 迁入官方 YCSB 仓库后，需要根据官方 Workload API 补全真正的 load / transaction 逻辑。
 * 3. 第一版只需要支持 probe/spec/ablation 三类场景，以及 baseline/tree 三类模式。
 */
public class TreeAgentWorkload extends Workload {
  public static final String MODE_PROPERTY = "treeagent.mode";
  public static final String SCENARIO_PROPERTY = "treeagent.scenario";
  public static final String BRANCHES_PROPERTY = "treeagent.branches";
  public static final String SHARED_READS_PROPERTY = "treeagent.sharedreads";
  public static final String AUX_READS_PROPERTY = "treeagent.auxreads";
  public static final String HOT_BUCKETS_PROPERTY = "treeagent.hotbuckets";
  public static final String MAX_RETRIES_PROPERTY = "treeagent.maxretries";
  public static final String STRICT_CTX_PROPERTY = "treeagent.strictctx";
  public static final String STRICT_AUX_PROPERTY = "treeagent.strictaux";
  public static final String REFRESH_PROPERTY = "treeagent.refresh";

  private String mode;
  private String scenario;
  private int branches;
  private int sharedReads;
  private int auxReads;
  private int hotBuckets;
  private int maxRetries;
  private boolean strictCtx;
  private boolean strictAux;
  private boolean refresh;

  @Override
  public void init(Properties properties) {
    mode = properties.getProperty(MODE_PROPERTY, "tree");
    scenario = properties.getProperty(SCENARIO_PROPERTY, "spec");
    branches = Integer.parseInt(properties.getProperty(BRANCHES_PROPERTY, "8"));
    sharedReads = Integer.parseInt(properties.getProperty(SHARED_READS_PROPERTY, "8"));
    auxReads = Integer.parseInt(properties.getProperty(AUX_READS_PROPERTY, "2"));
    hotBuckets = Integer.parseInt(properties.getProperty(HOT_BUCKETS_PROPERTY, "8"));
    maxRetries = Integer.parseInt(properties.getProperty(MAX_RETRIES_PROPERTY, "2"));
    strictCtx = Boolean.parseBoolean(properties.getProperty(STRICT_CTX_PROPERTY, "false"));
    strictAux = Boolean.parseBoolean(properties.getProperty(STRICT_AUX_PROPERTY, "false"));
    refresh = Boolean.parseBoolean(properties.getProperty(REFRESH_PROPERTY, "true"));
  }

  /**
   * 迁入官方 YCSB 后，这里应改为真正的 transaction entrypoint。
   *
   * 当前骨架只保留执行流说明：
   * 1. 为一个逻辑 task 选择 hot bucket。
   * 2. 根据 scenario/mode 走 baseline 或 tree 路径。
   * 3. 内部自行统计 task 成功率、retries、attempt_tps 等附加指标。
   */
  public boolean doTreeAgentTask(DB db) {
    int bucket = ThreadLocalRandom.current().nextInt(hotBuckets);
    if ("baseline".equals(mode)) {
      return doBaselineTask(bucket);
    }
    if ("baseline_shortcert".equals(mode)) {
      return doBaselineShortCertTask(bucket);
    }
    return doTreeTask(bucket);
  }

  private boolean doBaselineTask(int bucket) {
    // TODO:
    // 1. root/shared reads
    // 2. each branch executes real speculative txn and aborts
    // 3. winner final txn full replay then commit
    return false;
  }

  private boolean doBaselineShortCertTask(int bucket) {
    // TODO:
    // 1. loser branches same as baseline
    // 2. winner final txn only re-reads truly strict deps
    // 3. final commit
    return false;
  }

  private boolean doTreeTask(int bucket) {
    // TODO:
    // 1. TSTART
    // 2. root reads ctx:<bucket>:*
    // 3. create branches
    // 4. each branch reads cand/aux
    // 5. if scenario=spec, each branch TPUT obj:<bucket>
    // 6. choose winner by smallest candidate value
    // 7. TWINNER
    // 8. optional refresh
    // 9. TCOMMIT
    return false;
  }

  private String ctxKey(int bucket, int idx) {
    return "ctx:" + bucket + ":" + idx;
  }

  private String candKey(int bucket, int branch) {
    return "cand:" + bucket + ":" + branch;
  }

  private String auxKey(int bucket, int branch, int idx) {
    return "aux:" + bucket + ":" + branch + ":" + idx;
  }

  private String objKey(int bucket) {
    return "obj:" + bucket;
  }
}
