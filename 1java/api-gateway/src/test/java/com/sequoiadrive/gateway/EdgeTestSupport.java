package com.sequoiadrive.gateway;

import static java.nio.charset.StandardCharsets.ISO_8859_1;
import static java.nio.charset.StandardCharsets.UTF_8;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.time.Duration;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import org.springframework.boot.web.embedded.tomcat.TomcatServletWebServerFactory;
import org.springframework.boot.web.server.WebServer;

/** Real sockets on port 0: the edge on Tomcat, a raw HTTP/1.1 client, and a fake graphql-gateway replica. */
final class EdgeTestSupport {
    static final String SECRET = "edge-test-secret-" + "x".repeat(32);

    private EdgeTestSupport() {
    }

    /** The edge servlet on its own Tomcat, configured as in production (GatewayConfig.customize). */
    static WebServer startGateway(Edge edge) {
        TomcatServletWebServerFactory factory = new TomcatServletWebServerFactory(0);
        factory.setAddress(InetAddress.getLoopbackAddress());
        GatewayConfig.customize(factory);
        WebServer server = factory.getWebServer(ctx -> ctx.addServlet("edge", new EdgeServlet(edge)).addMapping("/*"));
        server.start();
        return server;
    }

    static Edge edge(String upstream, Duration timeout) {
        UpstreamBalancer balancer = upstream == null ? new UpstreamBalancer() {
            @Override
            public String pick(String exclude) {
                return null;
            }

            @Override
            public void markDown(String u) {
            }
        } : new AwsAlbPassthroughBalancer(upstream);
        return edge(new NaivePrefixRouter(), balancer, timeout);
    }

    static Edge edge(RouteMatcher router, UpstreamBalancer balancer, Duration timeout) {
        PolicyProvider.InMemory policies = new PolicyProvider.InMemory();
        policies.replace(java.util.Map.of("anonymous", new Policy("anonymous", 6000, 60, 600), "user", new Policy("user", 600, 60, 100)));
        return edge(router, balancer, timeout, new RateLimitCounterStore.InProcess(() -> System.nanoTime() / 1_000_000), policies);
    }

    static Edge edge(RouteMatcher router, UpstreamBalancer balancer, Duration timeout, RateLimitCounterStore counters, PolicyProvider policies) {
        return new Edge(router, balancer, Edge.forwardClient(), GatewayConfig.tokenVerifier(SECRET, java.time.Clock.systemUTC()), timeout,
                counters, policies);
    }

    /** A port nothing listens on. */
    static int closedPort() throws IOException {
        try (ServerSocket s = new ServerSocket(0, 1, InetAddress.getLoopbackAddress())) {
            return s.getLocalPort();
        }
    }

    record Response(int status, Map<String, String> headers, byte[] body) {
        String text() {
            return new String(body, UTF_8);
        }
    }

    /** One request on its own connection (Connection: close); header values are Latin-1 bytes, as on the wire. */
    static Response send(int port, String method, String target, List<String[]> headers, byte[] body) throws IOException {
        try (Socket socket = new Socket(InetAddress.getLoopbackAddress(), port)) {
            socket.setSoTimeout(20_000);
            StringBuilder head = new StringBuilder(method + " " + target + " HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n");
            for (String[] h : headers) {
                head.append(h[0]).append(": ").append(h[1]).append("\r\n");
            }
            if (body != null) {
                head.append("Content-Length: ").append(body.length).append("\r\n");
            }
            OutputStream out = socket.getOutputStream();
            out.write(head.append("\r\n").toString().getBytes(ISO_8859_1));
            try {
                if (body != null) {
                    out.write(body);
                }
                out.flush();
            } catch (IOException e) {
                // the edge may answer and close before an oversized body is all sent; its answer is still read below
            }
            return read(socket.getInputStream());
        }
    }

    /** Reads a whole response up to the end of the stream; decodes a chunked body. */
    static Response read(InputStream raw) throws IOException {
        BufferedInputStream in = new BufferedInputStream(raw);
        String statusLine = line(in);
        int status = Integer.parseInt(statusLine.split(" ")[1]);
        Map<String, String> headers = new LinkedHashMap<>();
        for (String h = line(in); !h.isEmpty(); h = line(in)) {
            int colon = h.indexOf(':');
            headers.putIfAbsent(h.substring(0, colon).toLowerCase(Locale.ROOT), h.substring(colon + 1).strip());
        }
        byte[] rest = in.readAllBytes();
        if ("chunked".equalsIgnoreCase(headers.get("transfer-encoding"))) {
            rest = dechunk(rest);
        }
        return new Response(status, headers, rest);
    }

