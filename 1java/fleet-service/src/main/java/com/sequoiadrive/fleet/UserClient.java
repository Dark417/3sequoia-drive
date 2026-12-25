package com.sequoiadrive.fleet;

import com.sequoiadrive.user.v1.GetCustomerRequest;
import com.sequoiadrive.user.v1.UserServiceGrpc;
import io.grpc.Grpc;
import io.grpc.InsecureChannelCredentials;
import io.grpc.ManagedChannel;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import java.util.concurrent.TimeUnit;
import org.springframework.beans.factory.DisposableBean;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** fleet's view of user-service's gRPC API (P9): whether a host has a profile yet; the same as 2python's fleet_service/user_client.py. */
@Component
class UserClient implements DisposableBean {
    private static final long TIMEOUT_SECONDS = 10;

    private final ManagedChannel channel;
    private final UserServiceGrpc.UserServiceBlockingStub stub;

    UserClient(@Value("${user.grpc.target}") String target) {
        this.channel = Grpc.newChannelBuilder(target, InsecureChannelCredentials.create()).build();
        this.stub = UserServiceGrpc.newBlockingStub(channel);
    }

    /** The profile's phone number; "" without a profile, null when there is no such account. Other failures throw. */
    String phone(String userId) {
        try {
            return stub.withDeadlineAfter(TIMEOUT_SECONDS, TimeUnit.SECONDS).getCustomer(GetCustomerRequest.newBuilder().setId(userId).build()).getPhone();
        } catch (StatusRuntimeException e) {
            if (e.getStatus().getCode() == Status.Code.NOT_FOUND) {
                return null;
            }
            throw e;
        }
    }

    @Override
    public void destroy() throws InterruptedException {
        channel.shutdown();
        if (!channel.awaitTermination(1, TimeUnit.SECONDS)) {
            channel.shutdownNow().awaitTermination(5, TimeUnit.SECONDS);
        }
    }
}
