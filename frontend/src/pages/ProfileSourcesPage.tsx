import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type {
  AchievementItem,
  CompilationLogError,
  CredentialItem,
  DataSourcesConfig,
  LatexTemplateManifest,
  UserProfile,
} from '../api/types';
import { LatexEditor } from '../components/builder/LatexEditor';
import { PdfCanvasPreview } from '../components/builder/PdfCanvasPreview';
import { Dialog } from '../components/ui/Dialog';

function RenameCursorIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M8 4a4 4 0 0 1 4 4v8a4 4 0 0 1-4 4" />
      <path d="M16 4a4 4 0 0 0-4 4v8a4 4 0 0 0 4 4" />
      <path d="M9 12h6" />
    </svg>
  );
}

function TrashIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M3 6h18" />
      <path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2" />
      <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
      <path d="M10 11v6" />
      <path d="M14 11v6" />
    </svg>
  );
}

function EyeIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M2.5 12s3.5-6.5 9.5-6.5S21.5 12 21.5 12s-3.5 6.5-9.5 6.5S2.5 12 2.5 12z" />
      <circle cx="12" cy="12" r="2.75" />
    </svg>
  );
}

interface ProfileSourcesPageProps {
  templates: LatexTemplateManifest[];
  onTemplatesChanged: () => void;
  notify: (msg: string) => void;
}

