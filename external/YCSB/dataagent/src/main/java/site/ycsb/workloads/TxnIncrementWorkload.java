package site.ycsb.workloads;

import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.Properties;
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
 * Official YCSB-based single-path transaction workload for DataAgentDB.
 *
 * <p>Each logical task executes one ordinary OCC transaction:
 *
 * <ul>
 *   <li>Baseline mode: START -> GET -> PUT -> COMMIT</li>
 *   <li>Tree mode: TSTART -> TGET(root) -> TPUT(root) -> TWINNER(root) -> TCOMMIT</li>
 * </ul>
 *
 * <p>This workload is used to estimate the control overhead of the TREE skeleton
 * relative to a normal single-path transaction, using the official YCSB runner.
 */
public class TxnIncrementWorkload extends Workload {
  public static final String TABLE_PROPERTY = "table";
  public static final String TABLE_PROPERTY_DEFAULT = "usertable";
  public static final String REQUEST_DISTRIBUTION_PROPERTY = "requestdistribution";
  public static final String REQUEST_DISTRIBUTION_PROPERTY_DEFAULT = "uniform";
  public static final String MODE_PROPERTY = "txnincrement.mode";
  public static final String HOT_KEYS_PROPERTY = "txnincrement.hotkeys";
  public static final String MAX_RETRIES_PROPERTY = "txnincrement.maxretries";

  private static final int ROOT_BRANCH_ID = 0;

  private static final Status WORKLOAD_MISMATCH = new Status(
      "WORKLOAD_MISMATCH",
      "The workload requires the DataAgentDB binding or an unwrap-capable DBWrapper.");

  private static final Status LOAD_COMPLETE = new Status(
      "LOAD_COMPLETE",
      "The custom keyspace for TxnIncrementWorkload has already been loaded.");

  private final Measurements measurements = Measurements.getMeasurements();
  private final AtomicLong loadSequence = new AtomicLong(0);

  private String table;
  private String mode;
  private int hotKeys;
  private int maxRetries;
  private NumberGenerator keyChooser;

  @Override
  public void init(final Properties properties) throws WorkloadException {
    table = properties.getProperty(TABLE_PROPERTY, TABLE_PROPERTY_DEFAULT);
    mode = normalize(properties.getProperty(MODE_PROPERTY, "baseline"));
    hotKeys = parsePositive(properties, HOT_KEYS_PROPERTY, "8");
    maxRetries = parseNonNegative(properties, MAX_RETRIES_PROPERTY, "2");

    if (!"baseline".equals(mode) && !"tree".equals(mode)) {
      throw new WorkloadException("Unsupported txnincrement.mode: " + mode);
    }

    final String distribution = normalize(
        properties.getProperty(REQUEST_DISTRIBUTION_PROPERTY, REQUEST_DISTRIBUTION_PROPERTY_DEFAULT));
    if ("uniform".equals(distribution)) {
      keyChooser = new UniformLongGenerator(0, hotKeys - 1);
    } else if ("zipfian".equals(distribution)) {
      keyChooser = new ScrambledZipfianGenerator(0, hotKeys - 1);
    } else {
      throw new WorkloadException(
          "Unsupported requestdistribution for TxnIncrementWorkload: " + distribution);
    }
  }

  @Override
  public boolean doInsert(final DB db, final Object threadstate) {
    final long sequence = loadSequence.getAndIncrement();
    if (sequence >= hotKeys) {
      measurements.reportStatus("TXNINC-LOAD", LOAD_COMPLETE);
      return false;
    }

    final long start = System.nanoTime();
    final Status status = db.insert(table, keyForIndex((int) sequence), singleFieldValue("0"));
    final long end = System.nanoTime();

    measurements.measure("TXNINC-LOAD", micros(start, end));
    measurements.reportStatus("TXNINC-LOAD", status);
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

    final String key = keyForIndex(keyChooser.nextValue().intValue());
    for (int attempt = 0; attempt <= maxRetries; attempt++) {
      final long attemptStart = System.nanoTime();
      finalStatus = executeAttempt(client, key);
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

  private Status executeAttempt(final DataAgentDBClient client, final String key) {
    return "tree".equals(mode) ? executeTreeAttempt(client, key) : executeBaselineAttempt(client, key);
  }

  private Status executeBaselineAttempt(final DataAgentDBClient client, final String key) {
    final Status beginStatus = client.beginTransaction();
    if (!beginStatus.isOk()) {
      return beginStatus;
    }

    try {
      final DataAgentDBClient.ValueResult currentValue = client.transactionalRead(key);
      if (!currentValue.getStatus().isOk()) {
        safeAbort(client);
        return classifyStatus(currentValue.getStatus(), "baseline_read");
      }

      final Status writeStatus = client.transactionalWrite(key, incrementValue(currentValue.getValue()));
      if (!writeStatus.isOk()) {
        if (!isAbort(writeStatus)) {
          safeAbort(client);
        }
        return classifyStatus(writeStatus, "baseline_write");
      }

      return classifyStatus(client.commitTransaction(), "baseline_commit");
    } catch (RuntimeException e) {
      safeAbort(client);
      return Status.ERROR;
    }
  }

  private Status executeTreeAttempt(final DataAgentDBClient client, final String key) {
    final Status beginStatus = client.beginTreeTransaction();
    if (!beginStatus.isOk()) {
      return beginStatus;
    }

    try {
      final DataAgentDBClient.ValueResult currentValue = client.treeRead(ROOT_BRANCH_ID, key, false);
      if (!currentValue.getStatus().isOk()) {
        safeTreeAbort(client);
        return classifyStatus(currentValue.getStatus(), "tree_read");
      }

      final Status writeStatus = client.treeWrite(ROOT_BRANCH_ID, key, incrementValue(currentValue.getValue()));
      if (!writeStatus.isOk()) {
        safeTreeAbort(client);
        return classifyStatus(writeStatus, "tree_write");
      }

      final Status winnerStatus = client.selectWinner(ROOT_BRANCH_ID);
      if (!winnerStatus.isOk()) {
        safeTreeAbort(client);
        return classifyStatus(winnerStatus, "tree_winner");
      }

      return classifyStatus(client.commitTreeTransaction(), "tree_commit");
    } catch (RuntimeException e) {
      safeTreeAbort(client);
      return Status.ERROR;
    }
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

  private void safeAbort(final DataAgentDBClient client) {
    client.abortTransaction();
  }

  private void safeTreeAbort(final DataAgentDBClient client) {
    client.abortTreeTransaction();
  }

  private String keyForIndex(final int index) {
    return "txninc:" + index;
  }

  private String incrementValue(final String raw) {
    try {
      return Integer.toString(Integer.parseInt(raw.trim()) + 1);
    } catch (RuntimeException e) {
      return "1";
    }
  }

  private String metricName(final String suffix) {
    return "txninc-" + normalize(mode) + "-" + suffix;
  }

  private static int micros(final long start, final long end) {
    return (int) ((end - start) / 1000L);
  }

  private static Map<String, ByteIterator> singleFieldValue(final String value) {
    final Map<String, ByteIterator> values = new HashMap<String, ByteIterator>();
    values.put("field0", new StringByteIterator(value));
    return values;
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
    return new Status(
        status.getName() + "_" + stage.toUpperCase(Locale.ROOT),
        "Failure at stage " + stage + ": " + status.getDescription());
  }

  private static String normalize(final String value) {
    return value == null ? "" : value.trim().toLowerCase(Locale.ROOT);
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
}
