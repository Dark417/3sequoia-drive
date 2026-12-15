package com.sequoiadrive.common;

import io.grpc.BindableService;
import io.grpc.Server;
import io.grpc.netty.shaded.io.grpc.netty.NettyServerBuilder;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.util.concurrent.TimeUnit;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.SmartLifecycle;

/**
 * A plain grpc-java server (D0 = B), started and stopped with the Spring context. Listens on 127.0.0.1 and ::1
 * (like 2python: on Windows "localhost" resolves to ::1 first); without an IPv6 loopback on 127.0.0.1 only.
 * Port 0 picks a free one (tests).
 */
public abstract class LoopbackGrpcServer implements SmartLifecycle {
    private static final Logger log = LoggerFactory.getLogger(LoopbackGrpcServer.class);

    private final String name;
    private final BindableService service;
    private final int configuredPort;
    private volatile Server server;

    protected LoopbackGrpcServer(String name, BindableService service, int configuredPort) {
        this.name = name;
        this.service = service;
        this.configuredPort = configuredPort;
    }

    @Override
    public void start() {
        try {
            int port = configuredPort == 0 ? freePort() : configuredPort;
            try {
                server = build(port, true).start();
            } catch (IOException e) {
                log.info("no IPv6 loopback for gRPC ({}); listening on 127.0.0.1 only", e.getMessage());
                server = build(port, false).start();
            }
            log.info("{} gRPC listening on localhost:{}", name, server.getPort());
        } catch (IOException e) {
            throw new UncheckedIOException("cannot start the " + name + " gRPC server", e);
        }
    }

    private Server build(int port, boolean withIpv6) {
        NettyServerBuilder builder = NettyServerBuilder.forAddress(new InetSocketAddress("127.0.0.1", port));
        if (withIpv6) {
            builder.addListenAddress(new InetSocketAddress("::1", port));
        }
        return builder.addService(service).build();
    }

    private static int freePort() throws IOException {
        try (ServerSocket socket = new ServerSocket(0, 0, InetAddress.getByName("127.0.0.1"))) {
            return socket.getLocalPort();
        }
    }

    @Override
    public void stop() {
        Server s = server;
        if (s == null) {
            return;
        }
        s.shutdown();
        try {
            if (!s.awaitTermination(1, TimeUnit.SECONDS)) {
                s.shutdownNow().awaitTermination(5, TimeUnit.SECONDS);
            }
        } catch (InterruptedException e) {
            s.shutdownNow();
            Thread.currentThread().interrupt();
        }
        server = null;
    }

    @Override
    public boolean isRunning() {
        return server != null;
    }

    /** The port in use (after start). */
    public int port() {
        return server.getPort();
    }
}
