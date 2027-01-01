package com.sequoiadrive.payment;

import com.sequoiadrive.common.SqlErrors;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * The only place that writes ledger_entries (contracts/proto/payment/v1/payment.proto). Same rules as 2python's ledger.py. Every
 * call is one transaction that has the write lock from the start (transaction_mode=IMMEDIATE), so of two calls at the same
 * time the second sees the first one's rows.
 */
@Service
public class Ledger {
    /** The key was used before for something else. */
    static class KeyReusedException extends RuntimeException {
        KeyReusedException(String key) {
            super("used before for something else: " + key);
        }
    }

    /** The key is closed, or the authorization has ended in another way. */
    static class NotPossibleException extends RuntimeException {
        NotPossibleException(String message) {
            super(message);
        }
    }

    static class UnknownAuthorizationException extends RuntimeException {
        UnknownAuthorizationException(String key) {
            super("no such authorization of this reservation: " + key);
        }
    }

    /** P10: platformFeeCents and hostEarningCents are 0 without a host's share (cards D2, D3). */
    record Taken(int capturedCents, int chargedCents, int platformFeeCents, int hostEarningCents) {
        Taken(int capturedCents, int chargedCents) {
            this(capturedCents, chargedCents, 0, 0);
        }
    }

    /** P10: one capture's share of a host. */
    record HostEarning(String reservationId, int platformFeeCents, int hostEarningCents, Instant createdAt) {}

    /** P10: {@code next} is {@code before} of the next page, null on the last. */
    record HostPage(List<HostEarning> rows, Long next) {}

    /** Card D2: rounded half up; the host's earning is what is left (share base - fee). */
    static int platformFee(int shareBaseCents, int feePercent) {
        return (int) (((long) shareBaseCents * feePercent + 50) / 100);
    }

    /** {@code next}: {@code after} of the next page, null on the last. */
    record Page(List<LedgerEntry> rows, Long next) {}

    @PersistenceContext
    private EntityManager em;
    static int perPage = 500; // smaller in a test

    /**
     * [SWITCH: LEDGER_LOCK] Call it first in a write transaction. local SQLite: nothing to do, one writer at a time. dev Postgres
     * (P8): an advisory lock per key until the transaction ends; a row lock cannot do it, the row of a new key is not there yet.
     * A key and the keys derived from it share one lock (clashes and used read across them). Sorted, so two calls with the same
     * keys never deadlock. The same as 2python's ledger._writing.
     */
    private void lock(String... keys) {
        java.util.TreeSet<String> names = new java.util.TreeSet<>();
        for (String key : keys) {
            if (key != null) {
                names.add(lockName(key));
            }
        }
        em.unwrap(org.hibernate.Session.class).doWork(connection -> {
            for (String name : names) {
                SqlErrors.onPostgres(connection, "select pg_advisory_xact_lock(hashtextextended(?, 0))", name);
            }
        });
    }

    static String lockName(String key) {
        for (boolean cut = true; cut; ) {
            cut = false;
            for (String[] derived : DERIVED) {
                if (key.endsWith(derived[0])) {
                    key = key.substring(0, key.length() - derived[0].length());
                    cut = true;
                }
            }
        }
        return key;
    }

    /** False: declined, and nothing is written. */
    @Transactional
    public boolean authorize(String key, String reservationId, int amountCents, boolean declined, Instant now) {
        lock(key);
        LedgerEntry same = row(key);
        if (same != null) {
            if (!same.getKind().equals("AUTHORIZE") || !same.getReservationId().equals(reservationId) || same.getAmountCents() != amountCents) {
                throw new KeyReusedException(key);
            }
            return true;
        }
        if (chargedUnder(key)) {
            throw new KeyReusedException(key);
        }
        if (endOf(key) != null) {
            throw new NotPossibleException(key + " was voided before");
        }
        if (clashes(key)) {
            throw new KeyReusedException(key);
        }
        if (declined) {
            return false;
        }
        em.persist(new LedgerEntry(key, reservationId, "AUTHORIZE", amountCents, null, now));
        return true;
    }

    /** {@code authorizationKey} null: the reservation has none. */
    @Transactional
    public Taken capture(String key, String reservationId, String authorizationKey, int amountCents, Instant now) {
        return capture(key, reservationId, authorizationKey, amountCents, now, null, 0, 0);
    }

