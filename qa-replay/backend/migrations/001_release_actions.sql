-- Migration 001: additive only. Application upgrade() applies the same ORM DDL transactionally.
PRAGMA foreign_keys=ON;
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS releases (
	id INTEGER NOT NULL,
	name VARCHAR NOT NULL,
	target VARCHAR NOT NULL,
	parent_id INTEGER,
	created_at VARCHAR NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(parent_id) REFERENCES releases (id)
)

;

CREATE TABLE IF NOT EXISTS release_plans (
	id INTEGER NOT NULL,
	release_id INTEGER NOT NULL,
	revision_ids VARCHAR NOT NULL,
	frozen_at VARCHAR NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (release_id),
	FOREIGN KEY(release_id) REFERENCES releases (id)
)

;

CREATE TABLE IF NOT EXISTS release_batches (
	id INTEGER NOT NULL,
	plan_id INTEGER NOT NULL,
	started_at VARCHAR NOT NULL,
	finished_at VARCHAR,
	verdict VARCHAR NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(plan_id) REFERENCES release_plans (id)
)

;

CREATE TABLE IF NOT EXISTS release_reviews (
	id INTEGER NOT NULL,
	release_id INTEGER NOT NULL,
	plan_id INTEGER NOT NULL,
	batch_id INTEGER NOT NULL,
	decision VARCHAR NOT NULL,
	reviewer VARCHAR NOT NULL,
	decided_at VARCHAR NOT NULL,
	reason VARCHAR NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(release_id) REFERENCES releases (id),
	FOREIGN KEY(plan_id) REFERENCES release_plans (id),
	FOREIGN KEY(batch_id) REFERENCES release_batches (id)
)

;

CREATE TABLE IF NOT EXISTS action_tickets (
	id INTEGER NOT NULL,
	original_run_id INTEGER NOT NULL,
	release_id INTEGER NOT NULL,
	title VARCHAR NOT NULL,
	assignee VARCHAR NOT NULL,
	due_date VARCHAR NOT NULL,
	priority VARCHAR NOT NULL,
	correction VARCHAR NOT NULL,
	reference VARCHAR NOT NULL,
	status VARCHAR NOT NULL,
	created_at VARCHAR NOT NULL,
	updated_at VARCHAR NOT NULL,
	closed_run_id INTEGER,
	PRIMARY KEY (id),
	UNIQUE (original_run_id),
	FOREIGN KEY(original_run_id) REFERENCES runs (id),
	FOREIGN KEY(release_id) REFERENCES releases (id),
	FOREIGN KEY(closed_run_id) REFERENCES runs (id)
)

;

CREATE TABLE IF NOT EXISTS release_run_members (
	id INTEGER NOT NULL,
	batch_id INTEGER NOT NULL,
	revision_id INTEGER NOT NULL,
	run_id INTEGER NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (batch_id, revision_id),
	FOREIGN KEY(batch_id) REFERENCES release_batches (id),
	FOREIGN KEY(revision_id) REFERENCES revisions (id),
	UNIQUE (run_id),
	FOREIGN KEY(run_id) REFERENCES runs (id)
)

;

CREATE TABLE IF NOT EXISTS action_events (
	id INTEGER NOT NULL,
	ticket_id INTEGER NOT NULL,
	actor VARCHAR NOT NULL,
	occurred_at VARCHAR NOT NULL,
	changes VARCHAR NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(ticket_id) REFERENCES action_tickets (id)
)

;

CREATE TABLE IF NOT EXISTS action_retests (
	id INTEGER NOT NULL,
	ticket_id INTEGER NOT NULL,
	run_id INTEGER NOT NULL,
	actor VARCHAR NOT NULL,
	created_at VARCHAR NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(ticket_id) REFERENCES action_tickets (id),
	UNIQUE (run_id),
	FOREIGN KEY(run_id) REFERENCES runs (id)
)

;
INSERT OR IGNORE INTO schema_migrations VALUES (1, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
COMMIT;
