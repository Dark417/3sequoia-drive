package com.sequoiadrive.booking;

import com.sequoiadrive.common.DateTimes;
import com.sequoiadrive.payment.v1.AuthorizeRequest;
import com.sequoiadrive.payment.v1.CaptureRequest;
import com.sequoiadrive.payment.v1.ListEntriesRequest;
import com.sequoiadrive.payment.v1.ListEntriesResponse;
import com.sequoiadrive.payment.v1.ListHostEarningsRequest;
import com.sequoiadrive.payment.v1.ListHostEarningsResponse;
import com.sequoiadrive.payment.v1.ListOpenAuthorizationsRequest;
import com.sequoiadrive.payment.v1.ListOpenAuthorizationsResponse;
import com.sequoiadrive.payment.v1.OpenAuthorization;
import com.sequoiadrive.payment.v1.PaymentServiceGrpc;
import com.sequoiadrive.payment.v1.TestCard;
import com.sequoiadrive.payment.v1.VoidRequest;
import io.grpc.Grpc;
import io.grpc.InsecureChannelCredentials;
import io.grpc.ManagedChannel;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;
import java.util.function.Function;
import org.springframework.beans.factory.DisposableBean;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** booking's view of payment-service's gRPC API (P7, contracts/proto/payment/v1/payment.proto); the same as 2python's payment_client.py. */
@Component
public class PaymentClient implements DisposableBean {
    static final Duration TIMEOUT = Duration.ofSeconds(3);

    private final ManagedChannel channel;
    private final PaymentServiceGrpc.PaymentServiceBlockingStub stub;

    PaymentClient(@Value("${payment.grpc.target}") String target) {
        this.channel = Grpc.newChannelBuilder(target, InsecureChannelCredentials.create()).build();
        this.stub = PaymentServiceGrpc.newBlockingStub(channel);
    }

    /** payment-service is unreachable or answered unexpectedly. Never "declined". */
    public static class PaymentException extends RuntimeException {
        private final boolean unreachable;

        PaymentException(String message, boolean unreachable, Throwable cause) {
            super(message, cause);
            this.unreachable = unreachable;
        }

        /** Only UNAVAILABLE and DEADLINE_EXCEEDED: the call did not get an answer, and may have been written all the same. */
        public boolean isUnreachable() {
            return unreachable;
        }
    }

    public static class DeclinedException extends RuntimeException {}

    /** @param kind an EntryKind of the proto */
    public record Entry(String kind, long amountCents, Instant at) {}

    /** @param card a PaymentMethod of the contract. DeclinedException when the bank says no. */
    public void authorize(String key, String reservationId, long amountCents, String card, Duration timeout) {
        AuthorizeRequest request = AuthorizeRequest.newBuilder().setIdempotencyKey(key).setReservationId(reservationId)
                .setAmountCents(Math.toIntExact(amountCents)).setCard(TestCard.valueOf(card)).build();
        if (!ask("Authorize", timeout, s -> s.authorize(request)).getApproved()) {
            throw new DeclinedException();
        }
    }

    /**
     * @param authorizationKey null: the reservation has none, all of it is charged
     * @param hostId P10: with {@code shareBaseCents} (card D3), payment-service writes the host's share with the capture; null and 0 for a
     *     company vehicle
     */
    public void capture(String key, String reservationId, String authorizationKey, long amountCents, String hostId, long shareBaseCents) {
        CaptureRequest request = CaptureRequest.newBuilder().setIdempotencyKey(key).setReservationId(reservationId)
                .setAuthorizationKey(authorizationKey == null ? "" : authorizationKey).setAmountCents(Math.toIntExact(amountCents))
                .setHostId(hostId == null ? "" : hostId).setShareBaseCents(Math.toIntExact(shareBaseCents)).build();
        ask("Capture", TIMEOUT, s -> s.capture(request));
    }

    /** P10: one capture's share of a host. */
    public record HostShare(String reservationId, long platformFeeCents, long hostEarningCents) {}

    /** P10: the next page is {@code next}, "" after the last. */
    public record HostPage(List<HostShare> shares, String next) {}

    /** P10: one page of the host's shares, newest first; the first page is "". */
    public HostPage hostEarnings(String hostId, String page) {
        ListHostEarningsRequest request = ListHostEarningsRequest.newBuilder().setHostId(hostId).setPageToken(page).build();
        ListHostEarningsResponse r = ask("ListHostEarnings", TIMEOUT, s -> s.listHostEarnings(request));
        return new HostPage(r.getEntriesList().stream().map(e -> new HostShare(e.getReservationId(), e.getPlatformFeeCents(), e.getHostEarningCents()))
                .toList(), r.getNextPageToken());
    }

    public void voidAuthorization(String authorizationKey, String reservationId, Duration timeout) {
        VoidRequest request = VoidRequest.newBuilder().setAuthorizationKey(authorizationKey).setReservationId(reservationId).build();
        ask("Void", timeout, s -> s.void_(request));
    }

    /** Every page (card PR14-R8-1); the time limit is for all of them together. */
    public List<Entry> entries(String reservationId) {
        long stopAt = System.nanoTime() + TIMEOUT.toNanos();
        List<Entry> found = new ArrayList<>();
        String page = "";
        do {
            ListEntriesRequest request = ListEntriesRequest.newBuilder().setReservationId(reservationId).setPageToken(page).build();
            ListEntriesResponse r = ask("ListEntries", Duration.ofNanos(stopAt - System.nanoTime()), s -> s.listEntries(request));
            r.getEntriesList().forEach(e -> found.add(new Entry(e.getKind().name(), e.getAmountCents(), DateTimes.parse(e.getCreatedAt()))));
            page = r.getNextPageToken();
        } while (!page.isEmpty());
        return found;
    }

    /** What to pass as {@code page} for the next ones is {@code next}, "" after the last. */
    public record OpenPage(List<OpenAuthorization> authorizations, String next) {}

    /** Open authorizations created before that time, oldest first; the first page is "". */
    public OpenPage openAuthorizations(Instant createdBefore, String page) {
        ListOpenAuthorizationsRequest request = ListOpenAuthorizationsRequest.newBuilder().setCreatedBefore(DateTimes.format(createdBefore))
                .setPageToken(page).build();
        ListOpenAuthorizationsResponse r = ask("ListOpenAuthorizations", TIMEOUT, s -> s.listOpenAuthorizations(request));
        return new OpenPage(r.getAuthorizationsList(), r.getNextPageToken());
    }

    private <T> T ask(String call, Duration timeout, Function<PaymentServiceGrpc.PaymentServiceBlockingStub, T> request) {
        try {
            return request.apply(stub.withDeadlineAfter(timeout.toMillis(), TimeUnit.MILLISECONDS));
        } catch (StatusRuntimeException e) {
            Status.Code code = e.getStatus().getCode();
            throw new PaymentException(call + " failed: " + code.name(), code == Status.Code.UNAVAILABLE || code == Status.Code.DEADLINE_EXCEEDED, e);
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
