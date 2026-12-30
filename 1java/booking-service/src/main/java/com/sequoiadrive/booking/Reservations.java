package com.sequoiadrive.booking;

import com.sequoiadrive.common.BusinessException;
import io.grpc.Deadline;
import jakarta.persistence.EntityManager;
import java.security.SecureRandom;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.function.Consumer;
import java.util.function.Supplier;
import java.util.stream.Collectors;
import org.springframework.beans.factory.annotation.Autowired;
import org.sqlite.SQLiteException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/** The only reader and writer of the reservations table. Same rules as the resolvers in 2python's schema.py. */
@Service
public class Reservations {
    static final String CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"; // no I, L, O, 0, 1
    static final int CODE_ATTEMPTS = 5;
    private static final SecureRandom RANDOM = new SecureRandom();

    private final EntityManager em;
    private final TransactionTemplate tx;
    private final Supplier<String> codes;

    @Autowired
    public Reservations(EntityManager em, TransactionTemplate tx) {
        this(em, tx, Reservations::newConfirmationCode);
    }

    Reservations(EntityManager em, TransactionTemplate tx, Supplier<String> codes) {
        this.em = em;
        this.tx = tx;
        this.codes = codes;
    }

    public static String newConfirmationCode() {
        StringBuilder code = new StringBuilder("SQ-");
        for (int i = 0; i < 6; i++) {
            code.append(CODE_ALPHABET.charAt(RANDOM.nextInt(CODE_ALPHABET.length())));
        }
        return code.toString();
    }

    /** A confirmation code for a new reservation; {@link #insert} draws another one when it is taken. */
    public String newCode() {
        return codes.get();
    }

    /**
     * Insert the CONFIRMED row; a confirmation code that is already taken is drawn again (5 codes at most), and the hold is told
     * with {@code redrawn} (fleet names it to an Admin whose maintenance is refused). Nothing is committed after `deadline`.
     */
    public Reservation insert(Reservation row, Deadline deadline, Consumer<Reservation> redrawn) {
        for (int attempt = 1; ; attempt++) {
            try {
                tx.executeWithoutResult(status -> {
                    em.persist(row);
                    em.flush();
                    // Here the waits for a pooled connection and for the write lock (BEGIN IMMEDIATE) are over.
                    CommitBy.limit(em, deadline, "booked");
                });
                return row;
            } catch (RuntimeException e) {
                if (CommitBy.gaveUp(e)) {
                    throw CommitBy.tooLong("booked", e);
                }
                if (!isConstraintViolation(e) || attempt == CODE_ATTEMPTS) {
                    throw e;
                }
            }
            row.setConfirmationCode(codes.get());
            redrawn.accept(row);
        }
    }

    /** Hibernate's SQLite dialect does not translate a unique violation, so look for SQLite's own result code. */
    private static boolean isConstraintViolation(Throwable e) {
        for (; e != null; e = e.getCause()) {
            if (e instanceof SQLiteException s && s.getResultCode().name().startsWith("SQLITE_CONSTRAINT")) {
                return true;
            }
        }
        return false;
    }

    /** The customer's reservation with that code; another customer's looks like none. */
    public Optional<Reservation> find(String confirmationCode, String customerId) {
        return em.createQuery("select r from Reservation r where r.confirmationCode = :c and r.customerId = :u",
                        Reservation.class)
                .setParameter("c", confirmationCode).setParameter("u", customerId).getResultList().stream().findFirst();
    }

    /** The customer's reservation with that id (the federation entity lookup); another customer's looks like none. */
    public Optional<Reservation> findById(String id, String customerId) {
        return em.createQuery("select r from Reservation r where r.id = :id and r.customerId = :u", Reservation.class)
                .setParameter("id", id).setParameter("u", customerId).getResultList().stream().findFirst();
    }

    /** P9: the reservations on this host's vehicles, newest first (by createdAt, then id). */
    public List<Reservation> listForHost(String hostId) {
        return em.createQuery("select r from Reservation r where r.hostId = :h order by r.createdAt desc, r.id", Reservation.class)
                .setParameter("h", hostId).getResultList();
    }

    /** P10: those of these reservations (by id) that are on this host's vehicles. */
    public List<Reservation> forHost(Set<String> ids, String hostId) {
        return em.createQuery("select r from Reservation r where r.id in :ids and r.hostId = :h", Reservation.class)
                .setParameter("ids", ids).setParameter("h", hostId).getResultList();
    }

    /** The customer's reservations, newest first (by createdAt, then id). */
    public List<Reservation> list(String customerId) {
        return em.createQuery("select r from Reservation r where r.customerId = :u order by r.createdAt desc, r.id",
                        Reservation.class)
                .setParameter("u", customerId).getResultList();
    }

    /** P9: a request (PENDING) holds the vehicle and its authorization, too. */
    static final List<ReservationStatus> LIVE = List.of(ReservationStatus.CONFIRMED, ReservationStatus.ACTIVE, ReservationStatus.PENDING);

    /**
     * P6: the holds that those of these reservations (by id) rely on which are live: CONFIRMED or ACTIVE. P7: and, until fleet knows,
     * of a one-way rental that is back: its hold says where the vehicle belongs.
     */
    public Set<String> liveHolds(Set<String> ids) {
        // getResultList, not getResultStream: outside a transaction the EntityManager is closed before a stream is read, and it is empty.
        return em.createQuery("select r from Reservation r where r.id in :ids and (r.status in :live or r.movePending)", Reservation.class)
                .setParameter("ids", ids).setParameter("live", LIVE)
                .getResultList().stream().map(Reservation::getHold).collect(Collectors.toSet());
    }

