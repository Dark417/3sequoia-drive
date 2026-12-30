package com.sequoiadrive.payment;

import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.time.Instant;
import java.util.List;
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

    record Taken(int capturedCents, int chargedCents) {}

    /** {@code next}: {@code after} of the next page, null on the last. */
    record Page(List<LedgerEntry> rows, Long next) {}

    static final int ENTRIES_AT_MOST = 500;

    @PersistenceContext
    private EntityManager em;
    static int perPage = 500; // smaller in a test

    /** False: declined, and nothing is written. */
    @Transactional
    public boolean authorize(String key, String reservationId, int amountCents, boolean declined, Instant now) {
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
        String chargeKey = key + ":charge";
        LedgerEntry capture = row(key);
        LedgerEntry charge = row(chargeKey);
        if (capture != null || charge != null) {
            Taken done = new Taken(amountOf(capture), amountOf(charge));
            if (!isOf(capture, "CAPTURE", reservationId, authorizationKey) || !isOf(charge, "CHARGE", reservationId, authorizationKey)
                    || done.capturedCents + done.chargedCents != amountCents) {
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
        return new Taken(captured, amountCents - captured);
    }

    /** A Capture without an authorization writes only "<key>:charge", and its key is used all the same (PR #14 round 3). */
    private boolean chargedUnder(String key) {
        return row(key + ":charge") != null;
    }

    /** A caller used `key` as its own: a row of that name, a Capture without an authorization, or a Void (PR #14 round 6). */
    private boolean used(String key) {
        return row(key) != null || chargedUnder(key) || endOf(key) != null;
    }

    /** A caller key and a derived key ("<key>:charge", "<key>:void") are never the same row, in either order (PR #14 round 4). */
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

    private static final String[][] DERIVED = {{":charge", "CHARGE"}, {":void", "VOID"}};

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

    @Transactional(readOnly = true)
    public List<LedgerEntry> entries(String reservationId) {
        return em.createQuery("select e from LedgerEntry e where e.reservationId = :r and e.amountCents > 0 order by e.id", LedgerEntry.class)
                .setParameter("r", reservationId).setMaxResults(ENTRIES_AT_MOST).getResultList();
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

    private LedgerEntry row(String key) {
        return em.createQuery("select e from LedgerEntry e where e.key = :k", LedgerEntry.class)
                .setParameter("k", key).getResultStream().findFirst().orElse(null);
    }

    private LedgerEntry endOf(String authorizationKey) {
        return em.createQuery("select e from LedgerEntry e where e.authorizationKey = :k and e.kind in ('CAPTURE', 'VOID')", LedgerEntry.class)
                .setParameter("k", authorizationKey).getResultStream().findFirst().orElse(null);
    }
}
