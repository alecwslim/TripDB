CREATE TABLE IF NOT EXISTS destinations (
 destination_id INT AUTO_INCREMENT PRIMARY KEY,
 geonames_id INT NOT NULL UNIQUE,
 name VARCHAR(200) NOT NULL,
 region VARCHAR(100) NOT NULL,
 country_code CHAR(2) NOT NULL,
 latitude DECIMAL(9,6) NOT NULL,
 longitude DECIMAL(9,6) NOT NULL,
 population BIGINT UNSIGNED NOT NULL DEFAULT 0,
 timezone VARCHAR(64) NOT NULL,
 attraction_load_status VARCHAR(12) NOT NULL DEFAULT 'not_loaded' CHECK (attraction_load_status IN ('not_loaded','loading','complete','partial','failed')),
 weather_load_status VARCHAR(12) NOT NULL DEFAULT 'not_loaded' CHECK (weather_load_status IN ('not_loaded','loading','complete','partial','failed')),
 attractions_loaded_at DATETIME NULL,
 weather_loaded_at DATETIME NULL,
 INDEX idx_destinations_country_name (country_code, name),
 CHECK (latitude BETWEEN -90 AND 90),
 CHECK (longitude BETWEEN -180 AND 180)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS attractions (
 attraction_id BIGINT AUTO_INCREMENT PRIMARY KEY,
 source_place_id VARCHAR(2048) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE,
 name VARCHAR(255) NOT NULL,
 latitude DECIMAL(9,6) NOT NULL,
 longitude DECIMAL(9,6) NOT NULL,
 address VARCHAR(500) NULL,
 environment VARCHAR(10) NOT NULL DEFAULT 'unknown' CHECK (environment IN ('indoor','outdoor','unknown')),
 estimated_visit_minutes INT NOT NULL,
 CHECK (estimated_visit_minutes > 0)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS contains (
 destination_id INT NOT NULL,
 attraction_id BIGINT NOT NULL,
 distance_km DECIMAL(8,3) NOT NULL,
 PRIMARY KEY (destination_id, attraction_id),
 FOREIGN KEY (destination_id) REFERENCES destinations(destination_id),
 FOREIGN KEY (attraction_id) REFERENCES attractions(attraction_id),
 CHECK (distance_km >= 0)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS categories (
 category_id INT AUTO_INCREMENT PRIMARY KEY,
 category_name VARCHAR(80) NOT NULL UNIQUE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS classified_as (
 attraction_id BIGINT NOT NULL,
 category_id INT NOT NULL,
 PRIMARY KEY (attraction_id, category_id),
 FOREIGN KEY (attraction_id) REFERENCES attractions(attraction_id),
 FOREIGN KEY (category_id) REFERENCES categories(category_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS weather_daily (
 destination_id INT NOT NULL,
 observation_date DATE NOT NULL,
 temp_max_c DECIMAL(5,2) NULL,
 temp_min_c DECIMAL(5,2) NULL,
 precipitation_mm DECIMAL(7,2) NULL,
 sunshine_seconds INT NULL,
 PRIMARY KEY (destination_id, observation_date),
 FOREIGN KEY (destination_id) REFERENCES destinations(destination_id),
 CHECK (precipitation_mm IS NULL OR precipitation_mm >= 0),
 CHECK (sunshine_seconds IS NULL OR sunshine_seconds BETWEEN 0 AND 86400)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS trips (
 trip_id BIGINT AUTO_INCREMENT PRIMARY KEY,
 destination_id INT NOT NULL,
 start_date DATE NOT NULL,
 end_date DATE NOT NULL,
 max_activities_per_day INT NOT NULL,
 preferred_temp_min_c DECIMAL(5,2) NULL,
 preferred_temp_max_c DECIMAL(5,2) NULL,
 max_avg_precipitation_mm DECIMAL(7,2) NULL,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY (destination_id) REFERENCES destinations(destination_id),
 CHECK (DATEDIFF(end_date,start_date) BETWEEN 0 AND 6),
 CHECK (max_activities_per_day BETWEEN 1 AND 8),
 CHECK (preferred_temp_min_c IS NULL OR preferred_temp_max_c IS NULL OR preferred_temp_min_c <= preferred_temp_max_c)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS prefers (
 trip_id BIGINT NOT NULL,
 category_id INT NOT NULL,
 PRIMARY KEY (trip_id, category_id),
 FOREIGN KEY (trip_id) REFERENCES trips(trip_id) ON DELETE CASCADE,
 FOREIGN KEY (category_id) REFERENCES categories(category_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS itinerary_items (
 item_id BIGINT AUTO_INCREMENT PRIMARY KEY,
 trip_id BIGINT NOT NULL,
 attraction_id BIGINT NOT NULL,
 day_number INT NOT NULL,
 position INT NOT NULL,
 role VARCHAR(10) NOT NULL DEFAULT 'primary' CHECK (role IN ('primary','backup')),
 estimated_visit_minutes INT NOT NULL,
 selection_reason VARCHAR(500) NOT NULL,
 UNIQUE (trip_id, day_number, position),
 FOREIGN KEY (trip_id) REFERENCES trips(trip_id) ON DELETE CASCADE,
 FOREIGN KEY (attraction_id) REFERENCES attractions(attraction_id),
 CHECK (day_number BETWEEN 1 AND 7),
 CHECK (position > 0),
 CHECK (estimated_visit_minutes > 0)
) ENGINE=InnoDB;
