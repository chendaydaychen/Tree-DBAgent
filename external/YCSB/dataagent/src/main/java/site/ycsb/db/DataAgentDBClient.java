package site.ycsb.db;

import java.io.IOException;
import java.util.Map;
import java.util.Properties;
import java.util.Set;
import java.util.Vector;
import site.ycsb.ByteIterator;
import site.ycsb.DB;
import site.ycsb.DBException;
import site.ycsb.Status;
import site.ycsb.StringByteIterator;

/**
 * Minimal YCSB binding for DataAgentDB.
 *
 * The current database protocol exposes a single string value per key, so this
 * binding currently maps all values to field0 and expects fieldcount=1.
 */
public class DataAgentDBClient extends DB {
  public static final String HOST_PROPERTY = "dataagent.host";
  public static final String PORT_PROPERTY = "dataagent.port";
  public static final String CONNECT_TIMEOUT_PROPERTY = "dataagent.connecttimeout";
  public static final String SOCKET_TIMEOUT_PROPERTY = "dataagent.sockettimeout";

  public static final String DEFAULT_HOST = "127.0.0.1";
  public static final String DEFAULT_PORT = "19090";
  public static final String DEFAULT_CONNECT_TIMEOUT = "3000";
  public static final String DEFAULT_SOCKET_TIMEOUT = "5000";
  public static final Status ABORTED = new Status(
      "ABORTED",
      "The transaction aborted due to certification or write-write conflict.");

  private DataAgentProtocolClient client;

  /**
   * Result holder for protocol commands that return a value.
   */
  public static final class ValueResult {
    private final Status status;
    private final String value;

    public ValueResult(final Status status, final String value) {
      this.status = status;
      this.value = value;
    }

    public Status getStatus() {
      return status;
    }

    public String getValue() {
      return value;
    }
  }

  /**
   * Result holder for tree branch creation.
   */
  public static final class BranchResult {
    private final Status status;
    private final int branchId;

    public BranchResult(final Status status, final int branchId) {
      this.status = status;
      this.branchId = branchId;
    }

    public Status getStatus() {
      return status;
    }

    public int getBranchId() {
      return branchId;
    }
  }

  @Override
  public void init() throws DBException {
    final Properties props = getProperties();
    final String host = props.getProperty(HOST_PROPERTY, DEFAULT_HOST);
    final int port = Integer.parseInt(props.getProperty(PORT_PROPERTY, DEFAULT_PORT));
    final int connectTimeout =
        Integer.parseInt(props.getProperty(CONNECT_TIMEOUT_PROPERTY, DEFAULT_CONNECT_TIMEOUT));
    final int socketTimeout =
        Integer.parseInt(props.getProperty(SOCKET_TIMEOUT_PROPERTY, DEFAULT_SOCKET_TIMEOUT));

    client = new DataAgentProtocolClient(host, port, connectTimeout, socketTimeout);
    try {
      client.connect();
    } catch (IOException e) {
      throw new DBException("Failed to connect to DataAgentDB", e);
    }
  }

  @Override
  public void cleanup() throws DBException {
    if (client != null) {
      client.close();
    }
  }

  @Override
  public Status read(
      final String table,
      final String key,
      final Set<String> fields,
      final Map<String, ByteIterator> result) {
    try {
      String resp = client.start();
      if (!isOk(resp)) {
        return Status.ERROR;
      }

      resp = client.get(key);
      if (!isValue(resp)) {
        safeAbort();
        return isNotFound(resp) ? Status.NOT_FOUND : Status.ERROR;
      }

      final String value = parseValue(resp);
      resp = client.commit();
      if (!isOk(resp)) {
        return isAbort(resp) ? Status.SERVICE_UNAVAILABLE : Status.ERROR;
      }

      result.clear();
      result.put("field0", new StringByteIterator(value));
      return Status.OK;
    } catch (Exception e) {
      safeAbort();
      return Status.ERROR;
    }
  }

  @Override
  public Status scan(
      final String table,
      final String startkey,
      final int recordcount,
      final Set<String> fields,
      final Vector<java.util.HashMap<String, ByteIterator>> result) {
    return Status.NOT_IMPLEMENTED;
  }

  @Override
  public Status update(
      final String table,
      final String key,
      final Map<String, ByteIterator> values) {
    return writeOneValue(key, values);
  }

  @Override
  public Status insert(
      final String table,
      final String key,
      final Map<String, ByteIterator> values) {
    return writeOneValue(key, values);
  }

  @Override
  public Status delete(final String table, final String key) {
    return Status.NOT_IMPLEMENTED;
  }

  public Status beginTransaction() {
    try {
      return mapStatus(client.start());
    } catch (IOException e) {
      return Status.ERROR;
    }
  }

  public ValueResult transactionalRead(final String key) {
    try {
      return mapValue(client.get(key));
    } catch (IOException e) {
      return new ValueResult(Status.ERROR, "");
    }
  }

  public Status transactionalWrite(final String key, final String value) {
    try {
      return mapStatus(client.put(key, value));
    } catch (IOException e) {
      return Status.ERROR;
    }
  }

