package com.sequoiadrive.payment;

import com.sequoiadrive.common.DateTimes;
import com.sequoiadrive.common.Ids;
import com.sequoiadrive.payment.v1.AuthorizeRequest;
import com.sequoiadrive.payment.v1.AuthorizeResponse;
import com.sequoiadrive.payment.v1.CaptureRequest;
import com.sequoiadrive.payment.v1.CaptureResponse;
import com.sequoiadrive.payment.v1.EntryKind;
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
import com.sequoiadrive.payment.v1.VoidResponse;
import io.grpc.Status;
import io.grpc.stub.StreamObserver;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.OptionalLong;
import java.util.function.Supplier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** East-west gRPC API of payment-service (contracts/proto/payment/v1/payment.proto). Status codes follow the proto header. */
@Component
class PaymentGrpcService extends PaymentServiceGrpc.PaymentServiceImplBase {
    static final int KEY_LENGTH = 200;

    private final Ledger ledger;
    private final Clock clock;
    private final Duration timeoutCard;
    private final int feePercent;

    PaymentGrpcService(Ledger ledger, Clock clock, @Value("${payment.timeout-card}") Duration timeoutCard,
            @Value("${payment.platform-fee-percent}") String feePercent) {
        this.ledger = ledger;
        this.clock = clock;
        this.timeoutCard = timeoutCard;
        this.feePercent = feePercentFrom(feePercent);
    }

    /** PLATFORM_FEE_PERCENT: a whole number 0 to 100, default 20 (card D2); anything else refuses to start. */
    static int feePercentFrom(String text) {
        String t = text == null || text.isBlank() ? "20" : text.strip();
        if (!t.matches("0*[0-9]{1,3}") || Integer.parseInt(t) > 100) {
            throw new IllegalStateException("PLATFORM_FEE_PERCENT must be a whole number from 0 to 100, not '" + t + "'");
        }
        return Integer.parseInt(t);
    }

    private Instant now() {
        return clock.instant().truncatedTo(ChronoUnit.SECONDS);
    }

    private static void key(String name, String value) {
        if (value.isEmpty() || value.codePointCount(0, value.length()) > KEY_LENGTH) {
            throw new IllegalArgumentException(name + " must have 1 to " + KEY_LENGTH + " characters");
        }
    }

    private static void amount(int cents) {
        if (cents < 1) {
            throw new IllegalArgumentException("amount_cents must be 1 or more");
        }
    }

    /** One answer, or the status of what went wrong. */
    private static <T> void answer(StreamObserver<T> response, Supplier<T> call) {
        T value;
        try {
            value = call.get();
        } catch (IllegalArgumentException e) {
            response.onError(Status.INVALID_ARGUMENT.withDescription(e.getMessage()).asRuntimeException());
            return;
        } catch (Ledger.KeyReusedException e) {
            response.onError(Status.ALREADY_EXISTS.withDescription(e.getMessage()).asRuntimeException());
            return;
        } catch (Ledger.NotPossibleException e) {
            response.onError(Status.FAILED_PRECONDITION.withDescription(e.getMessage()).asRuntimeException());
            return;
        } catch (Ledger.UnknownAuthorizationException e) {
            response.onError(Status.NOT_FOUND.withDescription(e.getMessage()).asRuntimeException());
            return;
        }
        response.onNext(value);
        response.onCompleted();
    }

    @Override
    public void authorize(AuthorizeRequest request, StreamObserver<AuthorizeResponse> response) {
        answer(response, () -> {
            key("idempotency_key", request.getIdempotencyKey());
            key("reservation_id", request.getReservationId());
            amount(request.getAmountCents());
            TestCard card = request.getCard();
            if (card == TestCard.TEST_CARD_UNSPECIFIED || card == TestCard.UNRECOGNIZED) {
                throw new IllegalArgumentException("unknown card");
            }
            if (card == TestCard.TEST_TIMEOUT) {
                pause(); // before the ledger: a Void may come first
            }
            return AuthorizeResponse.newBuilder().setApproved(ledger.authorize(request.getIdempotencyKey(), request.getReservationId(),
                    request.getAmountCents(), card == TestCard.TEST_DECLINED, now())).build();
        });
    }

    private void pause() {
        try {
            Thread.sleep(timeoutCard);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw Status.UNAVAILABLE.withDescription("payment-service stops").asRuntimeException();
        }
    }

