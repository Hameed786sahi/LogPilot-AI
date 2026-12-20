-- LogPilot AI schema (SQLite)
-- source distinguishes real Windows events ('live') from synthetic demo data ('demo').
-- Events are never mixed: every query filters by source.

CREATE TABLE IF NOT EXISTS system_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id   INTEGER NOT NULL,
    timestamp   TEXT    NOT NULL,               -- ISO-8601 UTC
    channel     TEXT    NOT NULL,
    provider    TEXT,
    event_id    INTEGER NOT NULL,
    level       INTEGER,                        -- 1=Critical 2=Error 3=Warning 4=Information 5=Verbose
    level_name  TEXT,
    message     TEXT,
    source      TEXT    NOT NULL DEFAULT 'live' CHECK (source IN ('live','demo')),
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (channel, record_id, source)
);

CREATE INDEX IF NOT EXISTS idx_events_ts        ON system_events(timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_events_event_id  ON system_events(event_id);
CREATE INDEX IF NOT EXISTS idx_events_level     ON system_events(level);
CREATE INDEX IF NOT EXISTS idx_events_channel   ON system_events(channel);
CREATE INDEX IF NOT EXISTS idx_events_source_ts ON system_events(source, timestamp DESC);

CREATE TABLE IF NOT EXISTS incidents (
    incident_id    TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    severity       TEXT,
    root_cause     TEXT,
    evidence       TEXT,                        -- JSON array of event references
    recommendation TEXT,                        -- JSON array of prioritized steps
    status         TEXT NOT NULL DEFAULT 'open', -- open | investigating | attempted | resolved | monitoring
    source         TEXT NOT NULL DEFAULT 'live' CHECK (source IN ('live','demo')),
    created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE IF NOT EXISTS ai_conversations (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id  TEXT NOT NULL,
    user_message     TEXT NOT NULL,
    agent_response   TEXT NOT NULL,
    related_incident TEXT,
    tools_used       TEXT,                      -- JSON array of tool names invoked
    timestamp        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX IF NOT EXISTS idx_conv_ts ON ai_conversations(timestamp DESC);