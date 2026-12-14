CREATE TABLE IF NOT EXISTS runs (
 id TEXT PRIMARY KEY, created INTEGER NOT NULL, state TEXT NOT NULL,
 source TEXT NOT NULL, digest TEXT NOT NULL, parent TEXT REFERENCES runs(id),
 revision INTEGER DEFAULT 0, attempts INTEGER DEFAULT 0, lease TEXT, expires INTEGER,
 result TEXT, error TEXT
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY,run_id TEXT REFERENCES runs(id),at INTEGER,actor TEXT,kind TEXT,detail TEXT
);
CREATE TABLE IF NOT EXISTS decisions (
 run_id TEXT REFERENCES runs(id),item TEXT,decision TEXT,note TEXT,actor TEXT,PRIMARY KEY(run_id,item)
);
CREATE INDEX IF NOT EXISTS event_run ON events(run_id,id);
CREATE INDEX IF NOT EXISTS pending ON runs(state,created);