  public Status commitTransaction() {
    try {
      return mapStatus(client.commit());
    } catch (IOException e) {
      return Status.ERROR;
    }
  }

  public Status abortTransaction() {
    try {
      return mapStatus(client.abort());
    } catch (IOException e) {
      return Status.ERROR;
    }
  }

  public Status beginTreeTransaction() {
    try {
      return mapStatus(client.tstart());
    } catch (IOException e) {
      return Status.ERROR;
    }
  }

  public BranchResult createTreeBranch(final int parentBranchId) {
    try {
      final String response = client.tbranch(parentBranchId);
      if (!isOk(response)) {
        return new BranchResult(mapStatus(response), -1);
      }
      return new BranchResult(Status.OK, parseBranchId(response));
    } catch (IOException e) {
      return new BranchResult(Status.ERROR, -1);
    }
  }

  public ValueResult treeRead(final int branchId, final String key, final boolean strict) {
    try {
      return mapValue(strict ? client.tgets(branchId, key) : client.tget(branchId, key));
    } catch (IOException e) {
      return new ValueResult(Status.ERROR, "");
    }
  }

  public Status treeWrite(final int branchId, final String key, final String value) {
    try {
      return mapStatus(client.tput(branchId, key, value));
    } catch (IOException e) {
      return Status.ERROR;
    }
  }

  public Status selectWinner(final int branchId) {
    try {
      return mapStatus(client.twinner(branchId));
    } catch (IOException e) {
      return Status.ERROR;
    }
  }

  public Status commitTreeTransaction() {
    try {
      return mapStatus(client.tcommit());
    } catch (IOException e) {
      return Status.ERROR;
    }
  }

  public Status abortTreeTransaction() {
    return abortTransaction();
  }

  private Status writeOneValue(
      final String key,
      final Map<String, ByteIterator> values) {
    try {
      final String value = extractPrimaryValue(values);

      String resp = client.start();
      if (!isOk(resp)) {
        return Status.ERROR;
      }

      resp = client.put(key, value);
      if (!isOk(resp)) {
        if (!isAbort(resp)) {
          safeAbort();
        }
        return isAbort(resp) ? Status.SERVICE_UNAVAILABLE : Status.ERROR;
      }

      resp = client.commit();
      if (!isOk(resp)) {
        return isAbort(resp) ? Status.SERVICE_UNAVAILABLE : Status.ERROR;
      }
      return Status.OK;
    } catch (Exception e) {
      safeAbort();
      return Status.ERROR;
    }
  }

  private String extractPrimaryValue(final Map<String, ByteIterator> values) {
    if (values == null || values.isEmpty()) {
      return "";
    }
    final ByteIterator field0 = values.get("field0");
    if (field0 != null) {
      return field0.toString();
    }
    return values.values().iterator().next().toString();
  }

  private void safeAbort() {
    if (client == null) {
      return;
    }
    try {
      client.abort();
    } catch (IOException ignored) {
      // ignore abort failures
    }
  }

  private static boolean isOk(final String resp) {
    final String normalized = normalize(resp);
    return normalized.startsWith("OK") || normalized.startsWith("VALUE");
  }

  private static boolean isValue(final String resp) {
    final String normalized = normalize(resp);
    return normalized.startsWith("OK VALUE") || normalized.startsWith("VALUE");
  }

  private static boolean isNotFound(final String resp) {
    return normalize(resp).contains("NOT_FOUND");
  }

  private static boolean isAbort(final String resp) {
    return normalize(resp).contains("ABORT");
  }

  private static Status mapStatus(final String resp) {
    if (isOk(resp)) {
      return Status.OK;
    }
    if (isNotFound(resp)) {
      return Status.NOT_FOUND;
    }
    if (isAbort(resp)) {
      return ABORTED;
    }
    return Status.ERROR;
  }

  private static ValueResult mapValue(final String resp) {
    if (isValue(resp)) {
      return new ValueResult(Status.OK, parseValue(resp));
    }
    if (isNotFound(resp)) {
      return new ValueResult(Status.NOT_FOUND, "");
    }
    if (isAbort(resp)) {
      return new ValueResult(ABORTED, "");
    }
    return new ValueResult(Status.ERROR, "");
  }

  private static String normalize(final String resp) {
    return resp == null ? "" : resp.trim().toUpperCase();
  }

  private static String parseValue(final String resp) {
    if (resp == null) {
      return "";
    }
    final String trimmed = resp.trim();
    final String prefix = "OK VALUE ";
    if (trimmed.startsWith(prefix)) {
      return trimmed.substring(prefix.length());
    }
    if (trimmed.startsWith("VALUE ")) {
      return trimmed.substring("VALUE ".length());
    }
    return "";
  }

  private static int parseBranchId(final String resp) {
    if (resp == null) {
      return -1;
    }
    final String[] parts = resp.trim().split("\\s+");
    for (int i = 0; i + 1 < parts.length; i++) {
      if ("BRANCH".equalsIgnoreCase(parts[i])) {
        try {
          return Integer.parseInt(parts[i + 1]);
        } catch (NumberFormatException ignored) {
          return -1;
        }
      }
    }
    return -1;
  }
}
