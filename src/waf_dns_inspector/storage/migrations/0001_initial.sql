CREATE TABLE profiles (
    id             TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    name_key       TEXT NOT NULL UNIQUE,
    domain_text    TEXT NOT NULL DEFAULT '',
    subnet_text    TEXT NOT NULL DEFAULT '',
    dns_json       TEXT NOT NULL,
    settings_json  TEXT NOT NULL,
    domain_count   INTEGER NOT NULL DEFAULT 0,
    subnet_count   INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE sessions (
    id             TEXT PRIMARY KEY,
    profile_id     TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    profile_name   TEXT NOT NULL,
    parent_id      TEXT,
    started_at     TEXT NOT NULL,
    ended_at       TEXT NOT NULL DEFAULT '',
    status         TEXT NOT NULL,
    domains_json   TEXT NOT NULL,
    subnets_json   TEXT NOT NULL,
    dns_json       TEXT NOT NULL,
    settings_json  TEXT NOT NULL,
    summary_json   TEXT NOT NULL
);
CREATE INDEX idx_sessions_profile ON sessions(profile_id, started_at DESC);

CREATE TABLE results (
    session_id     TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    position       INTEGER NOT NULL,
    original       TEXT NOT NULL,
    domain         TEXT NOT NULL,
    waf_status     TEXT NOT NULL,
    dns_status     TEXT NOT NULL,
    server_name    TEXT NOT NULL DEFAULT '',
    server_ip      TEXT NOT NULL DEFAULT '',
    ips_json       TEXT NOT NULL DEFAULT '[]',
    cname_json     TEXT NOT NULL DEFAULT '[]',
    command        TEXT NOT NULL DEFAULT '',
    stdout         TEXT NOT NULL DEFAULT '',
    stderr         TEXT NOT NULL DEFAULT '',
    exit_code      INTEGER,
    duration_ms    INTEGER NOT NULL DEFAULT 0,
    timestamp      TEXT NOT NULL DEFAULT '',
    retry_count    INTEGER NOT NULL DEFAULT 0,
    message        TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (session_id, position)
) WITHOUT ROWID;
