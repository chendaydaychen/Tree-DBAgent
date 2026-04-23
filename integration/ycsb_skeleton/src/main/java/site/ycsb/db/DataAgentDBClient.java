package site.ycsb.db;

import java.io.IOException;
import java.util.HashMap;
import java.util.Map;
import java.util.Properties;
import java.util.Set;
import java.util.Vector;
import site.ycsb.ByteIterator;
import site.ycsb.DB;
import site.ycsb.DBException;
import site.ycsb.Status;

/**
 * DataAgentDB 的标准 YCSB binding 骨架。
 *
 * 第一版目标：
 * 1. 支持 read / update / insert。
 * 2. delete / scan 先返回 NOT_IMPLEMENTED。
 * 3. 每个标准 YCSB 操作都映射成一笔短事务。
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

  private DataAgentProtocolClient client;

  @Override
  public void init() throws DBException {
    Properties props = getProperties();
    String host = props.getProperty(HOST_PROPERTY, DEFAULT_HOST);
    int port = Integer.parseInt(props.getProperty(PORT_PROPERTY, DEFAULT_PORT));
    int connectTimeout =
        Integer.parseInt(props.getProperty(CONNECT_TIMEOUT_PROPERTY, DEFAULT_CONNECT_TIMEOUT));
    int socketTimeout =
        Integer.parseInt(props.getProperty(SOCKET_TIMEOUT_PROPERTY, DEFAULT_SOCKET_TIMEOUT));

    client = new DataAgentProtocolClient(host, port, connectTimeout, socketTimeout);
    try {
      client.connect();
    } catch (IOException e) {
      throw new DBException("failed to connect to DataAgentDB", e);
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
      String table,
      String key,
      Set<String> fields,
      Map<String, ByteIterator> result) {
    try {
      String resp = client.start();
      if (!isOk(resp)) {
        return Status.ERROR;
      }

      resp = client.get(key);
      if (!isValue(resp)) {
        safeAbort();
        return Status.NOT_FOUND;
      }

      String value = parseValue(resp);
      resp = client.commit();
      if (!isOk(resp)) {
        return isAbort(resp) ? Status.SERVICE_UNAVAILABLE : Status.ERROR;
      }

      // 第一版先把所有 value 都映射到 field0
      result.clear();
      result.put("field0", new site.ycsb.StringByteIterator(value));
      return Status.OK;
    } catch (Exception e) {
      safeAbort();
      return Status.ERROR;
    }
  }

  @Override
  public Status scan(
      String table,
      String startKey,
      int recordCount,
      Set<String> fields,
      Vector<HashMap<String, ByteIterator>> result) {
    return Status.NOT_IMPLEMENTED;
  }

  @Override
  public Status update(
      String table,
      String key,
      Map<String, ByteIterator> values) {
    return putLike(key, values);
  }

  @Override
  public Status insert(
      String table,
      String key,
      Map<String, ByteIterator> values) {
    return putLike(key, values);
  }

  @Override
  public Status delete(String table, String key) {
    return Status.NOT_IMPLEMENTED;
  }

  private Status putLike(String key, Map<String, ByteIterator> values) {
    try {
      String value = extractPrimaryValue(values);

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

  private String extractPrimaryValue(Map<String, ByteIterator> values) {
    if (values == null || values.isEmpty()) {
      return "";
    }
    ByteIterator field0 = values.get("field0");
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

  private static boolean isOk(String resp) {
    String normalized = normalize(resp);
    return normalized.startsWith("OK") || normalized.startsWith("VALUE");
  }

  private static boolean isValue(String resp) {
    return normalize(resp).startsWith("OK VALUE") || normalize(resp).startsWith("VALUE");
  }

  private static boolean isAbort(String resp) {
    return normalize(resp).contains("ABORT");
  }

  private static String normalize(String resp) {
    return resp == null ? "" : resp.trim().toUpperCase();
  }

  private static String parseValue(String resp) {
    if (resp == null) {
      return "";
    }
    String trimmed = resp.trim();
    int idx = trimmed.indexOf("VALUE");
    if (idx < 0) {
      return "";
    }
    return trimmed.substring(idx + "VALUE".length()).trim();
  }
}
