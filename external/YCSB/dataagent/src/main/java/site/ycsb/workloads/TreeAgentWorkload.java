package site.ycsb.workloads;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Properties;
import java.util.concurrent.ThreadLocalRandom;
import java.util.concurrent.atomic.AtomicLong;
import site.ycsb.ByteIterator;
import site.ycsb.DB;
import site.ycsb.DBWrapper;
import site.ycsb.Status;
import site.ycsb.StringByteIterator;
import site.ycsb.Workload;
import site.ycsb.WorkloadException;
import site.ycsb.generator.NumberGenerator;
import site.ycsb.generator.ScrambledZipfianGenerator;
import site.ycsb.generator.UniformLongGenerator;
import site.ycsb.measurements.Measurements;
import site.ycsb.db.DataAgentDBClient;

/**
 * Agent-style workload for DataAgentDB tree transactions.
 *
 * <p>This workload models one logical agent task as a multi-step transactional
 * program rather than a single CRUD operation. It supports:
 *
 * <ul>
 *   <li>Tree mode: shared root reads once, branch-private reads/writes, winner selection,
 *       optional refresh, final tree commit.</li>
 *   <li>Baseline mode: each probe branch executes as a real transaction and aborts;
 *       the winner then replays and commits as a normal transaction.</li>
 *   <li>Baseline-short-certify: same loser probes, but the final winner replays only
 *       truly strict dependencies.</li>
 * </ul>
 */
public class TreeAgentWorkload extends Workload {
  public static final String TABLE_PROPERTY = "table";
  public static final String TABLE_PROPERTY_DEFAULT = "usertable";
  public static final String REQUEST_DISTRIBUTION_PROPERTY = "requestdistribution";
  public static final String REQUEST_DISTRIBUTION_PROPERTY_DEFAULT = "uniform";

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
  public static final String LAYOUT_PROPERTY = "treeagent.layout";
  public static final String CANDIDATE_SOURCE_PROPERTY = "treeagent.candidatesource";

  private static final int ROOT_BRANCH_ID = 0;

  private static final Status WORKLOAD_MISMATCH = new Status(
      "WORKLOAD_MISMATCH",
      "The workload requires the DataAgentDB binding or an unwrap-capable DBWrapper.");

  private static final Status LOAD_COMPLETE = new Status(
      "LOAD_COMPLETE",
      "The custom keyspace for TreeAgentWorkload has already been loaded.");

  private final Measurements measurements = Measurements.getMeasurements();
  private final AtomicLong loadSequence = new AtomicLong(0);

  private String table;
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
  private String layout;
  private String candidateSource;
  private long totalLoadRecords;
  private NumberGenerator bucketChooser;

