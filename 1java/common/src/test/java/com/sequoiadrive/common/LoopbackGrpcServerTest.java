package com.sequoiadrive.common;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.InetSocketAddress;
import org.junit.jupiter.api.Test;

/** Where the gRPC servers listen: both loopback addresses, or GRPC_HOST in a container (P8-F2-T2); as 2python's test_grpc_bind.py. */
class LoopbackGrpcServerTest {
    @Test
    void withoutAHostItListensOnBothLoopbackAddressesOnly() {
        assertThat(LoopbackGrpcServer.listenAddresses(null, 50053, true))
                .containsExactly(new InetSocketAddress("127.0.0.1", 50053), new InetSocketAddress("::1", 50053));
        assertThat(LoopbackGrpcServer.listenAddresses(null, 50053, false))
                .containsExactly(new InetSocketAddress("127.0.0.1", 50053));
    }

    @Test
    void withAHostItListensOnThatAddressOnly() {
        assertThat(LoopbackGrpcServer.listenAddresses("0.0.0.0", 50053, true))
                .containsExactly(new InetSocketAddress("0.0.0.0", 50053));
    }

    @Test
    void anEmptyHostIsNoHost() {
        assertThat(LoopbackGrpcServer.listenAddresses(" ", 50053, false))
                .containsExactly(new InetSocketAddress("127.0.0.1", 50053));
    }
}
