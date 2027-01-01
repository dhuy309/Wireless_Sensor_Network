-- ============================================================================
-- WSN Zigbee Multi-hop Temperature Monitoring System (ESP32-C6 / ESP32-H2)
-- MySQL 8.0 Schema — Khớp 100% với server/app/models.py (Idempotent DDL)
-- ============================================================================

CREATE DATABASE IF NOT EXISTS wsn_zigbee
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE wsn_zigbee;

SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS commands (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	type VARCHAR(24) NOT NULL, 
	node_id INTEGER, 
	params JSON, 
	status VARCHAR(10) NOT NULL, 
	detail VARCHAR(255) NOT NULL, 
	created_by VARCHAR(64), 
	created_at DATETIME(3) NOT NULL, 
	sent_at DATETIME(3), 
	acked_at DATETIME(3), 
	PRIMARY KEY (id), 
	INDEX ix_commands_status (status, id)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS events (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	ts DATETIME(3) NOT NULL, 
	type VARCHAR(32) NOT NULL, 
	node_id INTEGER, 
	detail VARCHAR(255) NOT NULL, 
	source VARCHAR(16) NOT NULL, 
	PRIMARY KEY (id), 
	INDEX ix_events_node_ts (node_id, ts), 
	INDEX ix_events_ts (ts)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS firmware_images (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	version VARCHAR(32) NOT NULL, 
	filename VARCHAR(128) NOT NULL, 
	size_bytes BIGINT NOT NULL, 
	crc32 BIGINT NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	notes VARCHAR(255) NOT NULL, 
	uploaded_by VARCHAR(64), 
	uploaded_at DATETIME(3) NOT NULL, 
	data LONGBLOB, 
	PRIMARY KEY (id), 
	INDEX ix_firmware_version (version)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS gateways (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	gw_id VARCHAR(64) NOT NULL, 
	last_seen_at DATETIME(3), 
	uptime_s BIGINT, 
	wifi_rssi SMALLINT, 
	pan_id INTEGER, 
	channel SMALLINT, 
	permit_join_s INTEGER, 
	nodes_known INTEGER, 
	gw_epoch_ok BOOL NOT NULL, 
	created_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (gw_id)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS nodes (
	node_id INTEGER NOT NULL, 
	ieee VARCHAR(32), 
	short_addr INTEGER, 
	`role` VARCHAR(16) NOT NULL, 
	parent_short INTEGER, 
	parent_node_id INTEGER, 
	hops SMALLINT, 
	lqi SMALLINT, 
	rssi SMALLINT, 
	online BOOL NOT NULL, 
	last_seen_at DATETIME(3), 
	gw_last_seen_ms BIGINT, 
	offline_since DATETIME(3), 
	period_s INTEGER, 
	report_period_s INTEGER, 
	sample_period_s INTEGER, 
	alert_high_c FLOAT, 
	alert_low_c FLOAT, 
	fw VARCHAR(32), 
	last_temp_c FLOAT, 
	last_flags INTEGER, 
	last_reading_id BIGINT, 
	last_reading_at DATETIME(3), 
	created_at DATETIME(3) NOT NULL, 
	updated_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (node_id)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS pings (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	ts DATETIME(3) NOT NULL, 
	node_id INTEGER NOT NULL, 
	token BIGINT, 
	rtt_ms FLOAT, 
	aps_ack_ms FLOAT, 
	hops SMALLINT, 
	ok BOOL NOT NULL, 
	PRIMARY KEY (id), 
	INDEX ix_pings_node_ts (node_id, ts), 
	INDEX ix_pings_ts (ts)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS thresholds (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	node_id INTEGER, 
	high_c FLOAT NOT NULL, 
	low_c FLOAT NOT NULL, 
	updated_at DATETIME(3) NOT NULL, 
	updated_by VARCHAR(64), 
	PRIMARY KEY (id), 
	UNIQUE (node_id)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS users (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	username VARCHAR(64) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	`role` VARCHAR(10) NOT NULL, 
	active BOOL NOT NULL, 
	created_at DATETIME(3) NOT NULL, 
	last_login_at DATETIME(3), 
	PRIMARY KEY (id), 
	UNIQUE (username)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS alerts (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	node_id INTEGER NOT NULL, 
	type VARCHAR(24) NOT NULL, 
	severity VARCHAR(12) NOT NULL, 
	state VARCHAR(8) NOT NULL, 
	message VARCHAR(255) NOT NULL, 
	value FLOAT, 
	threshold FLOAT, 
	opened_at DATETIME(3) NOT NULL, 
	closed_at DATETIME(3), 
	acked BOOL NOT NULL, 
	acked_by VARCHAR(64), 
	acked_at DATETIME(3), 
	PRIMARY KEY (id), 
	FOREIGN KEY(node_id) REFERENCES nodes (node_id) ON DELETE CASCADE, 
	INDEX ix_alerts_node_type_state (node_id, type, state), 
	INDEX ix_alerts_state_id (state, id DESC)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ota_jobs (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	image_id INTEGER NOT NULL, 
	node_id INTEGER NOT NULL, 
	command_id BIGINT, 
	state VARCHAR(16) NOT NULL, 
	progress_bytes BIGINT NOT NULL, 
	total_bytes BIGINT NOT NULL, 
	detail VARCHAR(255) NOT NULL, 
	created_at DATETIME(3) NOT NULL, 
	updated_at DATETIME(3) NOT NULL, 
	finished_at DATETIME(3), 
	PRIMARY KEY (id), 
	FOREIGN KEY(image_id) REFERENCES firmware_images (id) ON DELETE RESTRICT, 
	FOREIGN KEY(node_id) REFERENCES nodes (node_id) ON DELETE CASCADE, 
	INDEX ix_ota_jobs_node_state (node_id, state), 
	INDEX ix_ota_jobs_state_id (state, id DESC)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS readings (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	node_id INTEGER NOT NULL, 
	boot_id BIGINT NOT NULL, 
	seq BIGINT NOT NULL, 
	gw_rx_at DATETIME(3) NOT NULL, 
	node_uptime_ms BIGINT, 
	temp_c FLOAT, 
	flags INTEGER NOT NULL, 
	retry SMALLINT, 
	period_s INTEGER, 
	hops SMALLINT, 
	parent_short INTEGER, 
	rssi SMALLINT, 
	lqi SMALLINT, 
	created_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_readings_node_boot_seq UNIQUE (node_id, boot_id, seq), 
	FOREIGN KEY(node_id) REFERENCES nodes (node_id) ON DELETE CASCADE, 
	INDEX ix_readings_node_id_id (node_id, id DESC), 
	INDEX ix_readings_node_rx (node_id, gw_rx_at), 
	INDEX ix_readings_rx (gw_rx_at)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;
