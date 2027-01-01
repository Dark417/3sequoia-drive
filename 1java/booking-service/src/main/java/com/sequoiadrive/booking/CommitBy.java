package com.sequoiadrive.booking;

import com.sequoiadrive.common.SqlErrors;
import com.sequoiadrive.common.UncodedException;
import io.grpc.Deadline;
import jakarta.persistence.EntityManager;
import java.util.concurrent.TimeUnit;
import org.hibernate.Session;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.sqlite.SQLiteErrorCode;
import org.sqlite.SQLiteException;

/**
 * Nothing is committed after a deadline; the same as 2python's db.commit_by. The wait of the COMMIT counts: with another connection in the
 * middle of a read, SQLite's COMMIT waits for it, after every statement went through (review PR #12, round 5).
 */
final class CommitBy {
    private CommitBy() {}

    /**
     * Call it last inside the transaction: UncodedException when the time is over, else the COMMIT waits no longer than what is left.
     * [SWITCH: LOCK_WAIT] local SQLite; dev Postgres (P8) has no such wait: its COMMIT takes no lock.
     */
    static void limit(EntityManager em, Deadline deadline, String nothing) {
        int left = (int) Math.min(Integer.MAX_VALUE, deadline.timeRemaining(TimeUnit.MILLISECONDS));
        if (left <= 0) {
            throw tooLong(nothing, null);
        }
        em.unwrap(Session.class).doWork(connection -> {
            int usual = SqlErrors.busyTimeout(connection);
            if (usual < 0) {
                return;
            }
            SqlErrors.setBusyTimeout(connection, Math.min(left, usual));
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCompletion(int status) { // before the connection goes back to the pool
                    try {
                        SqlErrors.setBusyTimeout(connection, usual);
                    } catch (java.sql.SQLException e) {
                        throw new IllegalStateException("cannot reset the SQLite busy timeout", e);
                    }
                }
            });
        });
    }

    static UncodedException tooLong(String nothing, Throwable cause) {
        return new UncodedException("the database was busy for too long; nothing is " + nothing, cause);
    }

    /** The COMMIT, or a statement before it, gave up waiting: nothing is written. */
    static boolean gaveUp(Throwable e) {
        for (; e != null; e = e.getCause()) {
            if (e instanceof SQLiteException s && s.getResultCode() == SQLiteErrorCode.SQLITE_BUSY) {
                return true;
            }
        }
        return false;
    }
}
