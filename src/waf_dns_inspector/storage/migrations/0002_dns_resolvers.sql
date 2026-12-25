-- An empty resolver marks a result written before this version; the session's
-- dns_json then says which server was asked.
ALTER TABLE results ADD COLUMN resolver TEXT NOT NULL DEFAULT '';
ALTER TABLE results ADD COLUMN requested_server TEXT NOT NULL DEFAULT '';
ALTER TABLE results ADD COLUMN earlier_output TEXT NOT NULL DEFAULT '';

CREATE TABLE dns_presets (
    id                TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    name_key          TEXT NOT NULL UNIQUE,
    primary_server    TEXT NOT NULL,
    secondary_server  TEXT NOT NULL DEFAULT ''
);
