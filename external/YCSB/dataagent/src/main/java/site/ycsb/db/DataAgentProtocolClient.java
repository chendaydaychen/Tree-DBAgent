package site.ycsb.db;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/**
 * Small text protocol client for DataAgentDB.
 */
public class DataAgentProtocolClient {
  private final String host;
  private final int port;
  private final int connectTimeoutMs;
  private final int socketTimeoutMs;

  private Socket socket;
  private BufferedInputStream input;
  private BufferedOutputStream output;

  public DataAgentProtocolClient(
      final String host,
      final int port,
      final int connectTimeoutMs,
      final int socketTimeoutMs) {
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
    }
  }

  public String start() throws IOException {
    return request("START\n");
  }

  public String get(final String key) throws IOException {
    return request("GET " + key + "\n");
  }

  public String put(final String key, final String value) throws IOException {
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

  public String tbranch(final int parentBranchId) throws IOException {
    return request("TBRANCH " + parentBranchId + "\n");
  }

  public String tget(final int branchId, final String key) throws IOException {
    return request("TGET " + branchId + " " + key + "\n");
  }

  public String tgets(final int branchId, final String key) throws IOException {
    return request("TGETS " + branchId + " " + key + "\n");
  }

  public String tput(final int branchId, final String key, final String value) throws IOException {
    return request("TPUT " + branchId + " " + key + " " + value + "\n");
  }

  public String twinner(final int branchId) throws IOException {
    return request("TWINNER " + branchId + "\n");
  }

  public String tcommit() throws IOException {
    return request("TCOMMIT\n");
  }

  public String request(final String command) throws IOException {
    if (socket == null || input == null || output == null) {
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
    final StringBuilder builder = new StringBuilder();
    while (true) {
      final int value = input.read();
      if (value < 0) {
        throw new IOException("server closed connection");
      }
      if (value == '\n') {
        break;
      }
      builder.append((char) value);
    }
    return builder.toString();
  }
}
