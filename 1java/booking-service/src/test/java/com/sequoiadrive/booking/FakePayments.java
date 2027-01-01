package com.sequoiadrive.booking;

import com.sequoiadrive.payment.v1.AuthorizeRequest;
import com.sequoiadrive.payment.v1.AuthorizeResponse;
import com.sequoiadrive.payment.v1.CaptureRequest;
import com.sequoiadrive.payment.v1.CaptureResponse;
import com.sequoiadrive.payment.v1.EntryKind;
import com.sequoiadrive.payment.v1.HostEarningEntry;
import com.sequoiadrive.payment.v1.LedgerEntry;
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
import io.grpc.Server;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import io.grpc.netty.shaded.io.grpc.netty.NettyServerBuilder;
import io.grpc.stub.StreamObserver;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.InetSocketAddress;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;

/**
 * An in-process fake of payment's gRPC API on a free localhost port, following contracts/proto/payment/v1/payment.proto (the real rules are
 * tested in payment-service). Knobs: the calls in {@link #down} do not arrive; those in {@link #lost} do their work and lose their answer.
 */
final class FakePayments extends PaymentServiceGrpc.PaymentServiceImplBase {
    record Row(String key, String reservationId, EntryKind kind, int cents, String authorizationKey) {}

    final List<Row> rows = new ArrayList<>();
    final Set<String> closed = new HashSet<>(); // voided before they were authorized
    final Set<String> down = new HashSet<>();
    final Set<String> slow = new HashSet<>(); // authorization keys whose Void waits 50 ms and then times out
    final Set<String> lost = new HashSet<>();
    final List<String> pages = new ArrayList<>(); // the page token of every ListOpenAuthorizations, in order
    int entriesPerPage = 500; // ListEntries; smaller in a test
    final List<String> shares = new ArrayList<>(); // ListHostEarnings: the reservation ids of every host, newest first, 500 per page
    private final Server server;