    @Override
    public void capture(CaptureRequest request, StreamObserver<CaptureResponse> response) {
        answer(response, () -> {
            key("idempotency_key", request.getIdempotencyKey());
            key("reservation_id", request.getReservationId());
            amount(request.getAmountCents());
            if (!request.getAuthorizationKey().isEmpty()) {
                key("authorization_key", request.getAuthorizationKey());
            }
            if (!request.getHostId().isEmpty()) {
                key("host_id", request.getHostId());
            }
            int base = request.getShareBaseCents();
            if (base < 0 || base > request.getAmountCents() || base > 0 && request.getHostId().isEmpty()) {
                throw new IllegalArgumentException("share_base_cents is 0 to amount_cents, and above 0 only with host_id");
            }
            Ledger.Taken taken = ledger.capture(request.getIdempotencyKey(), request.getReservationId(),
                    request.getAuthorizationKey().isEmpty() ? null : request.getAuthorizationKey(), request.getAmountCents(), now(),
                    request.getHostId().isEmpty() ? null : request.getHostId(), base, feePercent);
            return CaptureResponse.newBuilder().setCapturedCents(taken.capturedCents()).setChargedCents(taken.chargedCents())
                    .setPlatformFeeCents(taken.platformFeeCents()).setHostEarningCents(taken.hostEarningCents()).build();
        });
    }

    @Override
    public void void_(VoidRequest request, StreamObserver<VoidResponse> response) {
        answer(response, () -> {
            key("authorization_key", request.getAuthorizationKey());
            key("reservation_id", request.getReservationId());
            ledger.voidAuthorization(request.getAuthorizationKey(), request.getReservationId(), now());
            return VoidResponse.getDefaultInstance();
        });
    }

    @Override
    public void listEntries(ListEntriesRequest request, StreamObserver<ListEntriesResponse> response) {
        answer(response, () -> {
            key("reservation_id", request.getReservationId());
            OptionalLong after = Ids.parse(request.getPageToken().isEmpty() ? "0" : request.getPageToken());
            if (after.isEmpty()) {
                throw new IllegalArgumentException("malformed page_token '" + request.getPageToken() + "'");
            }
            Ledger.Page page = ledger.entries(request.getReservationId(), after.getAsLong());
            ListEntriesResponse.Builder list = ListEntriesResponse.newBuilder().setNextPageToken(page.next() == null ? "" : Ids.format(page.next()));
            for (LedgerEntry e : page.rows()) {
                list.addEntriesBuilder().setKey(e.getKey()).setKind(EntryKind.valueOf(e.getKind())).setAmountCents(e.getAmountCents())
                        .setCreatedAt(DateTimes.format(e.getCreatedAt()));
            }
            return list.build();
        });
    }

    @Override
    public void listHostEarnings(ListHostEarningsRequest request, StreamObserver<ListHostEarningsResponse> response) {
        answer(response, () -> {
            key("host_id", request.getHostId());
            Long before = null;
            if (!request.getPageToken().isEmpty()) {
                OptionalLong token = Ids.parse(request.getPageToken());
                if (token.isEmpty()) {
                    throw new IllegalArgumentException("malformed page_token '" + request.getPageToken() + "'");
                }
                before = token.getAsLong();
            }
            Ledger.HostPage page = ledger.hostEarnings(request.getHostId(), before);
            ListHostEarningsResponse.Builder list = ListHostEarningsResponse.newBuilder()
                    .setNextPageToken(page.next() == null ? "" : Ids.format(page.next()));
            for (Ledger.HostEarning e : page.rows()) {
                list.addEntriesBuilder().setReservationId(e.reservationId()).setPlatformFeeCents(e.platformFeeCents())
                        .setHostEarningCents(e.hostEarningCents()).setCreatedAt(DateTimes.format(e.createdAt()));
            }
            return list.build();
        });
    }

    @Override
    public void listOpenAuthorizations(ListOpenAuthorizationsRequest request, StreamObserver<ListOpenAuthorizationsResponse> response) {
        answer(response, () -> {
            Instant createdBefore = DateTimes.parse(request.getCreatedBefore());
            OptionalLong after = Ids.parse(request.getPageToken().isEmpty() ? "0" : request.getPageToken());
            if (after.isEmpty()) {
                throw new IllegalArgumentException("malformed page_token '" + request.getPageToken() + "'");
            }
            Ledger.Page page = ledger.openAuthorizations(createdBefore, after.getAsLong());
            return ListOpenAuthorizationsResponse.newBuilder()
                    .addAllAuthorizations(page.rows().stream().map(e -> OpenAuthorization.newBuilder()
                            .setAuthorizationKey(e.getKey()).setReservationId(e.getReservationId()).build()).toList())
                    .setNextPageToken(page.next() == null ? "" : Ids.format(page.next())).build();
        });
    }
}
