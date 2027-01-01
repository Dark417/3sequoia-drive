-- A new column goes here and in BookingStartup.ADDED_COLUMNS (older databases).
-- Same table, columns, constraints and index as 2python/booking_service (compared with sqlite_master in ReservationsTest).
-- The indexes on columns that P7 added are in BookingStartup: here an older database does not have the columns yet.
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
	pickup_location_id VARCHAR, 
	dropoff_location_id VARCHAR, 
	move_pending BOOLEAN DEFAULT 0 NOT NULL, 
	payment_method VARCHAR, 
	authorization_key VARCHAR, 
	host_id VARCHAR, 
	pickup_address VARCHAR, 
	expires_at DATETIME, 
	cancelled_by_host BOOLEAN DEFAULT 0 NOT NULL, 
	payment_pending BOOLEAN DEFAULT 0 NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (confirmation_code)
);

CREATE TABLE IF NOT EXISTS reservation_line_items (
	reservation_id VARCHAR NOT NULL, 
	position INTEGER NOT NULL, 
	kind VARCHAR NOT NULL, 
	option_code VARCHAR, 
	quantity INTEGER NOT NULL, 
	amount_cents INTEGER NOT NULL, 
	PRIMARY KEY (reservation_id, position), 
	FOREIGN KEY(reservation_id) REFERENCES reservations (id)
);

CREATE INDEX IF NOT EXISTS ix_reservations_customer_id ON reservations (customer_id);
-- The no-show job's query.
CREATE INDEX IF NOT EXISTS ix_reservations_status_pickup_at ON reservations (status, pickup_at);

-- P10: reviews (2python models.Review). One per side of a reservation: the unique constraint decides between two at once.
CREATE TABLE IF NOT EXISTS reviews (
	id INTEGER NOT NULL, 
	reservation_id VARCHAR NOT NULL, 
	author_role VARCHAR NOT NULL, 
	author_id VARCHAR NOT NULL, 
	stars INTEGER NOT NULL, 
	text VARCHAR, 
	created_at DATETIME NOT NULL, 
	hidden BOOLEAN DEFAULT 0 NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (reservation_id, author_role), 
	FOREIGN KEY(reservation_id) REFERENCES reservations (id)
);

CREATE INDEX IF NOT EXISTS ix_reviews_reservation_id ON reviews (reservation_id);
