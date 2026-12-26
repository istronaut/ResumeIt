PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS user_profile (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  profile_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS data_sources (
  source_id TEXT PRIMARY KEY,
  source_type TEXT NOT NULL CHECK (source_type IN ('github', 'local_directory')),
  label TEXT NOT NULL,
  config_json TEXT NOT NULL,
  read_only_enforced INTEGER NOT NULL DEFAULT 1,
  last_verified_at TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS company_research_cache (
  research_id TEXT PRIMARY KEY,
  company_key TEXT NOT NULL,
  role_family TEXT NOT NULL,
  grounding_status TEXT NOT NULL,
  dossier_json TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_research_lookup ON company_research_cache(company_key, role_family);

CREATE TABLE IF NOT EXISTS jd_sessions (
  jd_id TEXT PRIMARY KEY,
  research_id TEXT REFERENCES company_research_cache(research_id) ON DELETE SET NULL,
  input_mode TEXT NOT NULL,
  source_url TEXT,
  source_filename TEXT,
  company_name TEXT,
  role_title TEXT,
  raw_text TEXT NOT NULL,
  raw_text_hash TEXT NOT NULL,
  parsed_jd_json TEXT NOT NULL,
  requirements_spec_json TEXT,
  requirements_md TEXT,
  user_edited_requirements INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
  project_id TEXT PRIMARY KEY,
  source_id TEXT REFERENCES data_sources(source_id) ON DELETE SET NULL,
  name TEXT NOT NULL,
  display_locator TEXT NOT NULL UNIQUE,
  source_type TEXT NOT NULL CHECK (source_type IN ('github', 'local', 'manual')),
  source_json TEXT NOT NULL,
  fingerprint_hash TEXT NOT NULL,
  fingerprint_json TEXT NOT NULL,
  index_status TEXT NOT NULL,
  primary_language TEXT,
  domains_json TEXT NOT NULL DEFAULT '[]',
  tech_stack_json TEXT NOT NULL DEFAULT '[]',
  stage1_readme_json TEXT,
  stage2_verification_json TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_claims (
  claim_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
  claim_text TEXT NOT NULL,
  claim_kind TEXT NOT NULL,
  origin TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('verified', 'partially_verified', 'unverified', 'contradicted')),
  evidence_json TEXT NOT NULL DEFAULT '[]',
  notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_claims_project ON project_claims(project_id);

CREATE TABLE IF NOT EXISTS project_bullets (
  bullet_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
  text TEXT NOT NULL,
  domain_tags_json TEXT NOT NULL,
  metrics_json TEXT NOT NULL DEFAULT '[]',
  tech_keywords_json TEXT NOT NULL DEFAULT '[]',
  evidence_claim_ids_json TEXT NOT NULL DEFAULT '[]',
  verification_tier TEXT NOT NULL,
  pinned INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bullets_project ON project_bullets(project_id);

CREATE VIRTUAL TABLE IF NOT EXISTS projects_fts USING fts5(
  project_id UNINDEXED,
  name,
  display_locator,
  domains_text,
  tech_text,
  bullets_text
);

CREATE TABLE IF NOT EXISTS latex_templates (
  template_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  filename TEXT NOT NULL,
  origin TEXT NOT NULL CHECK (origin IN ('builtin', 'uploaded')),
  is_default INTEGER NOT NULL DEFAULT 0,
  engine TEXT NOT NULL CHECK (engine IN ('pdflatex', 'xelatex', 'lualatex')),
  render_mode TEXT NOT NULL CHECK (render_mode IN ('jinja_structured', 'llm_slot_mapped')),
  manifest_json TEXT NOT NULL,
  file_path TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resumes (
  resume_id TEXT PRIMARY KEY,
  jd_id TEXT REFERENCES jd_sessions(jd_id) ON DELETE SET NULL,
  title TEXT NOT NULL,
  company_name TEXT,
  role_title TEXT,
  current_version_id TEXT,
  version_counter_major INTEGER NOT NULL DEFAULT 1,
  version_counter_minor INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resume_versions (
  version_id TEXT PRIMARY KEY,
  resume_id TEXT NOT NULL REFERENCES resumes(resume_id) ON DELETE CASCADE,
  parent_version_id TEXT,
  template_id TEXT NOT NULL REFERENCES latex_templates(template_id),
  version_label TEXT NOT NULL,
  origin TEXT NOT NULL,
  latex_source TEXT NOT NULL,
  latex_dirty_manual_edit INTEGER NOT NULL DEFAULT 0,
  selection_snapshot_json TEXT NOT NULL,
  jd_snapshot_json TEXT NOT NULL,
  compilation_json TEXT,
  pdf_path TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_versions_resume ON resume_versions(resume_id, created_at DESC);

CREATE TABLE IF NOT EXISTS agent_messages (
  message_id TEXT PRIMARY KEY,
  resume_id TEXT NOT NULL REFERENCES resumes(resume_id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
  content TEXT NOT NULL,
  tool_trace_json TEXT NOT NULL DEFAULT '[]',
  proposal_id TEXT UNIQUE,
  proposal_status TEXT,
  proposal_json TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_resume ON agent_messages(resume_id, created_at ASC);

CREATE TABLE IF NOT EXISTS background_jobs (
  job_id TEXT PRIMARY KEY,
  job_type TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed')),
  stage TEXT,
  progress_pct INTEGER NOT NULL DEFAULT 0,
  detail TEXT,
  result_ref_json TEXT,
  error_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
