export interface JobProgressEvent {
  event: 'started' | 'progress' | 'warning' | 'done' | 'failed';
  job_id: string;
  job_type: string;
  stage?: string | null;
  progress_pct: number;
  current_item?: string | null;
  detail?: string | null;
  result_ref?: Record<string, unknown> | null;
  error?: string | null;
  timestamp: string;
}

export interface GitHubSourceConfig {
  connected: boolean;
  auth_mode: 'fine_grained_pat' | 'classic_pat' | 'gh_cli' | 'none';
  username?: string | null;
  token_configured: boolean;
  token_last4?: string | null;
  verified_scopes: string[];
  write_access_detected: boolean;
  read_only_warning?: string | null;
  include_private: boolean;
  include_forks: boolean;
  last_verified_at?: string | null;
}

export interface LocalDirectoryEntry {
  id: string;
  label: string;
  path: string;
  canonical_path: string;
  discovery_mode: 'single_repo' | 'parent_directory_repos';
  read_only_enforced: boolean;
  ignore_globs: string[];
  discovered_repo_count: number;
  last_scanned_at?: string | null;
}

export interface DataSourcesConfig {
  github: GitHubSourceConfig;
  local_directories: LocalDirectoryEntry[];
}

export interface ContactInfo {
  full_name: string;
  location: string;
  email: string;
  phone: string;
  linkedin: string;
  github: string;
  portfolio?: string | null;
  leetcode?: string | null;
  other_links: { label: string; url: string }[];
}

export interface EducationItem {
  id: string;
  institution: string;
  degree: string;
  location: string;
  gpa?: string | null;
  start_date: string;
  end_date: string;
  highlights: string[];
}

export interface WorkExperienceItem {
  id: string;
  company: string;
  role: string;
  location: string;
  start_date: string;
  end_date: string;
  bullets: string[];
  domain_tags: string[];
}

export interface AchievementItem {
  id: string;
  category: 'scholastic' | 'non_scholastic' | 'co_curricular' | 'hackathon';
  title: string;
  organization: string;
  date: string;
  description: string;
  domain_tags: string[];
  url?: string | null;
}

export interface CredentialItem {
  id: string;
  type: 'patent' | 'research_paper' | 'certification' | 'other';
  title: string;
  issuer_or_venue: string;
  date: string;
  description: string;
  domain_tags: string[];
  reference_url?: string | null;
}

export interface SkillsGroup {
  languages: string[];
  frameworks: string[];
  databases: string[];
  cloud: string[];
  devops: string[];
  ai_ml: string[];
  game_graphics: string[];
  tools: string[];
  infrastructure?: string[];
  other?: string[];
}

export interface UserProfile {
  contact: ContactInfo;
  education: EducationItem[];
  work_experience: WorkExperienceItem[];
  achievements: AchievementItem[];
  credentials: CredentialItem[];
  skills: SkillsGroup;
  updated_at?: string;
}

export interface LatexTemplateManifest {
  template_id: string;
  name: string;
  filename: string;
  origin: 'builtin' | 'uploaded';
  is_default: boolean;
  engine: 'pdflatex' | 'xelatex' | 'lualatex';
  render_mode: 'jinja_structured' | 'llm_slot_mapped';
  required_packages: string[];
  supported_sections: string[];
}

export interface ParsedJD {
  jd_id: string;
  input_mode: string;
  source_url?: string | null;
  source_filename?: string | null;
  raw_text: string;
  company_name: string;
  company_domain?: string | null;
  role_title: string;
  seniority: string;
  location?: string | null;
  summary?: string;
  key_takeaways?: string[];
  target_domains: string[];
  required_skills: string[];
  preferred_skills: string[];
  emphasized_metrics: string[];
  responsibilities?: string[];
  extracted_tags: string[];
  parse_warnings: string[];
  parsed_at: string;
}

export interface VerifiedClaim {
  claim_id: string;
  claim_text: string;
  source_id: string;
  source_display: string;
  source_url: string;
  exact_quote: string;
  quote_verified: boolean;
  confidence: 'high' | 'medium' | 'low';
}

export interface CompanyResearchDossier {
  research_id: string;
  jd_id: string;
  company_name: string;
  company_domain?: string | null;
  grounding_status: 'verified' | 'partially_verified' | 'insufficient_verified_data';
  search_provider_used: string;
  what_they_prefer: VerifiedClaim[];
  why_they_prefer_it: VerifiedClaim[];
  profiles_that_succeed: VerifiedClaim[];
  omitted_unverified_claims_count: number;
  notes?: string | null;
  generated_at: string;
}

export interface RequirementsSpec {
  jd_id: string;
  target_header: string;
  criteria_count: number;
  user_edited: boolean;
  rendered_markdown: string;
  updated_at: string;
}

