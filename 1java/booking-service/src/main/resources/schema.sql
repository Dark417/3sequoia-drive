-- Same table, columns, constraints and index as 2python/booking_service (compared with sqlite_master in ReservationsTest).
CREATE TABLE IF NOT EXISTS reservations (
	id VARCHAR NOT NULL, 
	confirmation_code VARCHAR NOT NULL, 
	vehicle_id VARCHAR NOT NULL, 
	customer_id VARCHAR NOT NULL, 
	pickup_at DATETIME NOT NULL, 
	return_at DATETIME NOT NULL, 
	status VARCHAR NOT NULL, 
	days INTEGER NOT NULL, 
	daily_rate_cents INTEGER NOT NULL, 
	subtotal_cents INTEGER NOT NULL, 
	tax_cents INTEGER NOT NULL, 
	total_cents INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (confirmation_code)
);

CREATE INDEX IF NOT EXISTS ix_reservations_customer_id ON reservations (customer_id);