  @Override
  public void init(final Properties properties) throws WorkloadException {
    table = properties.getProperty(TABLE_PROPERTY, TABLE_PROPERTY_DEFAULT);
    mode = normalize(properties.getProperty(MODE_PROPERTY, "tree"));
    scenario = normalize(properties.getProperty(SCENARIO_PROPERTY, "spec"));
    branches = parsePositive(properties, BRANCHES_PROPERTY, "8");
    sharedReads = parseNonNegative(properties, SHARED_READS_PROPERTY, "8");
    auxReads = parseNonNegative(properties, AUX_READS_PROPERTY, "2");
    hotBuckets = parsePositive(properties, HOT_BUCKETS_PROPERTY, "8");
    maxRetries = parseNonNegative(properties, MAX_RETRIES_PROPERTY, "2");
    strictCtx = Boolean.parseBoolean(properties.getProperty(STRICT_CTX_PROPERTY, "false"));
    strictAux = Boolean.parseBoolean(properties.getProperty(STRICT_AUX_PROPERTY, "false"));
    refresh = Boolean.parseBoolean(properties.getProperty(REFRESH_PROPERTY, "true"));
    layout = normalize(properties.getProperty(LAYOUT_PROPERTY, "single"));
    candidateSource = normalize(properties.getProperty(CANDIDATE_SOURCE_PROPERTY, "cand"));

    if (!"tree".equals(mode) && !"baseline".equals(mode) && !"baseline_shortcert".equals(mode)) {
      throw new WorkloadException("Unsupported treeagent.mode: " + mode);
    }
    if (!"probe".equals(scenario) && !"spec".equals(scenario)) {
      throw new WorkloadException("Unsupported treeagent.scenario: " + scenario);
    }
    if (!"single".equals(layout) && !"scatter".equals(layout)) {
      throw new WorkloadException("Unsupported treeagent.layout: " + layout);
    }
    if (!"cand".equals(candidateSource) && !"hint".equals(candidateSource)) {
      throw new WorkloadException("Unsupported treeagent.candidatesource: " + candidateSource);
    }

    final String distribution = normalize(
        properties.getProperty(REQUEST_DISTRIBUTION_PROPERTY, REQUEST_DISTRIBUTION_PROPERTY_DEFAULT));
    if ("uniform".equals(distribution)) {
      bucketChooser = new UniformLongGenerator(0, hotBuckets - 1);
    } else if ("zipfian".equals(distribution)) {
      bucketChooser = new ScrambledZipfianGenerator(0, hotBuckets - 1);
    } else {
      throw new WorkloadException("Unsupported requestdistribution for TreeAgentWorkload: " + distribution);
    }

    totalLoadRecords = (long) hotBuckets * recordsPerBucket();
    final String recordcount = properties.getProperty("recordcount");
    if (recordcount != null) {
      try {
        final long configured = Long.parseLong(recordcount);
        if (configured < totalLoadRecords) {
          System.err.println(
              "TreeAgentWorkload warning: recordcount="
                  + configured
                  + " is smaller than required load size "
                  + totalLoadRecords
                  + ". Increase recordcount or set insertcount accordingly.");
        }
      } catch (NumberFormatException ignored) {
        // leave validation to the main YCSB parser
      }
    }
  }

  @Override
  public boolean doInsert(final DB db, final Object threadstate) {
    final long sequence = loadSequence.getAndIncrement();
    if (sequence >= totalLoadRecords) {
      measurements.reportStatus("TREE-LOAD", LOAD_COMPLETE);
      return false;
    }

    final KeyValue keyValue = keyValueForLoadSequence(sequence);
    final long start = System.nanoTime();
    final Status status = db.insert(table, keyValue.key, singleFieldValue(keyValue.value));
    final long end = System.nanoTime();

    measurements.measure("TREE-LOAD", micros(start, end));
    measurements.reportStatus("TREE-LOAD", status);
    return status.isOk();
  }

  @Override
  public boolean doTransaction(final DB db, final Object threadstate) {
    final DataAgentDBClient client = unwrapClient(db);
    final long taskStart = System.nanoTime();
    Status finalStatus = Status.ERROR;

    if (client == null) {
      measurements.reportStatus(metricName("TASK"), WORKLOAD_MISMATCH);
      return false;
    }

    final TaskLayout taskLayout = chooseTaskLayout();
    for (int attempt = 0; attempt <= maxRetries; attempt++) {
      final long attemptStart = System.nanoTime();
      finalStatus = executeAttempt(client, taskLayout);
      final long attemptEnd = System.nanoTime();

      measurements.measure(metricName("ATTEMPT"), micros(attemptStart, attemptEnd));
      measurements.reportStatus(metricName("ATTEMPT"), finalStatus);

      if (finalStatus.isOk() || !isAbort(finalStatus)) {
        break;
      }
    }

    final long taskEnd = System.nanoTime();
    measurements.measure(metricName("TASK"), micros(taskStart, taskEnd));
    measurements.reportStatus(metricName("TASK"), finalStatus);
    return true;
  }

  private Status executeAttempt(final DataAgentDBClient client, final TaskLayout taskLayout) {
    if ("tree".equals(mode)) {
      return executeTreeAttempt(client, taskLayout);
    }
    if ("baseline_shortcert".equals(mode)) {
      return executeBaselineAttempt(client, taskLayout, true);
    }
    return executeBaselineAttempt(client, taskLayout, false);
  }