    /**
     * CAPTURE and CHARGE, and with a host's share base above 0 its PLATFORM_FEE and HOST_EARNING, all in one transaction (P10). {@code hostId}
     * null: a company vehicle.
     */
    @Transactional
    public Taken capture(String key, String reservationId, String authorizationKey, int amountCents, Instant now, String hostId, int shareBaseCents,
            int feePercent) {
        lock(key, authorizationKey);
        String chargeKey = key + ":charge", hostKey = key + ":host", feeKey = key + ":fee";
        LedgerEntry capture = row(key);
        LedgerEntry charge = row(chargeKey);
        LedgerEntry host = row(hostKey);
        LedgerEntry fee = row(feeKey);
        if (capture != null || charge != null || host != null || fee != null) {
            Taken done = new Taken(amountOf(capture), amountOf(charge), amountOf(fee), amountOf(host));
            String doneHost = host != null ? host.getHostId() : fee != null ? fee.getHostId() : null;
            boolean sameShare = shareBaseCents > 0
                    ? done.platformFeeCents + done.hostEarningCents == shareBaseCents && hostId.equals(doneHost) && host != null && fee != null
                    : host == null && fee == null;
            if (!isOf(capture, "CAPTURE", reservationId, authorizationKey) || !isOf(charge, "CHARGE", reservationId, authorizationKey)
                    || !isOf(host, "HOST_EARNING", reservationId, authorizationKey) || !isOf(fee, "PLATFORM_FEE", reservationId, authorizationKey)
                    || done.capturedCents + done.chargedCents != amountCents || !sameShare) {
                throw new KeyReusedException(key);
            }
            return done;
        }
        if (clashes(key) || endOf(key) != null) { // a Void closed the key before (PR #14 round 5)
            throw new KeyReusedException(key);
        }
        int captured = 0;
        if (authorizationKey != null) {
            LedgerEntry authorized = row(authorizationKey);
            if (authorized == null || !authorized.getKind().equals("AUTHORIZE") || !authorized.getReservationId().equals(reservationId)) {
                throw new UnknownAuthorizationException(authorizationKey);
            }
            if (endOf(authorizationKey) != null) {
                throw new NotPossibleException(authorizationKey + " has ended");
            }
            captured = Math.min(amountCents, authorized.getAmountCents());
            em.persist(new LedgerEntry(key, reservationId, "CAPTURE", captured, authorizationKey, now));
        }
        if (amountCents > captured) {
            if (used(chargeKey)) { // nothing is written: the transaction rolls back
                throw new KeyReusedException(key);
            }
            em.persist(new LedgerEntry(chargeKey, reservationId, "CHARGE", amountCents - captured, authorizationKey, now));
        }
        int platformFee = 0, earning = 0;
        if (shareBaseCents > 0) {
            if (used(hostKey) || used(feeKey)) {
                throw new KeyReusedException(key);
            }
            platformFee = platformFee(shareBaseCents, feePercent);
            earning = shareBaseCents - platformFee;
            em.persist(new LedgerEntry(feeKey, reservationId, "PLATFORM_FEE", platformFee, authorizationKey, now, hostId));
            em.persist(new LedgerEntry(hostKey, reservationId, "HOST_EARNING", earning, authorizationKey, now, hostId));
        }
        return new Taken(captured, amountCents - captured, platformFee, earning);
    }

    /** A Capture without an authorization writes only "<key>:charge", and its key is used all the same (PR #14 round 3). */
    private boolean chargedUnder(String key) {
        return row(key + ":charge") != null;
    }

    /** A caller used `key` as its own: a row of that name, a Capture without an authorization, or a Void (PR #14 round 6). */
    private boolean used(String key) {
        return row(key) != null || chargedUnder(key) || endOf(key) != null;
    }

    /** A caller key and a derived key ("<key>:charge", "<key>:void", P10 "<key>:host", "<key>:fee") are never the same row, in either order (PR #14 round 4). */
    private boolean clashes(String key) {
        for (String[] derived : DERIVED) {
            String suffix = derived[0], kind = derived[1];
            LedgerEntry row = row(key + suffix);
            if (row != null && (!row.getKind().equals(kind) || kind.equals("VOID") && !key.equals(row.getAuthorizationKey()))) {
                return true;
            }
            if (key.endsWith(suffix) && row(key.substring(0, key.length() - suffix.length())) != null) {
                return true;
            }
        }
        return false;
    }

    private static final String[][] DERIVED = {{":charge", "CHARGE"}, {":void", "VOID"}, {":host", "HOST_EARNING"}, {":fee", "PLATFORM_FEE"}};

    private static int amountOf(LedgerEntry row) {
        return row == null ? 0 : row.getAmountCents();
    }

