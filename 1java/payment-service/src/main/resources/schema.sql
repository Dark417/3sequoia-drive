-- Same table, columns, constraints and indexes as 2python/payment_service (compared with sqlite_master in LedgerTest).
CREATE TABLE IF NOT EXISTS ledger_entries (
	id INTEGER NOT NULL, 
	entry_key VARCHAR NOT NULL, 
	reservation_id VARCHAR NOT NULL, 
	kind VARCHAR NOT NULL, 
	amount_cents INTEGER NOT NULL, 
	authorization_key VARCHAR, 
	created_at DATETIME NOT NULL, 
	host_id VARCHAR, 
	PRIMARY KEY (id), 
	UNIQUE (entry_key)
);

CREATE INDEX IF NOT EXISTS ix_ledger_entries_reservation_id ON ledger_entries (reservation_id);

CREATE UNIQUE INDEX IF NOT EXISTS ux_ledger_entries_end ON ledger_entries (authorization_key) WHERE kind IN ('CAPTURE', 'VOID');

-- P10: ix_ledger_entries_host_id is made by PaymentStartup, after it has added host_id to a ledger from P7 to P9.
