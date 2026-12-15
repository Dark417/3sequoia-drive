-- Same tables, columns, constraints and index as 2python/fleet_service (compared with sqlite_master in SchemaTest).
CREATE TABLE IF NOT EXISTS locations (
	id INTEGER NOT NULL, 
	code VARCHAR NOT NULL, 
	name VARCHAR NOT NULL, 
	city VARCHAR NOT NULL, 
	state VARCHAR NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);

CREATE TABLE IF NOT EXISTS vehicles (
	id INTEGER NOT NULL, 
	make VARCHAR NOT NULL, 
	model VARCHAR NOT NULL, 
	year INTEGER NOT NULL, 
	vehicle_class VARCHAR NOT NULL, 
	seats INTEGER NOT NULL, 
	transmission VARCHAR NOT NULL, 
	daily_rate_cents INTEGER NOT NULL, 
	location_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(location_id) REFERENCES locations (id)
);

CREATE TABLE IF NOT EXISTS vehicle_holds (
	id INTEGER NOT NULL, 
	vehicle_id INTEGER NOT NULL, 
	start_at DATETIME NOT NULL, 
	end_at DATETIME NOT NULL, 
	reservation_id VARCHAR NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id), 
	UNIQUE (reservation_id)
);

CREATE INDEX IF NOT EXISTS ix_vehicle_holds_vehicle_id ON vehicle_holds (vehicle_id);
