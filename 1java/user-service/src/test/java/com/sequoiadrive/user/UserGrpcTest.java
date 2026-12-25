package com.sequoiadrive.user;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import com.sequoiadrive.user.v1.Customer;
import com.sequoiadrive.user.v1.FindCustomerByEmailRequest;
import com.sequoiadrive.user.v1.GetCustomerRequest;
import com.sequoiadrive.user.v1.UserServiceGrpc;
import io.grpc.Grpc;
import io.grpc.InsecureChannelCredentials;
import io.grpc.ManagedChannel;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import java.time.Instant;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

/** GetCustomer and FindCustomerByEmail through the real gRPC server of the context (2python: test_user_grpc.py). */
@SpringBootTest(properties = {UserTestProps.DB, UserTestProps.SECRET, UserTestProps.GRPC_PORT})
class UserGrpcTest {
    @Autowired UserGrpcServer server;
    @Autowired Users users;

    @Test
    void customersByIdAndByEmail() {
        UserRow a = users.saveAndFlush(new UserRow("grpc-a@example.com", "x", Instant.now()));
        UserRow b = users.saveAndFlush(new UserRow("grpc-b@example.com", "x", Instant.now()));
        users.saveProfile(a.getId(), "A", "1", null, "2031-02-28");
        ManagedChannel channel = Grpc.newChannelBuilder("localhost:" + server.port(), InsecureChannelCredentials.create()).build();
        try {
            var stub = UserServiceGrpc.newBlockingStub(channel);
            Customer expected = Customer.newBuilder().setId(a.getId().toString()).setEmail("grpc-a@example.com").setLicenseExpiresOn("2031-02-28")
                    .setPhone("1").build(); // P9: the profile's phone

            assertEquals(expected, stub.getCustomer(GetCustomerRequest.newBuilder().setId(a.getId().toString()).build()));
            assertEquals("", stub.getCustomer(GetCustomerRequest.newBuilder().setId(b.getId().toString()).build()).getLicenseExpiresOn());
            assertEquals("", stub.getCustomer(GetCustomerRequest.newBuilder().setId(b.getId().toString()).build()).getPhone(), "P9: no profile, no phone");
            assertEquals(expected, stub.findCustomerByEmail(FindCustomerByEmailRequest.newBuilder().setEmail("  GRPC-A@Example.COM ").build()));
            for (String nobody : new String[] {"999999", "", "01", "abc", "9".repeat(50)}) {
                assertNotFound(() -> stub.getCustomer(GetCustomerRequest.newBuilder().setId(nobody).build()));
                assertNotFound(() -> stub.findCustomerByEmail(FindCustomerByEmailRequest.newBuilder().setEmail(nobody).build()));
            }
        } finally {
            channel.shutdownNow();
        }
    }

    private static void assertNotFound(org.junit.jupiter.api.function.Executable call) {
        assertEquals(Status.Code.NOT_FOUND, assertThrows(StatusRuntimeException.class, call).getStatus().getCode());
    }
}
