import type {
  AgentChatTurn,
  ArchiveEntry,
  DataSourcesConfig,
  GitHubSourceConfig,
  JDSessionResponse,
  LatexTemplateManifest,
  LlmStatus,
  LocalDirectoryEntry,
  ManualProjectInput,
  ProjectIndexRecord,
  ResumeBuildRecord,
  UserProfile,
} from './types';

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.detail || data.error?.message || msg;
    } catch {
      // keep default
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

const jsonHeaders = { 'Content-Type': 'application/json' };

export const api = {
  // Profile
  getProfile: () => req<UserProfile>('/api/profile'),
  updateProfile: (profile: UserProfile) =>
    req<UserProfile>('/api/profile', { method: 'PUT', headers: jsonHeaders, body: JSON.stringify(profile) }),

  // Sources
  getSources: () => req<DataSourcesConfig>('/api/sources'),
  connectGitHub: (payload: { auth_mode: string; token?: string; include_private?: boolean; include_forks?: boolean }) =>
    req<GitHubSourceConfig>('/api/sources/github/connect', {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify(payload),
    }),
  disconnectGitHub: () => req<{ ok: boolean }>('/api/sources/github', { method: 'DELETE' }),
  addLocalDir: (payload: { path: string; label?: string }) =>
    req<LocalDirectoryEntry>('/api/sources/local', {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify(payload),
    }),
  removeLocalDir: (sourceId: string) =>
    req<{ ok: boolean }>(`/api/sources/local/${sourceId}`, { method: 'DELETE' }),

  // Templates
  listTemplates: () => req<LatexTemplateManifest[]>('/api/templates'),
  uploadTemplate: (file: File, name: string) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('name', name);
    return req<{ manifest: LatexTemplateManifest; missing_packages: string[] }>('/api/templates/upload', {
      method: 'POST',
      body: fd,
    });
  },
  setDefaultTemplate: (templateId: string) =>
    req<LatexTemplateManifest>(`/api/templates/${templateId}/default`, { method: 'PATCH' }),
  renameTemplate: (templateId: string, name: string) =>
    req<LatexTemplateManifest>(`/api/templates/${templateId}`, {
      method: 'PATCH',
      headers: jsonHeaders,
      body: JSON.stringify({ name }),
    }),
  deleteTemplate: (templateId: string) =>
    req<{ ok: boolean }>(`/api/templates/${templateId}`, { method: 'DELETE' }),
  getTemplateSource: (templateId: string) =>
    req<{ manifest: LatexTemplateManifest; tex_source: string; preview_hash: string }>(
      `/api/templates/${templateId}/source`
    ),
  updateTemplateSource: (templateId: string, tex_source: string) =>
    req<{
      manifest: LatexTemplateManifest;
      tex_source: string;
      preview_hash: string;
      compilation?: { status: string; log_errors?: { line?: number | null; message: string }[] } | null;
    }>(`/api/templates/${templateId}/source`, {
      method: 'PUT',
      headers: jsonHeaders,
      body: JSON.stringify({ tex_source }),
    }),

  // Module 1 — JD & Research
  listJds: () =>
    req<{ jd_id: string; company_name: string; role_title: string; has_requirements: number; updated_at: string }[]>(
      '/api/jds'
    ),
  getJd: (jdId: string) => req<JDSessionResponse>(`/api/jds/${jdId}`),
  parseJd: (payload: { raw_text: string; source_url?: string }) =>
    req<JDSessionResponse>('/api/jds/parse', {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify(payload),
    }),
  uploadJdPdf: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return req<JDSessionResponse>('/api/jds/upload-pdf', { method: 'POST', body: fd });
  },
  runResearch: (jdId: string, forceRefresh = true) =>
    req<{ job_id: string }>(`/api/jds/${jdId}/research`, {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify({ force_refresh: forceRefresh }),
    }),
  generateRequirements: (jdId: string) =>
    req<{ requirements_spec: JDSessionResponse['requirements_spec'] }>(`/api/jds/${jdId}/requirements/generate`, {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify({ use_cached_research: true }),
    }),
  saveRequirementsMd: (jdId: string, rendered_markdown: string) =>
    req<{ requirements_spec: JDSessionResponse['requirements_spec'] }>(`/api/jds/${jdId}/requirements`, {
      method: 'PUT',
      headers: jsonHeaders,
      body: JSON.stringify({ rendered_markdown }),
    }),

  // Module 2 — Projects DB
  listProjects: (q = '', domain = 'All') => {
    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (domain) params.set('domain', domain);
    return req<{ counts: { indexed: number; total: number }; items: ProjectIndexRecord[] }>(
      `/api/projects?${params.toString()}`
    );
  },
  getProject: (projectId: string) => req<ProjectIndexRecord>(`/api/projects/${projectId}`),
  createManualProject: (payload: ManualProjectInput) =>
    req<ProjectIndexRecord>('/api/projects', {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify(payload),
    }),
  updateManualProject: (projectId: string, payload: ManualProjectInput) =>
    req<ProjectIndexRecord>(`/api/projects/${projectId}`, {
      method: 'PUT',
      headers: jsonHeaders,
      body: JSON.stringify(payload),
    }),
  deleteProject: (projectId: string) =>
    req<{ ok: boolean }>(`/api/projects/${projectId}`, { method: 'DELETE' }),
  scanProjects: (forceFull = false, deepVerify = true) =>
    req<{ job_id: string }>('/api/projects/scan', {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify({ force_full: forceFull, deep_verify: deepVerify }),
    }),
  verifyProject: (projectId: string) =>
    req<{ job_id: string }>(`/api/projects/${projectId}/verify`, { method: 'POST' }),

  // Module 3 — Resume Builder & Agent
  getLatestResume: () => req<{ resume: ResumeBuildRecord | null }>('/api/resumes/latest'),
  getResume: (resumeId: string) => req<ResumeBuildRecord>(`/api/resumes/${resumeId}`),
  assembleResume: (payload: {
    jd_id?: string | null;
    template_id?: string | null;
    project_ids?: string[];
    achievement_ids?: string[];
    credential_ids?: string[];
  }) =>
    req<ResumeBuildRecord>('/api/resumes/assemble', {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify(payload),
    }),
  compileLatex: (resumeId: string, latex_source: string) =>
    req<ResumeBuildRecord>(`/api/resumes/${resumeId}/compile`, {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify({ latex_source }),
    }),
  switchTemplate: (resumeId: string, template_id: string) =>
    req<ResumeBuildRecord>(`/api/resumes/${resumeId}/switch-template`, {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify({ template_id }),
    }),
  updateSelection: (
    resumeId: string,
    payload: { project_ids: string[]; achievement_ids: string[]; credential_ids: string[] }
  ) =>
    req<ResumeBuildRecord>(`/api/resumes/${resumeId}/selection`, {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify(payload),
    }),
  getAgentMessages: (resumeId: string) => req<AgentChatTurn[]>(`/api/resumes/${resumeId}/agent/messages`),
  sendAgentMessage: (resumeId: string, message: string) =>
    req<AgentChatTurn>(`/api/resumes/${resumeId}/agent/message`, {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify({ message }),
    }),
  applyProposal: (resumeId: string, proposalId: string) =>
    req<ResumeBuildRecord>(`/api/resumes/${resumeId}/agent/proposals/${proposalId}/apply`, { method: 'POST' }),
  dismissProposal: (resumeId: string, proposalId: string) =>
    req<{ status: string }>(`/api/resumes/${resumeId}/agent/proposals/${proposalId}/dismiss`, { method: 'POST' }),

  // Archive
  listArchive: (q = '') => req<ArchiveEntry[]>(`/api/archive${q ? `?q=${encodeURIComponent(q)}` : ''}`),
  getJdSnapshot: (resumeId: string) =>
    req<{ title: string; version_label: string; jd_snapshot: Record<string, unknown> }>(
      `/api/archive/${resumeId}/jd-snapshot`
    ),

  // System
  getLlmStatus: () => req<LlmStatus>('/api/system/llm-status'),
  setLlmConfig: (provider: string, model?: string) =>
    req<LlmStatus>('/api/system/llm-config', {
      method: 'PUT',
      headers: jsonHeaders,
      body: JSON.stringify({ provider, model: model || null }),
    }),
};