    static String line(InputStream in) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        for (int c = in.read(); c != '\n'; c = in.read()) {
            if (c < 0) {
                throw new IOException("connection closed inside a line: " + b.toString(ISO_8859_1));
            }
            if (c != '\r') {
                b.write(c);
            }
        }
        return b.toString(ISO_8859_1);
    }

    private static byte[] dechunk(byte[] chunked) throws IOException {
        InputStream in = new java.io.ByteArrayInputStream(chunked);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        for (int size = Integer.parseInt(line(in).strip(), 16); size > 0; size = Integer.parseInt(line(in).strip(), 16)) {
            out.write(in.readNBytes(size));
            line(in);
        }
        return out.toByteArray();
    }

    /** What the fake replica saw: method, target, headers (lower-case names, first value) and body. */
    record Seen(String method, String target, Map<String, String> headers, byte[] body) {
    }

    /**
     * A fake graphql-gateway replica on raw sockets. OK answers {@link #status}, {@link #contentType}, {@link #body} (plus a
     * header the edge must not pass on); DROP closes the connection after reading the request; SLOW reads it and never answers.
     */
    static final class Stub implements AutoCloseable {
        enum Mode { OK, DROP, SLOW }

        final ServerSocket server;
        final List<Seen> seen = new CopyOnWriteArrayList<>();
        private final List<Socket> open = new CopyOnWriteArrayList<>();
        volatile Mode mode = Mode.OK;
        volatile int status = 207;
        volatile String contentType = "application/graphql-response+json";
        volatile byte[] body = "{\"data\":{\"from\":\"replica\"}}".getBytes(UTF_8);

        Stub() throws IOException {
            this(0);
        }

        Stub(int port) throws IOException {
            server = new ServerSocket();
            server.setReuseAddress(true);
            server.bind(new java.net.InetSocketAddress(InetAddress.getLoopbackAddress(), port));
            Thread.ofVirtual().start(this::accept);
        }

        String url() {
            return "http://localhost:" + server.getLocalPort();
        }

        private void accept() {
            while (!server.isClosed()) {
                try {
                    Socket s = server.accept();
                    open.add(s);
                    Thread.ofVirtual().start(() -> serve(s));
                } catch (IOException e) {
                    return;
                }
            }
        }

        private void serve(Socket s) {
            try (s) {
                BufferedInputStream in = new BufferedInputStream(s.getInputStream());
                String[] request = line(in).split(" ");
                Map<String, String> headers = new LinkedHashMap<>();
                for (String h = line(in); !h.isEmpty(); h = line(in)) {
                    int colon = h.indexOf(':');
                    headers.putIfAbsent(h.substring(0, colon).toLowerCase(Locale.ROOT), h.substring(colon + 1).strip());
                }
                byte[] requestBody = in.readNBytes(Integer.parseInt(headers.getOrDefault("content-length", "0")));
                seen.add(new Seen(request[0], request[1], headers, requestBody));
                switch (mode) {
                    case DROP -> {
                        return;
                    }
                    case SLOW -> {
                        Thread.sleep(5_000);
                        return;
                    }
                    case OK -> {
                        byte[] b = body;
                        String head = "HTTP/1.1 " + status + " X\r\n"
                                + (contentType == null ? "" : "Content-Type: " + contentType + "\r\n")
                                + "X-Secret: no\r\nContent-Length: " + b.length + "\r\nConnection: close\r\n\r\n";
                        s.getOutputStream().write(head.getBytes(ISO_8859_1));
                        s.getOutputStream().write(b);
                        s.getOutputStream().flush();
                    }
                }
            } catch (IOException | InterruptedException e) {
                // the edge gave up on us; nothing to do
            }
        }

        @Override
        public void close() throws IOException {
            server.close();
            for (Socket s : open) {
                s.close();
            }
        }
    }

    static List<String[]> headers(String... nameValue) {
        List<String[]> out = new ArrayList<>();
        for (int i = 0; i < nameValue.length; i += 2) {
            out.add(new String[] {nameValue[i], nameValue[i + 1]});
        }
        return out;
    }
}