  private Status executeTreeAttempt(final DataAgentDBClient client, final TaskLayout taskLayout) {
    final Status startStatus = client.beginTreeTransaction();
    if (!startStatus.isOk()) {
      return startStatus;
    }

    try {
      for (int i = 0; i < sharedReads; i++) {
        final Status status = requireTreeRead(client, ROOT_BRANCH_ID, ctxKey(taskLayout.getCtxBucket(), i), strictCtx);
        if (!status.isOk()) {
          safeTreeAbort(client);
          return status;
        }
      }

      final int[] branchIds = new int[branches];
      final int[] candidateScores = new int[branches];
      for (int branch = 0; branch < branches; branch++) {
        final int branchBucket = taskLayout.getBranchBucket(branch);
        final DataAgentDBClient.BranchResult branchResult = client.createTreeBranch(ROOT_BRANCH_ID);
        if (!branchResult.getStatus().isOk()) {
          safeTreeAbort(client);
          return branchResult.getStatus();
        }
        branchIds[branch] = branchResult.getBranchId();

        final DataAgentDBClient.ValueResult candidate = client.treeRead(
            branchIds[branch],
            candidateKey(branchBucket, branch),
            true);
        if (!candidate.getStatus().isOk()) {
          safeTreeAbort(client);
          return candidate.getStatus();
        }
        candidateScores[branch] = parseCandidateScore(candidate.getValue());

        for (int aux = 0; aux < auxReads; aux++) {
          final Status auxStatus = requireTreeRead(
              client,
              branchIds[branch],
              auxKey(branchBucket, branch, aux),
              strictAux);
          if (!auxStatus.isOk()) {
            safeTreeAbort(client);
            return auxStatus;
          }
        }

        if ("spec".equals(scenario)) {
          final Status writeStatus = client.treeWrite(
              branchIds[branch],
              finalWriteKey(branchBucket),
              speculativeValue(branchBucket, branch, candidateScores[branch]));
          if (!writeStatus.isOk()) {
            safeTreeAbort(client);
            return writeStatus;
          }
        }
      }

      final int winnerIndex = selectWinner(candidateScores);
      final int winnerBranchId = branchIds[winnerIndex];
      final int winnerBucket = taskLayout.getBranchBucket(winnerIndex);

      final Status winnerStatus = client.selectWinner(winnerBranchId);
      if (!winnerStatus.isOk()) {
        safeTreeAbort(client);
        return winnerStatus;
      }

      if (refresh) {
        final Status refreshStatus = requireTreeRead(
            client,
            winnerBranchId,
            refreshKey(winnerBucket),
            true);
        if (!refreshStatus.isOk() && refreshStatus != Status.NOT_FOUND) {
          safeTreeAbort(client);
          return refreshStatus;
        }
      }

      final Status finalWriteStatus = client.treeWrite(
          winnerBranchId,
          finalWriteKey(winnerBucket),
          finalValue(winnerBucket, winnerIndex, candidateScores[winnerIndex]));
      if (!finalWriteStatus.isOk()) {
        safeTreeAbort(client);
        return finalWriteStatus;
      }

      return client.commitTreeTransaction();
    } catch (RuntimeException e) {
      safeTreeAbort(client);
      return Status.ERROR;
    }
  }

  private Status executeBaselineAttempt(
      final DataAgentDBClient client,
      final TaskLayout taskLayout,
      final boolean shortCertify) {
    final int[] candidateScores = new int[branches];

    for (int branch = 0; branch < branches; branch++) {
      final Status branchStatus = executeBaselineProbeBranch(client, taskLayout, branch, candidateScores);
      if (!branchStatus.isOk()) {
        return branchStatus;
      }
    }

    final int winnerIndex = selectWinner(candidateScores);
    final Status finalStatus = client.beginTransaction();
    if (!finalStatus.isOk()) {
      return finalStatus;
    }

    try {
      if (shortCertify) {
        final Status strictReplay = replayStrictDependencies(client, taskLayout, winnerIndex);
        if (!strictReplay.isOk()) {
          safeAbort(client);
          return classifyStatus(strictReplay, "baseline_shortcert_replay");
        }
      } else {
        final Status fullReplay = replayFullDependencies(client, taskLayout, winnerIndex);
        if (!fullReplay.isOk()) {
          safeAbort(client);
          return classifyStatus(fullReplay, "baseline_full_replay");
        }
      }

      final int winnerBucket = taskLayout.getBranchBucket(winnerIndex);
      if (refresh) {
        final Status refreshStatus = requireTxnRead(client, refreshKey(winnerBucket));
        if (!refreshStatus.isOk() && refreshStatus != Status.NOT_FOUND) {
          safeAbort(client);
          return classifyStatus(refreshStatus, "baseline_refresh");
        }
      }

      final Status writeStatus = client.transactionalWrite(
          finalWriteKey(winnerBucket),
          finalValue(winnerBucket, winnerIndex, candidateScores[winnerIndex]));
      if (!writeStatus.isOk()) {
        if (!isAbort(writeStatus)) {
          safeAbort(client);
        }
        return classifyStatus(writeStatus, "baseline_final_write");
      }

      return classifyStatus(client.commitTransaction(), "baseline_commit");
    } catch (RuntimeException e) {
      safeAbort(client);
      return Status.ERROR;
    }
  }