    FakePayments() {
        try {
            server = NettyServerBuilder.forAddress(new InetSocketAddress("127.0.0.1", 0)).addService(this).build().start();
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    String target() {
        return "127.0.0.1:" + server.getPort();
    }

    void stop() throws InterruptedException {
        server.shutdownNow().awaitTermination(5, TimeUnit.SECONDS);
    }

    synchronized void reset() {
        rows.clear();
        closed.clear();
        down.clear();
        lost.clear();
        slow.clear();
        pages.clear();
        entriesPerPage = 500;
        shares.clear();
    }

    /** "AUTHORIZE 100, VOID 100" of all rows, in order. */
    synchronized String ledger() {
        return String.join(", ", rows.stream().map(r -> r.kind + " " + r.cents).toList());
    }

    synchronized List<String> openKeys() {
        return rows.stream().filter(r -> r.kind == EntryKind.AUTHORIZE && rows.stream().noneMatch(e -> r.key.equals(e.authorizationKey))).map(Row::key).toList();
    }

    private Row row(String key) {
        return rows.stream().filter(r -> r.key.equals(key)).findFirst().orElse(null);
    }

    private synchronized <T> void answer(String call, StreamObserver<T> response, Supplier<T> work) {
        try {
            if (down.contains(call)) {
                throw Status.UNAVAILABLE.asRuntimeException();
            }
            T value = work.get();
            if (lost.contains(call)) {
                throw Status.DEADLINE_EXCEEDED.asRuntimeException();
            }
            response.onNext(value);
            response.onCompleted();
        } catch (StatusRuntimeException e) {
            response.onError(e);
        }
    }

    /** TEST_TIMEOUT: as if the deadline was over, and then written all the same. */
    @Override
    public void authorize(AuthorizeRequest r, StreamObserver<AuthorizeResponse> response) {
        answer("Authorize", response, () -> {
            if (closed.contains(r.getIdempotencyKey())) {
                throw Status.FAILED_PRECONDITION.asRuntimeException();
            }
            boolean approved = r.getCard() != TestCard.TEST_DECLINED;
            if (approved && row(r.getIdempotencyKey()) == null) {
                rows.add(new Row(r.getIdempotencyKey(), r.getReservationId(), EntryKind.AUTHORIZE, r.getAmountCents(), null));
            }
            if (r.getCard() == TestCard.TEST_TIMEOUT) {
                throw Status.DEADLINE_EXCEEDED.asRuntimeException();
            }
            return AuthorizeResponse.newBuilder().setApproved(approved).build();
        });
    }

    @Override
    public void capture(CaptureRequest r, StreamObserver<CaptureResponse> response) {
        answer("Capture", response, () -> {
            if (row(r.getIdempotencyKey()) == null && row(r.getIdempotencyKey() + ":charge") == null) {
                Row authorized = row(r.getAuthorizationKey());
                int captured = authorized == null ? 0 : Math.min(authorized.cents, r.getAmountCents());
                if (captured > 0) {
                    rows.add(new Row(r.getIdempotencyKey(), r.getReservationId(), EntryKind.CAPTURE, captured, r.getAuthorizationKey()));
                }
                if (r.getAmountCents() > captured) {
                    rows.add(new Row(r.getIdempotencyKey() + ":charge", r.getReservationId(), EntryKind.CHARGE, r.getAmountCents() - captured, r.getAuthorizationKey()));
                }
            }
            return CaptureResponse.getDefaultInstance();
        });
    }

    @Override
    public void void_(VoidRequest r, StreamObserver<VoidResponse> response) {
        if (slow.contains(r.getAuthorizationKey())) {
            try {
                Thread.sleep(50);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
            response.onError(Status.DEADLINE_EXCEEDED.asRuntimeException());
            return;
        }
        answer("Void", response, () -> {
            Row authorized = row(r.getAuthorizationKey());
            if (authorized == null) {
                closed.add(r.getAuthorizationKey());
            } else if (openKeys().contains(authorized.key)) {
                rows.add(new Row(authorized.key + ":void", r.getReservationId(), EntryKind.VOID, authorized.cents, authorized.key));
            }
            return VoidResponse.getDefaultInstance();
        });
    }

    @Override
    public void listEntries(ListEntriesRequest r, StreamObserver<ListEntriesResponse> response) {
        answer("ListEntries", response, () -> {
            List<LedgerEntry> all = rows.stream().filter(e -> e.reservationId.equals(r.getReservationId())).map(e -> LedgerEntry.newBuilder()
                    .setKey(e.key).setKind(e.kind).setAmountCents(e.cents).setCreatedAt("2030-01-01T00:00:00Z").build()).toList();
            int from = r.getPageToken().isEmpty() ? 0 : Integer.parseInt(r.getPageToken()); // a page token is an index
            int to = Math.min(all.size(), from + entriesPerPage);
            return ListEntriesResponse.newBuilder().addAllEntries(all.subList(from, to)).setNextPageToken(to < all.size() ? String.valueOf(to) : "").build();
        });
    }

    /** Every share is 2 cents for the platform and 8 for the host. */
    @Override
    public void listHostEarnings(ListHostEarningsRequest r, StreamObserver<ListHostEarningsResponse> response) {
        answer("ListHostEarnings", response, () -> {
            int from = r.getPageToken().isEmpty() ? 0 : Integer.parseInt(r.getPageToken());
            int to = Math.min(shares.size(), from + 500);
            return ListHostEarningsResponse.newBuilder().addAllEntries(shares.subList(from, to).stream().map(id -> HostEarningEntry.newBuilder()
                    .setReservationId(id).setPlatformFeeCents(2).setHostEarningCents(8).build()).toList()).setNextPageToken(to < shares.size() ? String.valueOf(to) : "").build();
        });
    }

    /** One key per page; every authorization counts as old (payment's own tests check the age). */
    @Override
    public void listOpenAuthorizations(ListOpenAuthorizationsRequest r, StreamObserver<ListOpenAuthorizationsResponse> response) {
        answer("ListOpenAuthorizations", response, () -> {
            pages.add(r.getPageToken());
            ListOpenAuthorizationsResponse.Builder page = ListOpenAuthorizationsResponse.newBuilder();
            List<String> open = openKeys();
            for (int i = r.getPageToken().isEmpty() ? 0 : Integer.parseInt(r.getPageToken()); i < rows.size(); i++) {
                if (open.contains(rows.get(i).key)) {
                    return page.addAuthorizations(OpenAuthorization.newBuilder().setAuthorizationKey(rows.get(i).key)
                            .setReservationId(rows.get(i).reservationId)).setNextPageToken(String.valueOf(i + 1)).build();
                }
            }
            return page.build();
        });
    }
}
