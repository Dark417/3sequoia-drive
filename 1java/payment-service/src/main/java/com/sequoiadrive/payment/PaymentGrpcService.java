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

    PaymentGrpcService(Ledger ledger, Clock clock, @Value("${payment.timeout-card}") Duration timeoutCard) {
        this.ledger = ledger;
        this.clock = clock;
        this.timeoutCard = timeoutCard;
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
            Ledger.Taken taken = ledger.capture(request.getIdempotencyKey(), request.getReservationId(),
                    request.getAuthorizationKey().isEmpty() ? null : request.getAuthorizationKey(), request.getAmountCents(), now());
            return CaptureResponse.newBuilder().setCapturedCents(taken.capturedCents()).setChargedCents(taken.chargedCents()).build();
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
            ListEntriesResponse.Builder list = ListEntriesResponse.newBuilder();
            for (LedgerEntry e : ledger.entries(request.getReservationId())) {
                list.addEntriesBuilder().setKey(e.getKey()).setKind(EntryKind.valueOf(e.getKind())).setAmountCents(e.getAmountCents())
                        .setCreatedAt(DateTimes.format(e.getCreatedAt()));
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
