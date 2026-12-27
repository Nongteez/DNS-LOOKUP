-- Direct Access has its own profiles, inspections and assessments.
-- Evidence and logs are written once; an assessment is always a new row.

CREATE TABLE direct_profiles (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    name_key    TEXT NOT NULL UNIQUE,
    data_json   TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE direct_inspections (
    id             TEXT PRIMARY KEY,
    profile_id     TEXT NOT NULL REFERENCES direct_profiles(id) ON DELETE CASCADE,
    profile_name   TEXT NOT NULL,
    kind           TEXT NOT NULL,
    parent_id      TEXT NOT NULL DEFAULT '',  -- the inspection that a retest repeats
    started_at     TEXT NOT NULL,
    ended_at       TEXT NOT NULL DEFAULT '',
    status         TEXT NOT NULL,
    targets_json   TEXT NOT NULL,
    settings_json  TEXT NOT NULL,
    report_json    TEXT NOT NULL,
    meta_json      TEXT NOT NULL,
    done           INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_direct_profile ON direct_inspections(profile_id, started_at DESC);

CREATE TABLE direct_evidence (
    inspection_id  TEXT NOT NULL REFERENCES direct_inspections(id) ON DELETE CASCADE,
    app            INTEGER NOT NULL,
    stage          TEXT NOT NULL,
    origin         INTEGER NOT NULL,  -- -1 for the whole application
    data_json      TEXT NOT NULL,
    PRIMARY KEY (inspection_id, app, stage, origin)
) WITHOUT ROWID;

CREATE TABLE direct_logs (
    inspection_id  TEXT NOT NULL REFERENCES direct_inspections(id) ON DELETE CASCADE,
    app            INTEGER NOT NULL,
    stage          TEXT NOT NULL,
    origin         INTEGER NOT NULL,
    text           TEXT NOT NULL,
    PRIMARY KEY (inspection_id, app, stage, origin)
);

CREATE TABLE direct_assessments (
    number         INTEGER PRIMARY KEY AUTOINCREMENT,
    inspection_id  TEXT NOT NULL REFERENCES direct_inspections(id) ON DELETE CASCADE,
    app            INTEGER NOT NULL,
    origin         INTEGER NOT NULL,
    data_json      TEXT NOT NULL,
    created_at     TEXT NOT NULL
);
CREATE INDEX idx_direct_assessments ON direct_assessments(inspection_id, number);

CREATE TABLE direct_exports (
    number         INTEGER PRIMARY KEY AUTOINCREMENT,
    inspection_id  TEXT NOT NULL REFERENCES direct_inspections(id) ON DELETE CASCADE,
    data_json      TEXT NOT NULL,
    created_at     TEXT NOT NULL
);