export function ProfileSourcesPage({ templates, onTemplatesChanged, notify }: ProfileSourcesPageProps) {
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [skillsDraft, setSkillsDraft] = useState({
    languages: '',
    frameworks: '',
    databases: '',
    cloud: '',
    devops: '',
    ai_ml: '',
    game_graphics: '',
    tools: '',
  });
  const [expBulletsDraft, setExpBulletsDraft] = useState<Record<string, string>>({});
  const [sources, setSources] = useState<DataSourcesConfig | null>(null);
  const [saving, setSaving] = useState(false);

  // Modals
  const [ghOpen, setGhOpen] = useState(false);
  const [ghToken, setGhToken] = useState('');
  const [ghMode, setGhMode] = useState<'fine_grained_pat' | 'gh_cli'>('fine_grained_pat');
  const [dirOpen, setDirOpen] = useState(false);
  const [dirPath, setDirPath] = useState('');
  const [dirLabel, setDirLabel] = useState('');
  const [achOpen, setAchOpen] = useState(false);
  const [newAch, setNewAch] = useState<Omit<AchievementItem, 'id'>>({
    category: 'scholastic',
    title: '',
    organization: '',
    date: '',
    description: '',
    domain_tags: [],
  });
  const [credOpen, setCredOpen] = useState(false);
  const [newCred, setNewCred] = useState<Omit<CredentialItem, 'id'>>({
    type: 'patent',
    title: '',
    issuer_or_venue: '',
    date: '',
    description: '',
    domain_tags: [],
  });
  const [previewTpl, setPreviewTpl] = useState<{
    template_id: string;
    name: string;
    filename: string;
    tex: string;
    originalTex: string;
    previewHash: string;
  } | null>(null);
  const [previewMode, setPreviewMode] = useState<'preview' | 'latex'>('preview');
  const [savingTplSource, setSavingTplSource] = useState(false);
  const [tplCompileErrors, setTplCompileErrors] = useState<CompilationLogError[]>([]);
  const [renameTarget, setRenameTarget] = useState<LatexTemplateManifest | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [renaming, setRenaming] = useState(false);

  function skillsToDraft(s: UserProfile['skills']) {
    const mergedDevops = Array.from(new Set([...(s.devops || []), ...(s.infrastructure || [])]));
    const mergedTools = Array.from(new Set([...(s.tools || []), ...(s.other || [])]));
    return {
      languages: (s.languages || []).join(', '),
      frameworks: (s.frameworks || []).join(', '),
      databases: (s.databases || []).join(', '),
      cloud: (s.cloud || []).join(', '),
      devops: mergedDevops.join(', '),
      ai_ml: (s.ai_ml || []).join(', '),
      game_graphics: (s.game_graphics || []).join(', '),
      tools: mergedTools.join(', '),
    };
  }

  async function loadAll() {
    const [p, s] = await Promise.all([api.getProfile(), api.getSources()]);
    setProfile(p);
    setSkillsDraft(skillsToDraft(p.skills));
    setExpBulletsDraft(
      Object.fromEntries(p.work_experience.map((w) => [w.id, w.bullets.join('\n')]))
    );
    setSources(s);
  }

  useEffect(() => {
    void loadAll();
  }, []);

  function parseCsv(raw: string): string[] {
    return raw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
  }

  function parseLines(raw: string): string[] {
    return raw
      .split('\n')
      .map((s) => s.replace(/^[-•*]\s*/, '').trim())
      .filter(Boolean);
  }

  function draftToSkills() {
    return {
      languages: parseCsv(skillsDraft.languages),
      frameworks: parseCsv(skillsDraft.frameworks),
      databases: parseCsv(skillsDraft.databases),
      cloud: parseCsv(skillsDraft.cloud),
      devops: parseCsv(skillsDraft.devops),
      ai_ml: parseCsv(skillsDraft.ai_ml),
      game_graphics: parseCsv(skillsDraft.game_graphics),
      tools: parseCsv(skillsDraft.tools),
      infrastructure: [],
      other: [],
    };
  }

  async function handleSaveProfile() {
    if (!profile) return;
    setSaving(true);
    try {
      const payload: UserProfile = {
        ...profile,
        work_experience: profile.work_experience.map((w) => ({
          ...w,
          bullets: expBulletsDraft[w.id] !== undefined ? parseLines(expBulletsDraft[w.id]) : w.bullets,
        })),
        skills: draftToSkills(),
      };
      const updated = await api.updateProfile(payload);
      setProfile(updated);
      setSkillsDraft(skillsToDraft(updated.skills));
      setExpBulletsDraft(
        Object.fromEntries(updated.work_experience.map((w) => [w.id, w.bullets.join('\n')]))
      );
      notify('Profile saved.');
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Save failed.');
    } finally {
      setSaving(false);
    }
  }

  async function handleConnectGitHub() {
    try {
      const cfg = await api.connectGitHub({ auth_mode: ghMode, token: ghToken || undefined });
      setSources((prev) => (prev ? { ...prev, github: cfg } : prev));
      setGhOpen(false);
      setGhToken('');
      notify(`Connected GitHub (@${cfg.username})`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'GitHub connect failed.');
    }
  }

  async function handleDisconnectGitHub() {
    await api.disconnectGitHub();
    await loadAll();
    notify('GitHub disconnected.');
  }

  async function handleAddDir() {
    try {
      const entry = await api.addLocalDir({ path: dirPath, label: dirLabel || undefined });
      setSources((prev) => (prev ? { ...prev, local_directories: [...prev.local_directories, entry] } : prev));
      setDirOpen(false);
      setDirPath('');
      setDirLabel('');
      notify(`Added read-only directory (${entry.discovered_repo_count} repo(s) detected).`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Could not add directory.');
    }
  }

  async function handleRemoveDir(id: string) {
    await api.removeLocalDir(id);
    setSources((prev) =>
      prev ? { ...prev, local_directories: prev.local_directories.filter((d) => d.id !== id) } : prev
    );
  }

  async function handleTemplateUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const name = file.name.replace(/\.tex$/i, '');
      const res = await api.uploadTemplate(file, name);
      onTemplatesChanged();
      notify(
        res.missing_packages.length
          ? `Uploaded ${name} (missing TeX pkg: ${res.missing_packages.join(', ')})`
          : `Uploaded template ${name}`
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Template upload failed.');
    } finally {
      e.target.value = '';
    }
  }

  async function handleOpenPreviewTemplate(t: LatexTemplateManifest) {
    try {
      const res = await api.getTemplateSource(t.template_id);
      setTplCompileErrors([]);
      setPreviewMode('preview');
      setPreviewTpl({
        template_id: res.manifest.template_id,
        name: res.manifest.name,
        filename: res.manifest.filename,
        tex: res.tex_source,
        originalTex: res.tex_source,
        previewHash: res.preview_hash,
      });
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Could not load template.');
    }
  }

  async function handleSaveTemplateSource() {
    if (!previewTpl) return;
    setSavingTplSource(true);
    setTplCompileErrors([]);
    try {
      const res = await api.updateTemplateSource(previewTpl.template_id, previewTpl.tex);
      setPreviewTpl({
        ...previewTpl,
        tex: res.tex_source,
        originalTex: res.tex_source,
        previewHash: res.preview_hash,
      });
      onTemplatesChanged();
      if (res.compilation && res.compilation.status !== 'success') {
        setTplCompileErrors(res.compilation.log_errors || [{ message: 'Preview compilation failed.' }]);
        notify('Saved template, but preview compilation reported errors.');
      } else {
        setPreviewMode('preview');
        notify('Saved template & regenerated preview.');
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to save template.');
    } finally {
      setSavingTplSource(false);
    }
  }

  function openRenameModal(t: LatexTemplateManifest) {
    setRenameTarget(t);
    setRenameValue(t.name);
  }

  async function handleConfirmRename(e: React.FormEvent) {
    e.preventDefault();
    if (!renameTarget || !renameValue.trim()) return;
    setRenaming(true);
    try {
      await api.renameTemplate(renameTarget.template_id, renameValue.trim());
      onTemplatesChanged();
      setRenameTarget(null);
      notify(`Renamed template to "${renameValue.trim()}"`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Rename failed.');
    } finally {
      setRenaming(false);
    }
  }

  async function handleDeleteTemplate(t: LatexTemplateManifest) {
    try {
      await api.deleteTemplate(t.template_id);
      onTemplatesChanged();
      notify(`Deleted template "${t.name}"`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Delete failed.');
    }
  }

  function addAchievement() {
    if (!profile || !newAch.title.trim()) return;
    setProfile({
      ...profile,
      achievements: [...profile.achievements, { ...newAch, id: `ach_${Date.now()}` }],
    });
    setNewAch({ category: 'scholastic', title: '', organization: '', date: '', description: '', domain_tags: [] });
    setAchOpen(false);
  }

  function addCredential() {
    if (!profile || !newCred.title.trim()) return;
    setProfile({
      ...profile,
      credentials: [...profile.credentials, { ...newCred, id: `crd_${Date.now()}` }],
    });
    setNewCred({ type: 'patent', title: '', issuer_or_venue: '', date: '', description: '', domain_tags: [] });
    setCredOpen(false);
  }

  if (!profile) {
    return (
      <main className="folio-page">
        <p className="text-muted">Loading profile...</p>
      </main>
    );
  }

  return (
    <main className="folio-page">
      <div className="page-header">
        <div className="page-header__titles">
          <h1 className="page-header__title">Profile &amp; Data Sources</h1>
          <p className="page-header__subtitle">
            Personal non-code credentials and strictly read-only repository &amp; local directory permissions.
          </p>
        </div>
        <button type="button" className="folio-btn folio-btn--primary" disabled={saving} onClick={handleSaveProfile}>
          {saving ? 'Saving...' : 'Save Profile Changes'}
        </button>
      </div>

      <div className="grid-profile">
        {/* Left Column: Read-Only Data Sources -> Achievements -> Other Credentials -> LaTeX Templates */}
        <div className="stack-lg">
          {/* Read-Only Data Sources */}
          <section className="folio-card">
            <header className="folio-card__header">
              <div className="folio-card__title-group">
                <span className="material-symbols-outlined" aria-hidden="true">shield_lock</span>
                <h2 className="folio-card__title">Read-Only Data Sources</h2>
              </div>
              <span className="folio-badge">No write access</span>
            </header>

            <div className="folio-subcard row-between" style={{ flexDirection: 'row' }}>
              <div className="stack-sm" style={{ gap: '2px' }}>
                <strong style={{ fontSize: 'var(--text-title-md)' }}>GitHub</strong>
                <span className="mono text-muted">
                  {sources?.github.connected
                    ? `github.com/${sources.github.username} · ${sources.github.verified_scopes.join(', ')}`
                    : 'Not connected · Scope: repo:read only'}
                </span>
              </div>
              {sources?.github.connected ? (
                <button type="button" className="folio-btn folio-btn--secondary folio-btn--sm" onClick={handleDisconnectGitHub}>
                  Disconnect
                </button>
              ) : (
                <button type="button" className="folio-btn folio-btn--secondary folio-btn--sm" onClick={() => setGhOpen(true)}>
                  Connect
                </button>
              )}
            </div>

            {sources?.github.read_only_warning && (
              <div className="folio-notice folio-notice--error">{sources.github.read_only_warning}</div>
            )}

            <div className="stack-sm">
              <div className="row-between">
                <span style={{ fontSize: 'var(--text-label-md)', fontWeight: 500 }}>Local Directories</span>
                <button
                  type="button"
                  style={{ fontSize: 'var(--text-label-md)', textDecoration: 'underline', fontWeight: 500 }}
                  onClick={() => setDirOpen(true)}
                >
                  + Add directory
                </button>
              </div>
              {(sources?.local_directories || []).length === 0 ? (
                <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
                  No local directories registered yet.
                </p>
              ) : (
                sources?.local_directories.map((d) => (
                  <div key={d.id} className="folio-subcard row-between" style={{ flexDirection: 'row', padding: '8px 12px' }}>
                    <span className="mono">{d.canonical_path}</span>
                    <div className="row-wrap">
                      <span className="text-muted" style={{ fontSize: 'var(--text-label-md)' }}>Read-only</span>
                      <button
                        type="button"
                        className="folio-btn folio-btn--ghost folio-btn--sm"
                        aria-label={`Remove ${d.label}`}
                        onClick={() => handleRemoveDir(d.id)}
                      >
                        <span className="material-symbols-outlined" aria-hidden="true">close</span>
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </section>

          {/* Achievements */}
          <section className="folio-card">
            <header className="folio-card__header">
              <div className="folio-card__title-group">
                <span className="material-symbols-outlined" aria-hidden="true">emoji_events</span>
                <h2 className="folio-card__title">Achievements</h2>
              </div>
              <button type="button" className="folio-btn folio-btn--secondary folio-btn--sm" onClick={() => setAchOpen(true)}>
                + Add Achievement
              </button>
            </header>
            <div className="stack-sm">
              {profile.achievements.length === 0 ? (
                <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
                  Add scholastic, co-curricular, or non-scholastic achievements.
                </p>
              ) : (
                profile.achievements.map((a) => (
                  <div key={a.id} className="folio-subcard">
                    <div className="row-between">
                      <div className="row-wrap" style={{ gap: 'var(--space-sm)' }}>
                        <span className="folio-badge folio-badge--strong">{a.category.replace('_', '-')}</span>
                        <strong style={{ fontSize: 'var(--text-title-md)' }}>{a.title}</strong>
                      </div>
                      <button
                        type="button"
                        className="folio-icon-btn folio-icon-btn--danger"
                        aria-label={`Delete ${a.title}`}
                        onClick={() =>
                          setProfile({ ...profile, achievements: profile.achievements.filter((x) => x.id !== a.id) })
                        }
                      >
                        <TrashIcon />
                      </button>
                    </div>
                    <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>{a.description}</p>
                  </div>
                ))
              )}
            </div>
          </section>

          {/* Other Credentials */}
          <section className="folio-card">
            <header className="folio-card__header">
              <div className="folio-card__title-group">
                <span className="material-symbols-outlined" aria-hidden="true">workspace_premium</span>
                <h2 className="folio-card__title">Other Credentials</h2>
              </div>
              <button type="button" className="folio-btn folio-btn--secondary folio-btn--sm" onClick={() => setCredOpen(true)}>
                + Add Credential
              </button>
            </header>
            <div className="stack-sm">
              {profile.credentials.length === 0 ? (
                <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
                  Add patents, hackathons, research papers, or certifications.
                </p>
              ) : (
                profile.credentials.map((c) => (
                  <div key={c.id} className="folio-subcard">
                    <div className="row-between">
                      <div className="row-wrap" style={{ gap: 'var(--space-sm)' }}>
                        <span className="folio-badge folio-badge--strong">{c.type.replace('_', ' ')}</span>
                        <strong style={{ fontSize: 'var(--text-title-md)' }}>{c.title}</strong>
                      </div>
                      <button
                        type="button"
                        className="folio-icon-btn folio-icon-btn--danger"
                        aria-label={`Delete ${c.title}`}
                        onClick={() =>
                          setProfile({ ...profile, credentials: profile.credentials.filter((x) => x.id !== c.id) })
                        }
                      >
                        <TrashIcon />
                      </button>
                    </div>
                    <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>{c.description}</p>
                  </div>
                ))
              )}
            </div>
          </section>

          {/* LaTeX Templates */}
          <section className="folio-card">
            <header className="folio-card__header">
              <div className="folio-card__title-group">
                <span className="material-symbols-outlined" aria-hidden="true">description</span>
                <h2 className="folio-card__title">LaTeX Templates</h2>
              </div>
              <label className="folio-btn folio-btn--secondary folio-btn--sm" style={{ cursor: 'pointer' }}>
                + Add Template
                <input type="file" accept=".tex" className="sr-only" onChange={handleTemplateUpload} />
              </label>
            </header>

            <div className="stack-sm">
              {templates.map((t) => (
                <div key={t.template_id} className="folio-subcard row-between" style={{ flexDirection: 'row' }}>
                  <div className="stack-sm" style={{ gap: '1px' }}>
                    <strong style={{ fontSize: 'var(--text-title-md)' }}>{t.name}</strong>
                    <span className="mono text-muted">{t.filename}</span>
                  </div>
                  <div className="template-actions">
                    {t.is_default ? (
                      <span className="folio-status-pill">Default</span>
                    ) : (
                      <button
                        type="button"
                        className="folio-btn folio-btn--secondary folio-btn--sm"
                        onClick={async () => {
                          await api.setDefaultTemplate(t.template_id);
                          onTemplatesChanged();
                        }}
                      >
                        Set default
                      </button>
                    )}
                    <div className="template-icon-group">
                      <button
                        type="button"
                        className="folio-icon-btn"
                        title="Rename template"
                        aria-label={`Rename ${t.name}`}
                        onClick={() => openRenameModal(t)}
                      >
                        <RenameCursorIcon />
                      </button>
                      <button
                        type="button"
                        className="folio-icon-btn folio-icon-btn--danger"
                        title="Delete template"
                        aria-label={`Delete ${t.name}`}
                        disabled={templates.length <= 1}
                        onClick={() => handleDeleteTemplate(t)}
                      >
                        <TrashIcon />
                      </button>
                      <button
                        type="button"
                        className="folio-icon-btn"
                        title="Preview template"
                        aria-label={`Preview ${t.name}`}
                        onClick={() => handleOpenPreviewTemplate(t)}
                      >
                        <EyeIcon />
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </section>
        </div>

        {/* Right Column: Contact & Socials -> Education -> Technical Skills */}
        <div className="stack-lg">
          {/* Contact & Socials */}
          <section className="folio-card">
            <header className="folio-card__header">
              <div className="folio-card__title-group">
                <span className="material-symbols-outlined" aria-hidden="true">person</span>
                <h2 className="folio-card__title">Contact &amp; Socials</h2>
              </div>
            </header>

            <div className="profile-form-grid">
              <label className="field">
                <span className="field__label">Full Name</span>
                <input
                  type="text"
                  className="folio-input"
                  value={profile.contact.full_name}
                  onChange={(e) => setProfile({ ...profile, contact: { ...profile.contact, full_name: e.target.value } })}
                />
              </label>
              <label className="field">
                <span className="field__label">Email</span>
                <input
                  type="email"
                  className="folio-input"
                  value={profile.contact.email}
                  onChange={(e) => setProfile({ ...profile, contact: { ...profile.contact, email: e.target.value } })}
                />
              </label>
              <label className="field">
                <span className="field__label">Phone</span>
                <input
                  type="tel"
                  className="folio-input tabular"
                  value={profile.contact.phone}
                  onChange={(e) => setProfile({ ...profile, contact: { ...profile.contact, phone: e.target.value } })}
                />
              </label>
              <label className="field">
                <span className="field__label">Location</span>
                <input
                  type="text"
                  className="folio-input"
                  value={profile.contact.location}
                  onChange={(e) => setProfile({ ...profile, contact: { ...profile.contact, location: e.target.value } })}
                />
              </label>
              <label className="field">
                <span className="field__label">GitHub</span>
                <input
                  type="text"
                  className="folio-input mono"
                  placeholder="github.com/username"
                  value={profile.contact.github}
                  onChange={(e) => setProfile({ ...profile, contact: { ...profile.contact, github: e.target.value } })}
                />
              </label>
              <label className="field">
                <span className="field__label">LinkedIn</span>
                <input
                  type="text"
                  className="folio-input mono"
                  placeholder="linkedin.com/in/username"
                  value={profile.contact.linkedin}
                  onChange={(e) => setProfile({ ...profile, contact: { ...profile.contact, linkedin: e.target.value } })}
                />
              </label>
              <label className="field">
                <span className="field__label">Portfolio Site</span>
                <input
                  type="url"
                  className="folio-input mono"
                  placeholder="https://yoursite.dev"
                  value={profile.contact.portfolio || ''}
                  onChange={(e) =>
                    setProfile({
                      ...profile,
                      contact: { ...profile.contact, portfolio: e.target.value || null },
                    })
                  }
                />
              </label>
              <label className="field">
                <span className="field__label">LeetCode</span>
                <input
                  type="url"
                  className="folio-input mono"
                  placeholder="leetcode.com/u/username"
                  value={profile.contact.leetcode || ''}
                  onChange={(e) =>
                    setProfile({
                      ...profile,
                      contact: { ...profile.contact, leetcode: e.target.value || null },
                    })
                  }
                />
              </label>
            </div>
          </section>

          {/* Education (separate card, above Technical Skills) */}
          <section className="folio-card">
            <header className="folio-card__header">
              <div className="folio-card__title-group">
                <span className="material-symbols-outlined" aria-hidden="true">school</span>
                <h2 className="folio-card__title">Education</h2>
              </div>
              <button
                type="button"
                className="folio-btn folio-btn--secondary folio-btn--sm"
                onClick={() =>
                  setProfile({
                    ...profile,
                    education: [
                      ...profile.education,
                      {
                        id: `edu_${Date.now()}`,
                        institution: '',
                        degree: '',
                        location: '',
                        gpa: '',
                        start_date: '',
                        end_date: '',
                        highlights: [],
                      },
                    ],
                  })
                }
              >
                + Add Education
              </button>
            </header>

            <div className="stack-sm">
              {profile.education.length === 0 ? (
                <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
                  Add your university, degree, GPA, and graduation date.
                </p>
              ) : (
                profile.education.map((edu, idx) => (
                  <div key={edu.id} className="folio-subcard" style={{ gap: 'var(--space-sm)' }}>
                    <div className="row-between">
                      <span className="text-muted" style={{ fontSize: 'var(--text-label-md)', fontWeight: 500 }}>
                        Entry {idx + 1}
                      </span>
                      <button
                        type="button"
                        className="folio-icon-btn folio-icon-btn--danger"
                        aria-label={`Remove education entry ${idx + 1}`}
                        onClick={() =>
                          setProfile({
                            ...profile,
                            education: profile.education.filter((x) => x.id !== edu.id),
                          })
                        }
                      >
                        <TrashIcon />
                      </button>
                    </div>
                    <div className="profile-form-grid">
                      <label className="field">
                        <span className="field__label">Institution</span>
                        <input
                          type="text"
                          className="folio-input"
                          value={edu.institution}
                          onChange={(e) => {
                            const next = [...profile.education];
                            next[idx] = { ...edu, institution: e.target.value };
                            setProfile({ ...profile, education: next });
                          }}
                        />
                      </label>
                      <label className="field">
                        <span className="field__label">Degree</span>
                        <input
                          type="text"
                          className="folio-input"
                          value={edu.degree}
                          onChange={(e) => {
                            const next = [...profile.education];
                            next[idx] = { ...edu, degree: e.target.value };
                            setProfile({ ...profile, education: next });
                          }}
                        />
                      </label>
                      <label className="field">
                        <span className="field__label">GPA</span>
                        <input
                          type="text"
                          className="folio-input tabular"
                          value={edu.gpa || ''}
                          onChange={(e) => {
                            const next = [...profile.education];
                            next[idx] = { ...edu, gpa: e.target.value };
                            setProfile({ ...profile, education: next });
                          }}
                        />
                      </label>
                      <label className="field">
                        <span className="field__label">Graduation / Dates</span>
                        <input
                          type="text"
                          className="folio-input"
                          value={edu.end_date}
                          onChange={(e) => {
                            const next = [...profile.education];
                            next[idx] = { ...edu, end_date: e.target.value };
                            setProfile({ ...profile, education: next });
                          }}
                        />
                      </label>
                    </div>
                  </div>
                ))
              )}
            </div>
          </section>

          {/* Work Experience (under Education) */}
          <section className="folio-card">
            <header className="folio-card__header">
              <div className="folio-card__title-group">
                <span className="material-symbols-outlined" aria-hidden="true">work_outline</span>
                <h2 className="folio-card__title">Work Experience</h2>
              </div>
              <button
                type="button"
                className="folio-btn folio-btn--secondary folio-btn--sm"
                onClick={() => {
                  const id = `exp_${Date.now()}`;
                  setProfile({
                    ...profile,
                    work_experience: [
                      ...profile.work_experience,
                      {
                        id,
                        company: '',
                        role: '',
                        location: '',
                        start_date: '',
                        end_date: '',
                        bullets: [],
                        domain_tags: [],
                      },
                    ],
                  });
                  setExpBulletsDraft((prev) => ({ ...prev, [id]: '' }));
                }}
              >
                + Add Experience
              </button>
            </header>

            <div className="stack-sm">
              {profile.work_experience.length === 0 ? (
                <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
                  Add internships, full-time roles, or research positions.
                </p>
              ) : (
                profile.work_experience.map((exp, idx) => (
                  <div key={exp.id} className="folio-subcard" style={{ gap: 'var(--space-sm)' }}>
                    <div className="row-between">
                      <span className="text-muted" style={{ fontSize: 'var(--text-label-md)', fontWeight: 500 }}>
                        Role {idx + 1}
                      </span>
                      <button
                        type="button"
                        className="folio-icon-btn folio-icon-btn--danger"
                        aria-label={`Remove work experience ${idx + 1}`}
                        onClick={() => {
                          setProfile({
                            ...profile,
                            work_experience: profile.work_experience.filter((x) => x.id !== exp.id),
                          });
                          setExpBulletsDraft((prev) => {
                            const next = { ...prev };
                            delete next[exp.id];
                            return next;
                          });
                        }}
                      >
                        <TrashIcon />
                      </button>
                    </div>
                    <div className="profile-form-grid">
                      <label className="field">
                        <span className="field__label">Company</span>
                        <input
                          type="text"
                          className="folio-input"
                          placeholder="e.g. Stripe"
                          value={exp.company}
                          onChange={(e) => {
                            const next = [...profile.work_experience];
                            next[idx] = { ...exp, company: e.target.value };
                            setProfile({ ...profile, work_experience: next });
                          }}
                        />
                      </label>
                      <label className="field">
                        <span className="field__label">Role</span>
                        <input
                          type="text"
                          className="folio-input"
                          placeholder="e.g. Software Engineering Intern"
                          value={exp.role}
                          onChange={(e) => {
                            const next = [...profile.work_experience];
                            next[idx] = { ...exp, role: e.target.value };
                            setProfile({ ...profile, work_experience: next });
                          }}
                        />
                      </label>
                      <label className="field">
                        <span className="field__label">Start Date</span>
                        <input
                          type="text"
                          className="folio-input"
                          placeholder="e.g. May 2025"
                          value={exp.start_date}
                          onChange={(e) => {
                            const next = [...profile.work_experience];
                            next[idx] = { ...exp, start_date: e.target.value };
                            setProfile({ ...profile, work_experience: next });
                          }}
                        />
                      </label>
                      <label className="field">
                        <span className="field__label">End Date</span>
                        <input
                          type="text"
                          className="folio-input"
                          placeholder="e.g. Aug 2025 or Present"
                          value={exp.end_date}
                          onChange={(e) => {
                            const next = [...profile.work_experience];
                            next[idx] = { ...exp, end_date: e.target.value };
                            setProfile({ ...profile, work_experience: next });
                          }}
                        />
                      </label>
                      <label className="field" style={{ gridColumn: '1 / -1' }}>
                        <span className="field__label">Location</span>
                        <input
                          type="text"
                          className="folio-input"
                          placeholder="e.g. Bengaluru, India (Remote)"
                          value={exp.location}
                          onChange={(e) => {
                            const next = [...profile.work_experience];
                            next[idx] = { ...exp, location: e.target.value };
                            setProfile({ ...profile, work_experience: next });
                          }}
                        />
                      </label>
                      <label className="field" style={{ gridColumn: '1 / -1' }}>
                        <span className="field__label">Highlights / Bullets (one per line)</span>
                        <textarea
                          rows={3}
                          className="folio-textarea"
                          placeholder="Reduced API p99 latency by 24% by introducing Redis read-through caching..."
                          value={expBulletsDraft[exp.id] ?? exp.bullets.join('\n')}
                          onChange={(e) =>
                            setExpBulletsDraft((prev) => ({ ...prev, [exp.id]: e.target.value }))
                          }
                          onBlur={() => {
                            const raw = expBulletsDraft[exp.id] ?? '';
                            const next = [...profile.work_experience];
                            next[idx] = { ...exp, bullets: parseLines(raw) };
                            setProfile({ ...profile, work_experience: next });
                          }}
                        />
                      </label>
                    </div>
                  </div>
                ))
              )}
            </div>
          </section>

          {/* Technical Skills (separate card, below Work Experience) */}
          <section className="folio-card">
            <header className="folio-card__header">
              <div className="folio-card__title-group">
                <span className="material-symbols-outlined" aria-hidden="true">code</span>
                <h2 className="folio-card__title">Technical Skills</h2>
              </div>
            </header>
            <div className="profile-form-grid">
              <label className="field">
                <span className="field__label">Languages</span>
                <input
                  type="text"
                  className="folio-input"
                  placeholder="Go, Python, C++, TypeScript, Rust, SQL"
                  value={skillsDraft.languages}
                  onChange={(e) => setSkillsDraft((prev) => ({ ...prev, languages: e.target.value }))}
                  onBlur={() => setProfile({ ...profile, skills: draftToSkills() })}
                />
              </label>
              <label className="field">
                <span className="field__label">Frameworks &amp; Libraries</span>
                <input
                  type="text"
                  className="folio-input"
                  placeholder="React, FastAPI, Gin, Three.js, Next.js"
                  value={skillsDraft.frameworks}
                  onChange={(e) => setSkillsDraft((prev) => ({ ...prev, frameworks: e.target.value }))}
                  onBlur={() => setProfile({ ...profile, skills: draftToSkills() })}
                />
              </label>
              <label className="field">
                <span className="field__label">Databases &amp; Storage</span>
                <input
                  type="text"
                  className="folio-input"
                  placeholder="PostgreSQL, MySQL, SQLite, Redis, MongoDB"
                  value={skillsDraft.databases}
                  onChange={(e) => setSkillsDraft((prev) => ({ ...prev, databases: e.target.value }))}
                  onBlur={() => setProfile({ ...profile, skills: draftToSkills() })}
                />
              </label>
              <label className="field">
                <span className="field__label">Cloud Platforms</span>
                <input
                  type="text"
                  className="folio-input"
                  placeholder="AWS, GCP, Azure, Cloudflare, Vercel"
                  value={skillsDraft.cloud}
                  onChange={(e) => setSkillsDraft((prev) => ({ ...prev, cloud: e.target.value }))}
                  onBlur={() => setProfile({ ...profile, skills: draftToSkills() })}
                />
              </label>
              <label className="field">
                <span className="field__label">DevOps &amp; Infrastructure</span>
                <input
                  type="text"
                  className="folio-input"
                  placeholder="Docker, Kubernetes, Terraform, GitHub Actions, Linux"
                  value={skillsDraft.devops}
                  onChange={(e) => setSkillsDraft((prev) => ({ ...prev, devops: e.target.value }))}
                  onBlur={() => setProfile({ ...profile, skills: draftToSkills() })}
                />
              </label>
              <label className="field">
                <span className="field__label">AI / ML &amp; Data</span>
                <input
                  type="text"
                  className="folio-input"
                  placeholder="PyTorch, LangChain, OpenCV, Pandas, FAISS"
                  value={skillsDraft.ai_ml}
                  onChange={(e) => setSkillsDraft((prev) => ({ ...prev, ai_ml: e.target.value }))}
                  onBlur={() => setProfile({ ...profile, skills: draftToSkills() })}
                />
              </label>
              <label className="field">
                <span className="field__label">Game &amp; Graphics</span>
                <input
                  type="text"
                  className="folio-input"
                  placeholder="Unity, Unreal, Godot, OpenGL, WebGL, GLSL"
                  value={skillsDraft.game_graphics}
                  onChange={(e) => setSkillsDraft((prev) => ({ ...prev, game_graphics: e.target.value }))}
                  onBlur={() => setProfile({ ...profile, skills: draftToSkills() })}
                />
              </label>
              <label className="field">
                <span className="field__label">Developer Tools &amp; Protocols</span>
                <input
                  type="text"
                  className="folio-input"
                  placeholder="Git, gRPC, GraphQL, WebSockets, Nginx"
                  value={skillsDraft.tools}
                  onChange={(e) => setSkillsDraft((prev) => ({ ...prev, tools: e.target.value }))}
                  onBlur={() => setProfile({ ...profile, skills: draftToSkills() })}
                />
              </label>
            </div>
          </section>
        </div>
      </div>

      {/* GitHub Connect Dialog */}
      <Dialog
        open={ghOpen}
        onClose={() => setGhOpen(false)}
        title="Connect GitHub (Read-Only)"
        subtitle="Use a fine-grained PAT with Contents: Read-only & Metadata: Read-only. Token is stored outside SQLite."
        maxWidth="520px"
        footer={
          <>
            <span className="mono text-muted">Client enforces GET-only</span>
            <div className="row-wrap">
              <button type="button" className="folio-btn folio-btn--secondary folio-btn--sm" onClick={() => setGhOpen(false)}>Cancel</button>
              <button type="button" className="folio-btn folio-btn--primary folio-btn--sm" onClick={handleConnectGitHub}>Verify &amp; Connect</button>
            </div>
          </>
        }
      >
        <label className="field">
          <span className="field__label">Auth Mode</span>
          <select className="folio-select" value={ghMode} onChange={(e) => setGhMode(e.target.value as 'fine_grained_pat' | 'gh_cli')}>
            <option value="fine_grained_pat">Fine-grained Read-Only PAT (Recommended)</option>
            <option value="gh_cli">Use existing local `gh` CLI login</option>
          </select>
        </label>
        {ghMode === 'fine_grained_pat' && (
          <label className="field">
            <span className="field__label">GitHub Token</span>
            <input type="password" className="folio-input mono" placeholder="github_pat_..." value={ghToken} onChange={(e) => setGhToken(e.target.value)} />
          </label>
        )}
      </Dialog>

      {/* Add Local Directory Dialog */}
      <Dialog
        open={dirOpen}
        onClose={() => setDirOpen(false)}
        title="Add Local Directory (Read-Only)"
        subtitle="Files are opened read-only and secret files (.env, *.pem, *.key) are automatically blocked."
        maxWidth="520px"
        footer={
          <>
            <span />
            <div className="row-wrap">
              <button type="button" className="folio-btn folio-btn--secondary folio-btn--sm" onClick={() => setDirOpen(false)}>Cancel</button>
              <button type="button" className="folio-btn folio-btn--primary folio-btn--sm" onClick={handleAddDir}>Add Directory</button>
            </div>
          </>
        }
      >
        <label className="field">
          <span className="field__label">Absolute Path</span>
          <input type="text" className="folio-input mono" placeholder="/home/user/Code/projects" value={dirPath} onChange={(e) => setDirPath(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">Label (optional)</span>
          <input type="text" className="folio-input" placeholder="e.g. Systems Repos" value={dirLabel} onChange={(e) => setDirLabel(e.target.value)} />
        </label>
      </Dialog>

      {/* Add Achievement Dialog */}
      <Dialog
        open={achOpen}
        onClose={() => setAchOpen(false)}
        title="Add Achievement"
        maxWidth="500px"
        footer={
          <>
            <span className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>Click Save Profile Changes after adding</span>
            <button type="button" className="folio-btn folio-btn--primary folio-btn--sm" onClick={addAchievement}>Add</button>
          </>
        }
      >
        <label className="field">
          <span className="field__label">Category</span>
          <select className="folio-select" value={newAch.category} onChange={(e) => setNewAch({ ...newAch, category: e.target.value as AchievementItem['category'] })}>
            <option value="scholastic">Scholastic</option>
            <option value="co_curricular">Co-curricular</option>
            <option value="non_scholastic">Non-scholastic</option>
          </select>
        </label>
        <label className="field">
          <span className="field__label">Title</span>
          <input type="text" className="folio-input" value={newAch.title} onChange={(e) => setNewAch({ ...newAch, title: e.target.value })} />
        </label>
        <label className="field">
          <span className="field__label">Description</span>
          <textarea rows={3} className="folio-textarea" value={newAch.description} onChange={(e) => setNewAch({ ...newAch, description: e.target.value })} />
        </label>
      </Dialog>

      {/* Add Credential Dialog */}
      <Dialog
        open={credOpen}
        onClose={() => setCredOpen(false)}
        title="Add Credential"
        maxWidth="500px"
        footer={
          <>
            <span className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>Click Save Profile Changes after adding</span>
            <button type="button" className="folio-btn folio-btn--primary folio-btn--sm" onClick={addCredential}>Add</button>
          </>
        }
      >
        <label className="field">
          <span className="field__label">Type</span>
          <select className="folio-select" value={newCred.type} onChange={(e) => setNewCred({ ...newCred, type: e.target.value as CredentialItem['type'] })}>
            <option value="patent">Patent</option>
            <option value="hackathon">Hackathon</option>
            <option value="research_paper">Research Paper</option>
            <option value="certification">Certification</option>
            <option value="other">Other</option>
          </select>
        </label>
        <label className="field">
          <span className="field__label">Title</span>
          <input type="text" className="folio-input" value={newCred.title} onChange={(e) => setNewCred({ ...newCred, title: e.target.value })} />
        </label>
        <label className="field">
          <span className="field__label">Description</span>
          <textarea rows={3} className="folio-textarea" value={newCred.description} onChange={(e) => setNewCred({ ...newCred, description: e.target.value })} />
        </label>
      </Dialog>

      {/* Template Preview / LaTeX Code Modal */}
      <Dialog
        open={previewTpl !== null}
        onClose={() => setPreviewTpl(null)}
        title={previewTpl?.name || 'Template Preview'}
        subtitle={previewTpl?.filename}
        maxWidth="860px"
      >
        {previewTpl && (
          <div className="stack-md">
            <div className="row-between">
              <div role="tablist" aria-label="Template view mode" className="segmented">
                <button
                  type="button"
                  role="tab"
                  aria-selected={previewMode === 'preview'}
                  className="segmented__btn"
                  onClick={() => setPreviewMode('preview')}
                >
                  <span className="material-symbols-outlined" aria-hidden="true">visibility</span>
                  <span>Preview</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={previewMode === 'latex'}
                  className="segmented__btn"
                  onClick={() => setPreviewMode('latex')}
                >
                  <span className="material-symbols-outlined" aria-hidden="true">code</span>
                  <span>LaTeX Code</span>
                </button>
              </div>
              {previewMode === 'latex' && (
                <button
                  type="button"
                  className="folio-btn folio-btn--primary folio-btn--sm"
                  disabled={savingTplSource || previewTpl.tex === previewTpl.originalTex}
                  onClick={handleSaveTemplateSource}
                >
                  {savingTplSource ? 'Regenerating...' : 'Save & Regenerate Preview'}
                </button>
              )}
            </div>

            {tplCompileErrors.length > 0 && (
              <div className="folio-notice folio-notice--error">
                <span className="material-symbols-outlined" aria-hidden="true">error</span>
                <span>
                  {tplCompileErrors
                    .map((e) => (e.line ? `Line ${e.line}: ${e.message}` : e.message))
                    .join(' | ')}
                </span>
              </div>
            )}

            {previewMode === 'preview' ? (
              <div className="template-preview-surface">
                <PdfCanvasPreview
                  pdfUrl={`/api/templates/${previewTpl.template_id}/preview`}
                  revisionKey={previewTpl.previewHash}
                />
              </div>
            ) : (
              <div style={{ blockSize: '56dvh', display: 'flex' }}>
                <LatexEditor
                  value={previewTpl.tex}
                  onChange={(val) => setPreviewTpl({ ...previewTpl, tex: val })}
                  errors={tplCompileErrors}
                />
              </div>
            )}
          </div>
        )}
      </Dialog>

      {/* Rename Template Dialog */}
      <Dialog
        open={renameTarget !== null}
        onClose={() => setRenameTarget(null)}
        title="Rename LaTeX Template"
        subtitle={renameTarget?.filename}
        maxWidth="460px"
        footer={
          <>
            <span />
            <div className="row-wrap" style={{ gap: 'var(--space-sm)' }}>
              <button
                type="button"
                className="folio-btn folio-btn--secondary folio-btn--sm"
                onClick={() => setRenameTarget(null)}
              >
                Cancel
              </button>
              <button
                type="submit"
                form="rename-template-form"
                className="folio-btn folio-btn--primary folio-btn--sm"
                disabled={renaming || !renameValue.trim()}
              >
                {renaming ? 'Renaming...' : 'Rename'}
              </button>
            </div>
          </>
        }
      >
        <form id="rename-template-form" onSubmit={handleConfirmRename}>
          <label className="field">
            <span className="field__label">Template Name</span>
            <input
              type="text"
              className="folio-input"
              autoFocus
              value={renameValue}
              onChange={(e) => setRenameValue(e.target.value)}
            />
          </label>
        </form>
      </Dialog>
    </main>
  );
}
