package com.sequoiadrive.payment;

import jakarta.persistence.Column;
import jakarta.persistence.Convert;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;

/** One step of a simulated payment. Rows are only ever added, by {@link Ledger}. */
@Entity
@Table(name = "ledger_entries")
public class LedgerEntry {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id; // the order they were written
    @Column(name = "entry_key")
    private String key; // KEY is an SQL keyword
    private String reservationId;
    private String kind; // AUTHORIZE, CAPTURE, CHARGE, VOID, and from P10 HOST_EARNING and PLATFORM_FEE
    private Integer amountCents;
    private String authorizationKey; // what a CAPTURE, CHARGE or VOID is about; null on AUTHORIZE, and on a CHARGE without one
    @Convert(converter = UtcDateTimeText.class)
    private Instant createdAt;
    private String hostId; // P10: on HOST_EARNING and PLATFORM_FEE rows only

    protected LedgerEntry() {}

    LedgerEntry(String key, String reservationId, String kind, int amountCents, String authorizationKey, Instant createdAt, String hostId) {
        this(key, reservationId, kind, amountCents, authorizationKey, createdAt);
        this.hostId = hostId;
    }

    LedgerEntry(String key, String reservationId, String kind, int amountCents, String authorizationKey, Instant createdAt) {
        this.key = key;
        this.reservationId = reservationId;
        this.kind = kind;
        this.amountCents = amountCents;
        this.authorizationKey = authorizationKey;
        this.createdAt = createdAt;
    }

    public Long getId() { return id; }
    public String getKey() { return key; }
    public String getReservationId() { return reservationId; }
    public String getKind() { return kind; }
    public int getAmountCents() { return amountCents; }
    public String getAuthorizationKey() { return authorizationKey; }
    public Instant getCreatedAt() { return createdAt; }
    public String getHostId() { return hostId; }
}