  private Status executeBaselineProbeBranch(
      final DataAgentDBClient client,
      final TaskLayout taskLayout,
      final int branch,
      final int[] candidateScores) {
    final Status beginStatus = client.beginTransaction();
    if (!beginStatus.isOk()) {
      return beginStatus;
    }

    try {
      for (int i = 0; i < sharedReads; i++) {
        final Status status = requireTxnRead(client, ctxKey(taskLayout.getCtxBucket(), i));
        if (!status.isOk()) {
          safeAbort(client);
          return classifyStatus(status, "probe_ctx_read");
        }
      }

      final int branchBucket = taskLayout.getBranchBucket(branch);
      final DataAgentDBClient.ValueResult candidate =
          client.transactionalRead(candidateKey(branchBucket, branch));
      if (!candidate.getStatus().isOk()) {
        safeAbort(client);
        return classifyStatus(candidate.getStatus(), "probe_candidate_read");
      }
      candidateScores[branch] = parseCandidateScore(candidate.getValue());

      for (int aux = 0; aux < auxReads; aux++) {
        final Status status = requireTxnRead(client, auxKey(branchBucket, branch, aux));
        if (!status.isOk()) {
          safeAbort(client);
          return classifyStatus(status, "probe_aux_read");
        }
      }

      if ("spec".equals(scenario)) {
        final Status writeStatus = client.transactionalWrite(
            finalWriteKey(branchBucket),
            speculativeValue(branchBucket, branch, candidateScores[branch]));
        if (!writeStatus.isOk()) {
          if (!isAbort(writeStatus)) {
            safeAbort(client);
          }
          return classifyStatus(writeStatus, "probe_spec_write");
        }
      }

      return classifyStatus(client.abortTransaction(), "probe_abort");
    } catch (RuntimeException e) {
      safeAbort(client);
      return Status.ERROR;
    }
  }

  private Status replayFullDependencies(
      final DataAgentDBClient client,
      final TaskLayout taskLayout,
      final int winnerIndex) {
    for (int i = 0; i < sharedReads; i++) {
      final Status status = requireTxnRead(client, ctxKey(taskLayout.getCtxBucket(), i));
      if (!status.isOk()) {
        return classifyStatus(status, "replay_ctx_read");
      }
    }

    final int winnerBucket = taskLayout.getBranchBucket(winnerIndex);
    final Status candidateStatus = requireTxnRead(client, candidateKey(winnerBucket, winnerIndex));
    if (!candidateStatus.isOk()) {
      return classifyStatus(candidateStatus, "replay_candidate_read");
    }

    for (int aux = 0; aux < auxReads; aux++) {
      final Status status = requireTxnRead(client, auxKey(winnerBucket, winnerIndex, aux));
      if (!status.isOk()) {
        return classifyStatus(status, "replay_aux_read");
      }
    }
    return Status.OK;
  }

  private Status replayStrictDependencies(
      final DataAgentDBClient client,
      final TaskLayout taskLayout,
      final int winnerIndex) {
    if (strictCtx) {
      for (int i = 0; i < sharedReads; i++) {
        final Status status = requireTxnRead(client, ctxKey(taskLayout.getCtxBucket(), i));
        if (!status.isOk()) {
          return classifyStatus(status, "shortcert_ctx_read");
        }
      }
    }

    final int winnerBucket = taskLayout.getBranchBucket(winnerIndex);
    final Status candidateStatus = requireTxnRead(client, candidateKey(winnerBucket, winnerIndex));
    if (!candidateStatus.isOk()) {
      return classifyStatus(candidateStatus, "shortcert_candidate_read");
    }

    if (strictAux) {
      for (int aux = 0; aux < auxReads; aux++) {
        final Status status = requireTxnRead(client, auxKey(winnerBucket, winnerIndex, aux));
        if (!status.isOk()) {
          return classifyStatus(status, "shortcert_aux_read");
        }
      }
    }
    return Status.OK;
  }

