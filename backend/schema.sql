-- schema.sql: run once with  python app.py --init
CREATE TABLE IF NOT EXISTS beds (
  id    TEXT PRIMARY KEY,          -- 'BED-07', same as BED_ID in the box
  ward  TEXT NOT NULL,             -- 'Ortho ward'
  label TEXT                       -- 'Role-play patient A' (no real names)
);

CREATE TABLE IF NOT EXISTS recordings (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  bed_id      TEXT NOT NULL REFERENCES beds(id),
  created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  audio_path  TEXT,                -- set to NULL once the audio is deleted
  status      TEXT NOT NULL DEFAULT 'uploaded',
                                   -- uploaded -> processing -> draft -> approved, or error
  transcript  TEXT,
  error       TEXT
);

CREATE TABLE IF NOT EXISTS notes (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  recording_id  INTEGER NOT NULL UNIQUE REFERENCES recordings(id),
  draft_text    TEXT NOT NULL,     -- what the AI wrote
  final_text    TEXT,              -- what the nurse approved
  approved_by   TEXT,
  approved_at   TEXT
);

INSERT OR IGNORE INTO beds (id, ward, label) VALUES
  ('BED-07', 'Ortho ward', 'Role-play patient A'),
  ('BED-08', 'Ortho ward', 'Role-play patient B'),
  ('PHONE',  'Ortho ward', 'Phone backup recorder');
