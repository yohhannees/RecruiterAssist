PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS job_descriptions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    company TEXT,
    raw_text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS requirements (
    id TEXT PRIMARY KEY,
    jd_id TEXT NOT NULL,
    text TEXT NOT NULL,
    type TEXT NOT NULL,
    importance TEXT NOT NULL,
    normalized_query TEXT NOT NULL,
    order_index INTEGER NOT NULL,
    details_json TEXT NOT NULL DEFAULT '[]',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (jd_id) REFERENCES job_descriptions(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_requirements_jd_order
ON requirements(jd_id, order_index);
