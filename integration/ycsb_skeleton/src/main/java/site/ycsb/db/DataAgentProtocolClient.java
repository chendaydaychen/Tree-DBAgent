package site.ycsb.db;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/**
 * 文本协议客户端骨架。
 *
 * 说明：
 * 1. 该类是迁入官方 YCSB 仓库后的实现模板。
 * 2. 当前仓库不参与 Java 构建，此文件用于先锁定接口和分层。
 * 3. 第一版只需要支持标准 CRUD 和 TREE 所需命令，不需要额外抽象。
 */
public class DataAgentProtocolClient {
  private final String host;
  private final int port;
  private final int connectTimeoutMs;
  private final int socketTimeoutMs;

  private Socket socket;
  private BufferedInputStream input;
  private BufferedOutputStream output;
  private byte[] readBuffer = new byte[0];

  public DataAgentProtocolClient(
      String host,
      int port,
      int connectTimeoutMs,
      int socketTimeoutMs) {
    this.host = host;
    this.port = port;
    this.connectTimeoutMs = connectTimeoutMs;
    this.socketTimeoutMs = socketTimeoutMs;
  }

  public void connect() throws IOException {
    socket = new Socket();
    socket.connect(new InetSocketAddress(host, port), connectTimeoutMs);
    socket.setSoTimeout(socketTimeoutMs);
    input = new BufferedInputStream(socket.getInputStream());
    output = new BufferedOutputStream(socket.getOutputStream());
    readLine();
  }

  public void close() {
    try {
      if (socket != null) {
        socket.close();
      }
    } catch (IOException ignored) {
      // ignore close failures
    } finally {
      socket = null;
      input = null;
      output = null;
      readBuffer = new byte[0];
    }
  }

  public String start() throws IOException {
    return request("START\n");
  }

  public String get(String key) throws IOException {
    return request("GET " + key + "\n");
  }

  public String put(String key, String value) throws IOException {
    return request("PUT " + key + " " + value + "\n");
  }

  public String commit() throws IOException {
    return request("COMMIT\n");
  }

  public String abort() throws IOException {
    return request("ABORT\n");
  }

  public String tstart() throws IOException {
    return request("TSTART\n");
  }

  public String tbranch(int parentBranchId) throws IOException {
    return request("TBRANCH " + parentBranchId + "\n");
  }

  public String tget(int branchId, String key) throws IOException {
    return request("TGET " + branchId + " " + key + "\n");
  }

  public String tgets(int branchId, String key) throws IOException {
    return request("TGETS " + branchId + " " + key + "\n");
  }

  public String tput(int branchId, String key, String value) throws IOException {
    return request("TPUT " + branchId + " " + key + " " + value + "\n");
  }

  public String twinner(int branchId) throws IOException {
    return request("TWINNER " + branchId + "\n");
  }

  public String tcommit() throws IOException {
    return request("TCOMMIT\n");
  }

  public String request(String command) throws IOException {
    if (socket == null || output == null || input == null) {
      throw new IOException("DataAgentProtocolClient is not connected");
    }
    output.write(command.getBytes(StandardCharsets.UTF_8));
    output.flush();
    return readLine();
  }

  private String readLine() throws IOException {
    if (input == null) {
      throw new IOException("input stream is not initialized");
    }
    StringBuilder sb = new StringBuilder();
    while (true) {
      int b = input.read();
      if (b < 0) {
        throw new IOException("server closed connection");
      }
      if (b == '\n') {
        break;
      }
      sb.append((char) b);
    }
    return sb.toString();
  }
}
