-- A new column goes here and in UserStartup.ADDED_COLUMNS (older databases).
-- Same table and constraints as 2python/user_service/models.py (compared with sqlite_master in UserFetchersTest).
CREATE TABLE IF NOT EXISTS users (
	id INTEGER NOT NULL, 
	email VARCHAR NOT NULL, 
	password_hash VARCHAR NOT NULL, 
	created_at DATETIME NOT NULL, 
	role VARCHAR DEFAULT 'CUSTOMER' NOT NULL, 
	full_name VARCHAR, 
	phone VARCHAR, 
	license_number VARCHAR, 
	license_expires_on DATE, 
	PRIMARY KEY (id), 
	UNIQUE (email)
);