  private Status requireTreeRead(
      final DataAgentDBClient client,
      final int branchId,
      final String key,
      final boolean strict) {
    final DataAgentDBClient.ValueResult result = client.treeRead(branchId, key, strict);
    return result.getStatus();
  }

  private Status requireTxnRead(final DataAgentDBClient client, final String key) {
    return client.transactionalRead(key).getStatus();
  }

  private void safeAbort(final DataAgentDBClient client) {
    client.abortTransaction();
  }

  private void safeTreeAbort(final DataAgentDBClient client) {
    client.abortTreeTransaction();
  }

  private TaskLayout chooseTaskLayout() {
    final int ctxBucket = bucketChooser.nextValue().intValue();
    final int[] branchBuckets = new int[branches];

    if ("single".equals(layout)) {
      for (int branch = 0; branch < branches; branch++) {
        branchBuckets[branch] = ctxBucket;
      }
      return new TaskLayout(ctxBucket, branchBuckets);
    }

    if (branches <= hotBuckets) {
      final List<Integer> candidates = new ArrayList<Integer>(hotBuckets);
      for (int bucket = 0; bucket < hotBuckets; bucket++) {
        candidates.add(bucket);
      }
      Collections.shuffle(candidates, ThreadLocalRandom.current());
      for (int branch = 0; branch < branches; branch++) {
        branchBuckets[branch] = candidates.get(branch);
      }
      return new TaskLayout(ctxBucket, branchBuckets);
    }

    for (int branch = 0; branch < branches; branch++) {
      branchBuckets[branch] = ThreadLocalRandom.current().nextInt(hotBuckets);
    }
    return new TaskLayout(ctxBucket, branchBuckets);
  }

  private DataAgentDBClient unwrapClient(final DB db) {
    if (db instanceof DataAgentDBClient) {
      return (DataAgentDBClient) db;
    }
    if (db instanceof DBWrapper) {
      final DB delegate = ((DBWrapper) db).getDelegate();
      if (delegate instanceof DataAgentDBClient) {
        return (DataAgentDBClient) delegate;
      }
    }
    return null;
  }

  private long recordsPerBucket() {
    long total = sharedReads + ((long) branches * auxReads) + 1L;
    if ("cand".equals(candidateSource)) {
      total += branches;
    }
    return total;
  }

  private KeyValue keyValueForLoadSequence(final long sequence) {
    final long perBucket = recordsPerBucket();
    final int bucket = (int) (sequence / perBucket);
    final int local = (int) (sequence % perBucket);

    if (local < sharedReads) {
      return new KeyValue(ctxKey(bucket, local), ctxValue(bucket, local));
    }

    int offset = local - sharedReads;
    if ("cand".equals(candidateSource) && offset < branches) {
      return new KeyValue(candKey(bucket, offset), Integer.toString(candidateScore(bucket, offset)));
    }

    if ("cand".equals(candidateSource)) {
      offset -= branches;
    }
    final int auxSpan = branches * auxReads;
    if (offset < auxSpan) {
      final int branch = offset / auxReads;
      final int aux = offset % auxReads;
      return new KeyValue(auxKey(bucket, branch, aux), auxValue(bucket, branch, aux));
    }

    if ("hint".equals(candidateSource)) {
      return new KeyValue(hintKey(bucket), initialHintValue(bucket));
    }
    return new KeyValue(objKey(bucket), initialObjectValue(bucket));
  }

  private int selectWinner(final int[] candidateScores) {
    int winner = 0;
    for (int i = 1; i < candidateScores.length; i++) {
      if (candidateScores[i] < candidateScores[winner]) {
        winner = i;
      }
    }
    return winner;
  }

  private int candidateScore(final int bucket, final int branch) {
    return Math.floorMod(bucket * 17 + branch * 31 + 7, Math.max(13, branches * 8 + 13));
  }

