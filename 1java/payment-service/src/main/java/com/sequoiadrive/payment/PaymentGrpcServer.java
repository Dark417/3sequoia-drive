package com.sequoiadrive.payment;

import com.sequoiadrive.common.LoopbackGrpcServer;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** payment's gRPC server on {@code PAYMENT_GRPC_PORT} (default 50055). */
@Component
class PaymentGrpcServer extends LoopbackGrpcServer {
    PaymentGrpcServer(PaymentGrpcService service, @Value("${payment.grpc.port}") int configuredPort) {
        super("payment", service, configuredPort);
    }
}
