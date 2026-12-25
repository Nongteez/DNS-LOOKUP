-- DNS results and what an analysis says about them become separate data.
-- The WAF subnets of a profile become a saved configuration of the module
-- "internal_waf", and every stored WAF status becomes an analysis session.

CREATE TABLE analysis_configs (
    id           TEXT PRIMARY KEY,
    module_id    TEXT NOT NULL,
    profile_id   TEXT REFERENCES profiles(id) ON DELETE CASCADE,  -- NULL: for every profile
    name         TEXT NOT NULL,
    name_key     TEXT NOT NULL,
    values_json  TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE UNIQUE INDEX idx_configs_name
    ON analysis_configs(module_id, COALESCE(profile_id, ''), name_key);

CREATE TABLE analysis_sessions (
    id             TEXT PRIMARY KEY,
    inspection_id  TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    module_id      TEXT NOT NULL,
    config_id      TEXT NOT NULL,  -- may no longer exist; the snapshot is what counts
    config_name    TEXT NOT NULL,
    values_json    TEXT NOT NULL,
    counts_json    TEXT NOT NULL,
    created_at     TEXT NOT NULL
);
CREATE INDEX idx_analyses_inspection ON analysis_sessions(inspection_id, created_at DESC);

CREATE TABLE analysis_results (
    analysis_id   TEXT NOT NULL REFERENCES analysis_sessions(id) ON DELETE CASCADE,
    position      INTEGER NOT NULL,  -- of the row in `results`
    status        TEXT NOT NULL,
    matches_json  TEXT NOT NULL DEFAULT '[]',
    message       TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (analysis_id, position)
) WITHOUT ROWID;

INSERT INTO analysis_configs
SELECT lower(hex(randomblob(16))), 'internal_waf', id, 'Internal WAF subnets',
       'internal waf subnets', json_object('addresses', subnet_text), updated_at, updated_at
FROM profiles WHERE trim(subnet_text, ' ' || char(9, 10, 13)) <> '';

INSERT INTO analysis_sessions
SELECT lower(hex(randomblob(16))), s.id, 'internal_waf',
       COALESCE((SELECT c.id FROM analysis_configs c WHERE c.profile_id = s.profile_id), ''),
       'Internal WAF subnets',
       json_object('addresses', (
           SELECT group_concat(trim(json_extract(value, '$.network') || '  '
                                    || COALESCE(json_extract(value, '$.label'), '')), char(10))
           FROM json_each(s.subnets_json))),
       '{}',
       CASE s.ended_at WHEN '' THEN s.started_at ELSE s.ended_at END
FROM sessions s
WHERE CASE WHEN json_valid(s.subnets_json) THEN json_array_length(s.subnets_json) ELSE 0 END > 0;

INSERT INTO analysis_results
SELECT a.id, r.position,
       CASE WHEN r.waf_status IN ('matched', 'not_matched', 'mixed') THEN r.waf_status
            ELSE 'not_evaluated' END,
       CASE WHEN json_valid(r.ips_json) THEN (
           SELECT json_group_array(json_object(
               'value', json_extract(value, '$.ip'), 'rule', json_extract(value, '$.subnet'),
               'label', COALESCE(json_extract(value, '$.label'), ''), 'kind', 'ip'))
           FROM json_each(r.ips_json)) ELSE '[]' END,
       ''
FROM results r JOIN analysis_sessions a ON a.inspection_id = r.session_id;

UPDATE analysis_sessions SET counts_json = COALESCE((
    SELECT json_group_object(status, number)
    FROM (SELECT status, COUNT(*) AS number FROM analysis_results
          WHERE analysis_id = analysis_sessions.id GROUP BY status)), '{}');

UPDATE results SET ips_json = (
    SELECT json_group_array(json_extract(value, '$.ip')) FROM json_each(results.ips_json))
WHERE json_valid(ips_json);

UPDATE sessions SET summary_json = json_object(
    'total', COALESCE(json_extract(summary_json, '$.total'), 0),
    'resolved', COALESCE(json_extract(summary_json, '$.matched'), 0)
              + COALESCE(json_extract(summary_json, '$.not_matched'), 0)
              + COALESCE(json_extract(summary_json, '$.mixed'), 0)
              + COALESCE(json_extract(summary_json, '$.not_evaluated'), 0),
    'unresolved', COALESCE(json_extract(summary_json, '$.unresolved'), 0),
    'error', COALESCE(json_extract(summary_json, '$.error'), 0),
    'cancelled', COALESCE(json_extract(summary_json, '$.cancelled'), 0))
WHERE json_valid(summary_json);

ALTER TABLE results DROP COLUMN waf_status;
ALTER TABLE sessions DROP COLUMN subnets_json;
ALTER TABLE profiles DROP COLUMN subnet_text;
ALTER TABLE profiles DROP COLUMN subnet_count;