  private int parseCandidateScore(final String raw) {
    try {
      return Integer.parseInt(raw.trim());
    } catch (NumberFormatException e) {
      return Math.floorMod(raw.hashCode(), Integer.MAX_VALUE);
    }
  }

  private String ctxKey(final int bucket, final int idx) {
    return "ctx:" + bucket + ":" + idx;
  }

  private String candKey(final int bucket, final int branch) {
    return "cand:" + bucket + ":" + branch;
  }

  private String hintKey(final int bucket) {
    return "hint:" + bucket;
  }

  private String auxKey(final int bucket, final int branch, final int idx) {
    return "aux:" + bucket + ":" + branch + ":" + idx;
  }

  private String objKey(final int bucket) {
    return "obj:" + bucket;
  }

  private String candidateKey(final int bucket, final int branch) {
    if ("hint".equals(candidateSource)) {
      return hintKey(bucket);
    }
    return candKey(bucket, branch);
  }

  private String refreshKey(final int bucket) {
    if ("hint".equals(candidateSource)) {
      return hintKey(bucket);
    }
    return objKey(bucket);
  }

  private String finalWriteKey(final int bucket) {
    if ("hint".equals(candidateSource)) {
      return hintKey(bucket);
    }
    return objKey(bucket);
  }

  private String ctxValue(final int bucket, final int idx) {
    return "ctx-b" + bucket + "-r" + idx;
  }

  private String auxValue(final int bucket, final int branch, final int idx) {
    return "aux-b" + bucket + "-br" + branch + "-r" + idx;
  }

  private String initialObjectValue(final int bucket) {
    return "obj-init-b" + bucket;
  }

  private String initialHintValue(final int bucket) {
    return Integer.toString(bucket);
  }

  private String speculativeValue(final int bucket, final int branch, final int score) {
    return "spec-b" + bucket + "-br" + branch + "-score" + score;
  }

  private String finalValue(final int bucket, final int branch, final int score) {
    return "final-b" + bucket + "-winner" + branch + "-score" + score;
  }

  private String metricName(final String suffix) {
    return normalize(mode) + "-" + normalize(scenario) + "-" + suffix;
  }

  private static int micros(final long start, final long end) {
    return (int) ((end - start) / 1000L);
  }

  private static Map<String, ByteIterator> singleFieldValue(final String value) {
    final Map<String, ByteIterator> values = new HashMap<String, ByteIterator>();
    values.put("field0", new StringByteIterator(value));
    return values;
  }

  private static String normalize(final String value) {
    return value == null ? "" : value.trim().toLowerCase(Locale.ROOT);
  }

  private static boolean isAbort(final Status status) {
    return status != null
        && status.getName() != null
        && status.getName().startsWith(DataAgentDBClient.ABORTED.getName());
  }

  private static Status classifyStatus(final Status status, final String stage) {
    if (status == null || status.isOk()) {
      return status;
    }
    return new Status(status.getName() + "_" + stage.toUpperCase(Locale.ROOT),
        "Failure at stage " + stage + ": " + status.getDescription());
  }

  private static int parsePositive(
      final Properties properties,
      final String key,
      final String defaultValue) throws WorkloadException {
    final int value = parseNonNegative(properties, key, defaultValue);
    if (value <= 0) {
      throw new WorkloadException(key + " must be > 0");
    }
    return value;
  }

  private static int parseNonNegative(
      final Properties properties,
      final String key,
      final String defaultValue) throws WorkloadException {
    try {
      final int value = Integer.parseInt(properties.getProperty(key, defaultValue));
      if (value < 0) {
        throw new WorkloadException(key + " must be >= 0");
      }
      return value;
    } catch (NumberFormatException e) {
      throw new WorkloadException("Invalid integer for " + key, e);
    }
  }

  private static final class KeyValue {
    private final String key;
    private final String value;

    private KeyValue(final String key, final String value) {
      this.key = key;
      this.value = value;
    }
  }

  private static final class TaskLayout {
    private final int ctxBucket;
    private final int[] branchBuckets;

    private TaskLayout(final int ctxBucket, final int[] branchBuckets) {
      this.ctxBucket = ctxBucket;
      this.branchBuckets = branchBuckets;
    }

    private int getCtxBucket() {
      return ctxBucket;
    }

    private int getBranchBucket(final int branchIndex) {
      return branchBuckets[branchIndex];
    }
  }
}