export interface JDSessionResponse {
  parsed_jd: ParsedJD;
  research_dossier: CompanyResearchDossier | null;
  requirements_spec: RequirementsSpec | null;
}

export interface CodeEvidenceRef {
  path: string;
  start_line: number;
  end_line: number;
  symbol?: string | null;
  snippet: string;
}

export interface ClaimLedgerEntry {
  claim_id: string;
  claim_text: string;
  claim_kind: string;
  status: 'verified' | 'partially_verified' | 'unverified' | 'contradicted';
  evidence: CodeEvidenceRef[];
  notes: string;
}

export interface ProjectBullet {
  bullet_id: string;
  domain_tags: string[];
  text: string;
  metrics_mentioned: string[];
  verification_tier: string;
  pinned: boolean;
}

export interface ManualProjectInput {
  name: string;
  display_locator?: string;
  repo_url?: string;
  summary?: string;
  tech_stack: string[];
  domains: string[];
  bullets: { text: string; domain_tags: string[] }[];
}

export interface ProjectIndexRecord {
  project_id: string;
  name: string;
  display_locator: string;
  source?: {
    type: 'github' | 'local' | 'manual';
    repo_url?: string | null;
  };
  index_status: 'discovered' | 'readme_scanned' | 'code_verified' | 'manual' | 'stale' | 'error';
  primary_language?: string | null;
  tech_stack: string[];
  domains: string[];
  stage1_readme?: {
    has_readme: boolean;
    summary: string;
    manifests_found: string[];
  } | null;
  stage2_verification?: {
    performed: boolean;
    verification_method: string;
    files_inspected: { path: string; bytes_read: number; reason: string }[];
    claims_ledger: ClaimLedgerEntry[];
  } | null;
  stage3_bullets: ProjectBullet[];
  updated_at: string;
}

export interface CompilationLogError {
  line?: number | null;
  message: string;
  context?: string;
}

export interface CompilationResult {
  status: 'success' | 'error' | 'timeout';
  engine_used: string;
  duration_ms: number;
  page_count: number;
  overfull_hbox_count: number;
  pdf_url?: string | null;
  log_errors: CompilationLogError[];
  log_warnings: string[];
}

export interface ProjectDecision {
  project_id: string;
  name: string;
  score: number;
  status: 'included' | 'ready' | 'filtered_out';
  reason: string;
  matched_domains: string[];
}

export interface SimpleDecision {
  id: string;
  title: string;
  category: string;
  status: 'included' | 'ready' | 'filtered_out';
  score: number;
  reason: string;
}

export interface ResumeBuildRecord {
  resume_id: string;
  title: string;
  company_name: string;
  role_title: string;
  jd_id?: string | null;
  current_version_id?: string | null;
  current_version_label: string;
  active_version?: {
    version_id: string;
    version_label: string;
    origin: string;
    template_id: string;
    template_name?: string | null;
    latex_source: string;
    latex_dirty_manual_edit: boolean;
    selection_snapshot: {
      project_decisions: ProjectDecision[];
      achievement_decisions: SimpleDecision[];
      credential_decisions: SimpleDecision[];
    };
    jd_snapshot: {
      source_url?: string | null;
      source_filename?: string | null;
      company_name: string;
      role_title: string;
      raw_text: string;
      requirements_md: string;
    };
    compilation?: CompilationResult | null;
    created_at: string;
  } | null;
}

export interface AgentDiffProposal {
  proposal_id: string;
  base_version_id: string;
  title: string;
  verified_source_labels: string[];
  summary: string;
  unified_diff: string;
  proposed_latex_source: string;
  dry_run_compile: { status?: string; page_count?: number; error_count?: number };
  grounding_warnings: string[];
  status: 'pending' | 'applied' | 'dismissed' | 'superseded';
}

export interface AgentChatTurn {
  message_id: string;
  resume_id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  tool_trace: { tool: string; summary: string }[];
  proposal?: AgentDiffProposal | null;
  created_at: string;
}

export interface ArchiveEntry {
  resume_id: string;
  title: string;
  company_name: string;
  role_title: string;
  version_id: string;
  version_label: string;
  template_name: string;
  page_count: number;
  source_display: string;
  jd_excerpt: string;
  included_projects: string[];
  updated_at: string;
}

export interface LlmStatus {
  gemini: boolean;
  gemini_model: string;
  nvidia_nim: boolean;
  nvidia_model: string;
  ollama: boolean;
  ollama_host: string;
  ollama_models: string[];
  active_provider: string;
  active_model?: string | null;
  resolved_provider?: string | null;
  search_providers: {
    gemini_grounding: boolean;
    tavily: boolean;
    brave_search: boolean;
  };
}
