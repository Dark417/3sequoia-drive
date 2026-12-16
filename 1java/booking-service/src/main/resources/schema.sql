-- A new column goes here and in BookingStartup.ADDED_COLUMNS (older databases).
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
	picked_up_at DATETIME, 
	returned_at DATETIME, 
	odometer_out INTEGER, 
	odometer_in INTEGER, 
	fuel_out INTEGER, 
	fuel_in INTEGER, 
	late_fee_cents INTEGER, 
	final_total_cents INTEGER, 
	hold_key VARCHAR, 
	booked_class VARCHAR, 
	PRIMARY KEY (id), 
	UNIQUE (confirmation_code)
);

CREATE INDEX IF NOT EXISTS ix_reservations_customer_id ON reservations (customer_id);
-- The no-show job's query.
CREATE INDEX IF NOT EXISTS ix_reservations_status_pickup_at ON reservations (status, pickup_at);
