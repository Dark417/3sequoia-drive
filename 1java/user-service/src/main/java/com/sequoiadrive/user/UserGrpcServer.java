package com.sequoiadrive.user;

import com.sequoiadrive.common.Emails;
import com.sequoiadrive.common.Ids;
import com.sequoiadrive.common.LoopbackGrpcServer;
import com.sequoiadrive.user.v1.Customer;
import com.sequoiadrive.user.v1.FindCustomerByEmailRequest;
import com.sequoiadrive.user.v1.GetCustomerRequest;
import com.sequoiadrive.user.v1.UserServiceGrpc;
import io.grpc.Status;
import io.grpc.stub.StreamObserver;
import java.util.Optional;
import java.util.OptionalLong;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** user-service's gRPC server on {@code USER_GRPC_PORT} (default 50052; contracts/proto/user/v1/user.proto). */
@Component
class UserGrpcServer extends LoopbackGrpcServer {
    UserGrpcServer(Users users, @Value("${user.grpc.port}") int configuredPort) {
        super("user", new Service(users), configuredPort);
    }

    private static final class Service extends UserServiceGrpc.UserServiceImplBase {
        private final Users users;

        Service(Users users) {
            this.users = users;
        }

        @Override
        public void getCustomer(GetCustomerRequest request, StreamObserver<Customer> response) {
            OptionalLong id = Ids.parse(request.getId());
            answer(id.isEmpty() ? Optional.empty() : users.findById(id.getAsLong()), response);
        }

        @Override
        public void findCustomerByEmail(FindCustomerByEmailRequest request, StreamObserver<Customer> response) {
            String email = Emails.normalize(request.getEmail());
            answer(email == null ? Optional.empty() : users.findByEmail(email), response);
        }

        private static void answer(Optional<UserRow> row, StreamObserver<Customer> response) {
            if (row.isEmpty()) {
                response.onError(Status.NOT_FOUND.withDescription("no such account").asRuntimeException());
                return;
            }
            String expires = row.get().getLicenseExpiresOn();
            String phone = row.get().getFullName() == null || row.get().getPhone() == null ? "" : row.get().getPhone(); // P9: empty while no profile is saved
            response.onNext(Customer.newBuilder().setId(Ids.format(row.get().getId())).setEmail(row.get().getEmail())
                    .setLicenseExpiresOn(expires == null ? "" : expires).setPhone(phone).build());
            response.onCompleted();
        }
    }
}
