package com.sequoiadrive.booking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sequoiadrive.user.v1.Customer;
import com.sequoiadrive.user.v1.FindCustomerByEmailRequest;
import com.sequoiadrive.user.v1.GetCustomerRequest;
import com.sequoiadrive.user.v1.UserServiceGrpc;
import io.grpc.Deadline;
import io.grpc.Server;
import io.grpc.Status;
import io.grpc.netty.shaded.io.grpc.netty.NettyServerBuilder;
import io.grpc.stub.StreamObserver;
import java.net.InetSocketAddress;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;

/** The status table of UserClient: the request's id is the status the fake answers with, "OK" a customer. */
class UserClientTest {
    private static final Deadline SOON = Deadline.after(60, TimeUnit.SECONDS);

    @Test
    void statusTable() throws Exception {
        Server server = NettyServerBuilder.forAddress(new InetSocketAddress("127.0.0.1", 0))
                .addService(new UserServiceGrpc.UserServiceImplBase() {
                    @Override
                    public void getCustomer(GetCustomerRequest request, StreamObserver<Customer> response) {
                        if (!request.getId().equals("OK")) {
                            response.onError(Status.fromCode(Status.Code.valueOf(request.getId())).asRuntimeException());
                            return;
                        }
                        response.onNext(Customer.newBuilder().setId("7").setLicenseExpiresOn("2031-01-01").build());
                        response.onCompleted();
                    }

                    @Override
                    public void findCustomerByEmail(FindCustomerByEmailRequest request, StreamObserver<Customer> response) {
                        boolean known = request.getEmail().equals("ann@example.com");
                        response.onError((known ? Status.NOT_FOUND : Status.UNAVAILABLE).asRuntimeException());
                    }
                }).build().start();
        UserClient client = new UserClient("127.0.0.1:" + server.getPort());
        try {
            assertEquals("2031-01-01", client.getCustomer("OK", SOON).orElseThrow().getLicenseExpiresOn());
            assertTrue(client.getCustomer("NOT_FOUND", SOON).isEmpty());
            assertTrue(client.findByEmail("a\uD800@example.com").isEmpty(), "a lone surrogate is nobody, as in 2python");
            assertTrue(client.findByEmail(" Ann@Example.com ").isEmpty(), "asked with the stored form");
            for (String invalid : new String[] {"", "ann", "ann@example", "\u212Aate@example.com"}) { // review round 4, finding 4
                assertTrue(client.findByEmail(invalid).isEmpty(), "user-service is not even asked: " + invalid);
            }
            for (String unreachable : new String[] {"UNAVAILABLE", "DEADLINE_EXCEEDED"}) {
                assertTrue(assertThrows(UserClient.UserServiceException.class, () -> client.getCustomer(unreachable, SOON)).isUnreachable());
            }
            UserClient.UserServiceException e = assertThrows(UserClient.UserServiceException.class, () -> client.getCustomer("INTERNAL", SOON));
            assertEquals("GetCustomer failed: INTERNAL", e.getMessage());
            assertTrue(!e.isUnreachable());
        } finally {
            client.destroy();
            server.shutdownNow();
        }
    }
}
