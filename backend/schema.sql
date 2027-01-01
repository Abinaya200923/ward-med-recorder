-- schema.sql: run once with  python app.py --init
CREATE TABLE IF NOT EXISTS beds (
  id    TEXT PRIMARY KEY,          -- 'BED-07', same as BED_ID in the box
  ward  TEXT NOT NULL,             -- 'Ortho ward'
  label TEXT,                      -- 'Role-play patient A' (no real names)
  icon  TEXT,                      -- cartoon picture, one of PICTURES in app.py
  patient_code TEXT                -- 'P-014', checked against the wristband
);

CREATE TABLE IF NOT EXISTS recordings (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  bed_id      TEXT NOT NULL REFERENCES beds(id),
  created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  audio_path  TEXT,                -- set to NULL once the audio is deleted
  status      TEXT NOT NULL DEFAULT 'uploaded',
                                   -- uploaded -> processing -> draft -> approved, or error
  transcript  TEXT,
  error       TEXT,
  patient_code TEXT                -- the bed's code at the moment of recording
);

CREATE TABLE IF NOT EXISTS notes (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  recording_id  INTEGER NOT NULL UNIQUE REFERENCES recordings(id),
  draft_text    TEXT NOT NULL,     -- what the AI wrote
  final_text    TEXT,              -- what the nurse approved
  approved_by   TEXT,
  approved_at   TEXT,
  doctor_name   TEXT,              -- heard in the recording, or added by the nurse
  nurse_heard   TEXT               -- suggestion only; approved_by is who really approved
);

-- Starter beds, added only when there are no beds yet, so deleted ones don't come back
INSERT INTO beds (id, ward, label, icon, patient_code)
SELECT * FROM (VALUES
  ('BED-07', 'Ortho ward', 'Role-play patient A',   'cat',    'P-014'),
  ('BED-08', 'Ortho ward', 'Role-play patient B',   'bear',   'P-015'),
  ('PHONE',  'Ortho ward', 'Phone backup recorder', 'rabbit', NULL))
WHERE NOT EXISTS (SELECT 1 FROM beds);