    /** P7: the authorizations that those of these reservations (by id) rely on which are live, or still have to be captured or given back. */
    public Set<String> reliedOnAuthorizations(Set<String> ids) {
        return em.createQuery("select r from Reservation r where r.id in :ids and (r.status in :live or r.paymentPending)", Reservation.class)
                .setParameter("ids", ids).setParameter("live", LIVE)
                .getResultList().stream().map(Reservation::getAuthorizationKey).collect(Collectors.toSet());
    }

    static final int PENDING_AT_ONCE = 1000;

    /** P7: the reservations that fleet or payment still has to hear about ({@link Pending}). */
    public List<Reservation> pending() {
        return pending("");
    }

    /** The same, beginning after `after` and going round to the lowest ids (PR #14 finding 1; 2python: pending.settle_all with a Place). */
    public List<Reservation> pending(String after) {
        List<Reservation> rows = new ArrayList<>(em.createQuery(
                "select r from Reservation r where (r.movePending or r.paymentPending) and r.id > :after order by r.id", Reservation.class)
                .setParameter("after", after).setMaxResults(PENDING_AT_ONCE).getResultList());
        if (!after.isEmpty() && rows.size() < PENDING_AT_ONCE) {
            rows.addAll(em.createQuery("select r from Reservation r where (r.movePending or r.paymentPending) and r.id <= :after order by r.id",
                    Reservation.class).setParameter("after", after).setMaxResults(PENDING_AT_ONCE - rows.size()).getResultList());
        }
        return rows;
    }

    /**
     * CONFIRMED to CANCELLED. RESERVATION_NOT_FOUND when the customer has no such code; CANNOT_CANCEL when the
     * reservation is not CONFIRMED, pickup has passed, or a concurrent cancel won. The caller releases the hold after.
     */
    public Reservation cancel(String confirmationCode, String customerId, Instant now) {
        Reservation row = find(confirmationCode, customerId).orElseThrow(
                () -> new BusinessException("RESERVATION_NOT_FOUND", "no reservation '" + confirmationCode + "'"));
        if (!row.canCancel(now)) {
            throw cannotCancel();
        }
        return tx.execute(status -> {
            int updated = em.createQuery("update Reservation r set r.status = :to,"
                            + " r.paymentPending = case when r.authorizationKey is null then false else true end"
                            + " where r.id = :id and r.customerId = :u and r.status = :from")
                    // P9: from the status read, so a request the host accepted meanwhile is not cancelled by a cancel that read it PENDING
                    .setParameter("to", ReservationStatus.CANCELLED).setParameter("from", row.getStatus())
                    .setParameter("id", row.getId()).setParameter("u", customerId).executeUpdate();
            if (updated != 1) {
                throw cannotCancel();
            }
            // As it is now, with the hold to release: the dates may have changed since the read above (P6).
            return findById(row.getId(), customerId).orElseThrow();
        });
    }

    /** P9, host operations: RESERVATION_NOT_FOUND unless it is on one of this host's vehicles. */
    public Reservation findForHost(String confirmationCode, String hostId) {
        return em.createQuery("select r from Reservation r where r.confirmationCode = :c and r.hostId = :h", Reservation.class)
                .setParameter("c", confirmationCode).setParameter("h", hostId).getResultList().stream().findFirst().orElseThrow(
                        () -> new BusinessException("RESERVATION_NOT_FOUND", "no reservation '" + confirmationCode + "'"));
    }

    /**
     * P9, one conditional update (P9 Plan section 2): `from` to `to`, as the row is now; empty when another change won. From PENDING only
     * before expiresAt (the time decides, not the job), from CONFIRMED only before pickupAt. {@code letGo}: the authorization is to be given
     * back ({@link Pending}); {@code byHost}: cancelledByHost. {@code clock} is read inside the transaction, once the write lock (BEGIN
     * IMMEDIATE) is there (PR #15 round 4).
     */
    public Optional<Reservation> hostChanges(Reservation row, ReservationStatus from, ReservationStatus to, boolean letGo, boolean byHost, Supplier<Instant> clock) {
        return tx.execute(status -> {
            Instant now = clock.get(); // here the waits for a pooled connection and for the write lock are over
            int updated = em.createQuery("update Reservation r set"
                            + (letGo ? " r.paymentPending = case when r.authorizationKey is null then false else true end," : "")
                            + (byHost ? " r.cancelledByHost = true," : "")
                            + " r.status = :to"
                            + " where r.id = :id and r.status = :from and "
                            + (from == ReservationStatus.PENDING ? "r.expiresAt > :now" : "r.pickupAt > :now"))
                    .setParameter("to", to).setParameter("from", from)
                    .setParameter("id", row.getId()).setParameter("now", now).executeUpdate();
            if (updated != 1) {
                return Optional.<Reservation>empty();
            }
            em.clear(); // the row as it is now, not the copy read before the update
            return Optional.of(em.find(Reservation.class, row.getId()));
        });
    }

    private static BusinessException cannotCancel() {
        return new BusinessException("CANNOT_CANCEL", "only a confirmed reservation before pickup can be cancelled");
    }
}
