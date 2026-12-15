package com.sequoiadrive.booking;

import com.sequoiadrive.common.Emails;
import com.sequoiadrive.user.v1.Customer;
import com.sequoiadrive.user.v1.FindCustomerByEmailRequest;
import com.sequoiadrive.user.v1.GetCustomerRequest;
import com.sequoiadrive.user.v1.UserServiceGrpc;
import io.grpc.Deadline;
import io.grpc.Grpc;
import io.grpc.InsecureChannelCredentials;
import io.grpc.ManagedChannel;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import java.util.Optional;
import java.util.concurrent.TimeUnit;
import java.util.function.Function;
import org.springframework.beans.factory.DisposableBean;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/**
 * booking's view of user-service's gRPC API (P5), the same table as 2python's user_client.py: NOT_FOUND is "no such
 * customer"; every other failure is a {@link UserServiceException}, never an answer about the customer.
 */
@Component
public class UserClient implements DisposableBean {
    private static final long TIMEOUT_SECONDS = 10;

    private final ManagedChannel channel;
    private final UserServiceGrpc.UserServiceBlockingStub stub;

    UserClient(@Value("${user.grpc.target}") String target) {
        this.channel = Grpc.newChannelBuilder(target, InsecureChannelCredentials.create()).build();
        this.stub = UserServiceGrpc.newBlockingStub(channel);
    }

    /** user-service is unreachable (UNAVAILABLE, DEADLINE_EXCEEDED) or answered unexpectedly (any other status). */
    public static class UserServiceException extends RuntimeException {
        private final boolean unreachable;

        UserServiceException(String message, boolean unreachable, Throwable cause) {
            super(message, cause);
            this.unreachable = unreachable;
        }

        public boolean isUnreachable() {
            return unreachable;
        }
    }

    public Optional<Customer> getCustomer(String id, Deadline deadline) {
        return ask("GetCustomer", deadline, s -> s.getCustomer(GetCustomerRequest.newBuilder().setId(id).build()));
    }

    public Optional<Customer> findByEmail(String email) {
        String normal = Emails.normalize(email); // first, as 2python: nobody has an invalid address, also when user-service is down
        return normal == null ? Optional.empty() : ask("FindCustomerByEmail", Deadline.after(TIMEOUT_SECONDS, TimeUnit.SECONDS), s -> s.findCustomerByEmail(FindCustomerByEmailRequest.newBuilder().setEmail(normal).build()));
    }

    private Optional<Customer> ask(String call, Deadline deadline, Function<UserServiceGrpc.UserServiceBlockingStub, Customer> request) {
        try {
            return Optional.of(request.apply(stub.withDeadline(deadline)));
        } catch (StatusRuntimeException e) {
            Status.Code code = e.getStatus().getCode();
            if (code == Status.Code.NOT_FOUND) {
                return Optional.empty();
            }
            throw new UserServiceException(call + " failed: " + code.name(),
                    code == Status.Code.UNAVAILABLE || code == Status.Code.DEADLINE_EXCEEDED, e);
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
