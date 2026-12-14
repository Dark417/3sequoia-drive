package com.sequoiadrive.common;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.sequoiadrive.fleet.v1.FleetServiceGrpc;
import com.sequoiadrive.fleet.v1.GetVehicleRequest;
import com.sequoiadrive.fleet.v1.GetVehicleResponse;
import io.grpc.Grpc;
import io.grpc.InsecureChannelCredentials;
import io.grpc.InsecureServerCredentials;
import io.grpc.ManagedChannel;
import io.grpc.Server;
import io.grpc.stub.StreamObserver;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;

/** The classes generated from contracts/proto (grpc-java 1.86.0 + protobuf-java 4.37.0) work end to end. */
class FleetGrpcRoundTripTest {
    @Test
    void getVehicleRoundTrips() throws Exception {
        FleetServiceGrpc.FleetServiceImplBase service = new FleetServiceGrpc.FleetServiceImplBase() {
            @Override
            public void getVehicle(GetVehicleRequest request, StreamObserver<GetVehicleResponse> response) {
                response.onNext(GetVehicleResponse.newBuilder().setVehicleId(request.getVehicleId()).setDailyRateCents(4599).build());
                response.onCompleted();
            }
        };
        Server server = Grpc.newServerBuilderForPort(0, InsecureServerCredentials.create()).addService(service).build().start();
        ManagedChannel channel = Grpc.newChannelBuilder("localhost:" + server.getPort(), InsecureChannelCredentials.create()).build();
        try {
            GetVehicleResponse r = FleetServiceGrpc.newBlockingStub(channel)
                    .getVehicle(GetVehicleRequest.newBuilder().setVehicleId("7").build());
            assertEquals("7", r.getVehicleId());
            assertEquals(4599, r.getDailyRateCents());
        } finally {
            channel.shutdownNow().awaitTermination(5, TimeUnit.SECONDS);
            server.shutdownNow().awaitTermination(5, TimeUnit.SECONDS);
        }
    }
}