    private static boolean isOf(LedgerEntry row, String kind, String reservationId, String authorizationKey) {
        return row == null || row.getKind().equals(kind) && row.getReservationId().equals(reservationId)
                && Objects.equals(row.getAuthorizationKey(), authorizationKey);
    }

    /** Also before the authorization is there: the row (amount 0) closes its key. */
    @Transactional
    public void voidAuthorization(String authorizationKey, String reservationId, Instant now) {
        lock(authorizationKey);
        LedgerEntry authorized = row(authorizationKey);
        LedgerEntry end = endOf(authorizationKey);
        if (authorized != null && (!authorized.getKind().equals("AUTHORIZE") || !authorized.getReservationId().equals(reservationId))
                || end != null && !end.getReservationId().equals(reservationId) || authorized == null && chargedUnder(authorizationKey)) {
            throw new KeyReusedException(authorizationKey);
        }
        if (end != null) {
            if (end.getKind().equals("CAPTURE")) {
                throw new NotPossibleException(authorizationKey + " is captured");
            }
            return;
        }
        if (clashes(authorizationKey) || used(authorizationKey + ":void")) {
            throw new KeyReusedException(authorizationKey);
        }
        em.persist(new LedgerEntry(authorizationKey + ":void", reservationId, "VOID", amountOf(authorized), authorizationKey, now));
    }

    /** The rows of one reservation, one page in the order they were written (card PR14-R8-1). */
    @Transactional(readOnly = true)
    public Page entries(String reservationId, long after) {
        List<LedgerEntry> rows = em.createQuery(
                        "select e from LedgerEntry e where e.reservationId = :r and e.amountCents > 0 and e.id > :after order by e.id", LedgerEntry.class)
                .setParameter("r", reservationId).setParameter("after", after).setMaxResults(perPage).getResultList();
        return new Page(rows, rows.size() == perPage ? rows.get(rows.size() - 1).getId() : null);
    }

    /** Open authorizations created before that time, one page in the order they were written. */
    @Transactional(readOnly = true)
    public Page openAuthorizations(Instant createdBefore, long after) {
        List<LedgerEntry> rows = em.createQuery("select a from LedgerEntry a where a.id > :after and a.kind = 'AUTHORIZE'"
                        + " and a.createdAt < :before and not exists (select 1 from LedgerEntry e where e.authorizationKey = a.key"
                        + " and e.kind in ('CAPTURE', 'VOID')) order by a.id", LedgerEntry.class)
                .setParameter("after", after).setParameter("before", createdBefore).setMaxResults(perPage).getResultList();
        return new Page(rows, rows.size() == perPage ? rows.get(rows.size() - 1).getId() : null);
    }

    /** P10: one page of a host's captures, newest first. Two queries a page. */
    @Transactional(readOnly = true)
    public HostPage hostEarnings(String hostId, Long before) {
        var query = em.createQuery("select e from LedgerEntry e where e.hostId = :h and e.kind = 'HOST_EARNING'"
                + (before == null ? "" : " and e.id < :before") + " order by e.id desc", LedgerEntry.class).setParameter("h", hostId);
        if (before != null) {
            query.setParameter("before", before);
        }
        List<LedgerEntry> earned = query.setMaxResults(perPage).getResultList();
        List<String> feeKeys = earned.stream().map(e -> e.getKey().substring(0, e.getKey().length() - ":host".length()) + ":fee").toList();
        Map<String, Integer> fees = new HashMap<>();
        if (!earned.isEmpty()) {
            em.createQuery("select e from LedgerEntry e where e.key in :k", LedgerEntry.class).setParameter("k", feeKeys).getResultList()
                    .forEach(f -> fees.put(f.getKey(), f.getAmountCents()));
        }
        List<HostEarning> rows = new ArrayList<>();
        for (int i = 0; i < earned.size(); i++) {
            LedgerEntry e = earned.get(i);
            rows.add(new HostEarning(e.getReservationId(), fees.get(feeKeys.get(i)), e.getAmountCents(), e.getCreatedAt()));
        }
        return new HostPage(rows, earned.size() == perPage ? earned.get(earned.size() - 1).getId() : null);
    }

    private LedgerEntry row(String key) {
        return em.createQuery("select e from LedgerEntry e where e.key = :k", LedgerEntry.class)
                .setParameter("k", key).getResultStream().findFirst().orElse(null);
    }

    private LedgerEntry endOf(String authorizationKey) {
        return em.createQuery("select e from LedgerEntry e where e.authorizationKey = :k and e.kind in ('CAPTURE', 'VOID')", LedgerEntry.class)
                .setParameter("k", authorizationKey).getResultStream().findFirst().orElse(null);
    }
}
