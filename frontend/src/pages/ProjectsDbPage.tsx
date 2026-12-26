import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { ManualProjectInput, ProjectIndexRecord } from '../api/types';
import { useJobStream } from '../api/useJobStream';
import { Dialog } from '../components/ui/Dialog';

const DOMAINS = ['All', 'Backend', 'Frontend', 'AI', 'DevOps', 'Cloud', 'Game'];
const EDITABLE_DOMAINS = ['Backend', 'Frontend', 'AI', 'DevOps', 'Cloud', 'Systems', 'Data', 'Game'];

function KebabIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="currentColor"
      aria-hidden="true"
    >
      <circle cx="12" cy="5" r="1.8" />
      <circle cx="12" cy="12" r="1.8" />
      <circle cx="12" cy="19" r="1.8" />
    </svg>
  );
}

interface ProjectsDbPageProps {
  notify: (msg: string) => void;
}

interface BulletDraft {
  text: string;
  domain: string;
}

export function ProjectsDbPage({ notify }: ProjectsDbPageProps) {
  const [search, setSearch] = useState('');
  const [domain, setDomain] = useState('All');
  const [items, setItems] = useState<ProjectIndexRecord[]>([]);
  const [counts, setCounts] = useState({ indexed: 0, total: 0 });
  const [scanJobId, setScanJobId] = useState<string | null>(null);
  const [inspectProject, setInspectProject] = useState<ProjectIndexRecord | null>(null);
  const [verifyingId, setVerifyingId] = useState<string | null>(null);
  const [verifyJobId, setVerifyJobId] = useState<string | null>(null);
  const [inspectLoadingId, setInspectLoadingId] = useState<string | null>(null);
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const [cardTagFilter, setCardTagFilter] = useState<Record<string, string | null>>({});

  // Add / Edit Project Modal state
  const [manualOpen, setManualOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingIsManual, setEditingIsManual] = useState(true);
  const [formName, setFormName] = useState('');
  const [formLocator, setFormLocator] = useState('');
  const [formSummary, setFormSummary] = useState('');
  const [formTech, setFormTech] = useState('');
  const [formDomains, setFormDomains] = useState<string[]>(['Backend']);
  const [formBullets, setFormBullets] = useState<BulletDraft[]>([{ text: '', domain: '' }]);
  const [savingManual, setSavingManual] = useState(false);

  async function refresh() {
    try {
      const res = await api.listProjects(search, domain);
      setItems(res.items);
      setCounts(res.counts);
    } catch {
      // ignore initial error
    }
  }

  useEffect(() => {
    void refresh();
  }, [search, domain]);

  useEffect(() => {
    if (!openMenuId) return;
    const handleOutside = () => setOpenMenuId(null);
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpenMenuId(null);
    };
    window.addEventListener('click', handleOutside);
    window.addEventListener('keydown', handleEsc);
    return () => {
      window.removeEventListener('click', handleOutside);
      window.removeEventListener('keydown', handleEsc);
    };
  }, [openMenuId]);

  const { event: scanEvent, running: scanning } = useJobStream(
    scanJobId,
    async (ev) => {
      setScanJobId(null);
      await refresh();
      const ref = ev.result_ref || {};
      notify(`Scan complete: ${ref.scanned ?? 0} updated, ${ref.skipped ?? 0} unchanged.`);
    },
    (ev) => {
      setScanJobId(null);
      notify(ev.error || 'Scan failed.');
    }
  );

  const { event: verifyEvent } = useJobStream(
    verifyJobId,
    async () => {
      const id = verifyingId;
      setVerifyJobId(null);
      setVerifyingId(null);
      await refresh();
      if (id && inspectProject?.project_id === id) {
        const updated = await api.getProject(id);
        setInspectProject(updated);
      }
      notify('Deep code verification complete.');
    },
    (ev) => {
      setVerifyJobId(null);
      setVerifyingId(null);
      notify(ev.error || 'Verification failed.');
    }
  );

  async function handleInspectFiles(proj: ProjectIndexRecord) {
    setInspectLoadingId(proj.project_id);
    try {
      const fresh = await api.getProject(proj.project_id);
      setInspectProject(fresh);
    } catch {
      setInspectProject(proj);
    } finally {
      setInspectLoadingId(null);
    }
  }

  async function handleScan() {
    try {
      const { job_id } = await api.scanProjects(false, true);
      setScanJobId(job_id);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Could not start scan.');
    }
  }

  async function handleVerifySingle(projectId: string) {
    setVerifyingId(projectId);
    const { job_id } = await api.verifyProject(projectId);
    setVerifyJobId(job_id);
  }

  function openAddManualModal() {
    setEditingId(null);
    setEditingIsManual(true);
    setFormName('');
    setFormLocator('');
    setFormSummary('');
    setFormTech('');
    setFormDomains(['Backend']);
    setFormBullets([{ text: '', domain: '' }]);
    setManualOpen(true);
  }

  function openEditProjectModal(proj: ProjectIndexRecord) {
    const isManual = proj.index_status === 'manual' || proj.source?.type === 'manual';
    setEditingId(proj.project_id);
    setEditingIsManual(isManual);
    setFormName(proj.name);
    setFormLocator(proj.display_locator);
    setFormSummary(proj.stage1_readme?.summary || '');
    setFormTech(proj.tech_stack.join(', '));
    setFormDomains(proj.domains.length ? proj.domains : ['Backend']);
    setFormBullets(
      proj.stage3_bullets.length
        ? proj.stage3_bullets.map((b) => ({ text: b.text, domain: b.domain_tags[0] || '' }))
        : [{ text: '', domain: '' }]
    );
    setManualOpen(true);
  }

  function toggleFormDomain(dom: string) {
    setFormDomains((prev) =>
      prev.includes(dom)
        ? prev.length > 1
          ? prev.filter((d) => d !== dom)
          : prev
        : [...prev, dom]
    );
  }

  async function handleSaveManualProject() {
    const cleanName = formName.trim();
    if (!cleanName) {
      notify('Project name is required.');
      return;
    }
    const bullets = formBullets
      .map((b) => ({
        text: b.text.trim(),
        domain_tags: b.domain ? [b.domain] : formDomains.slice(0, 2),
      }))
      .filter((b) => b.text.length > 0);

    if (bullets.length === 0 && !formSummary.trim()) {
      notify('Add at least one resume bullet or a short summary.');
      return;
    }

    const payload: ManualProjectInput = {
      name: cleanName,
      display_locator: formLocator.trim() || undefined,
      repo_url: formLocator.trim().startsWith('http') ? formLocator.trim() : undefined,
      summary: formSummary.trim(),
      tech_stack: formTech
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
      domains: formDomains,
      bullets,
    };

    setSavingManual(true);
    try {
      if (editingId) {
        await api.updateManualProject(editingId, payload);
        notify(`Updated ${cleanName}`);
      } else {
        await api.createManualProject(payload);
        notify(`Added ${cleanName} to Projects DB`);
      }
      setManualOpen(false);
      await refresh();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to save project.');
    } finally {
      setSavingManual(false);
    }
  }

  async function handleDeleteProject(proj: ProjectIndexRecord) {
    try {
      await api.deleteProject(proj.project_id);
      if (inspectProject?.project_id === proj.project_id) {
        setInspectProject(null);
      }
      await refresh();
      notify(`Deleted ${proj.name}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to delete project.');
    }
  }

  return (
    <main className="folio-page">
      <div className="page-header">
        <div className="page-header__titles">
          <h1 className="page-header__title">Projects DB</h1>
          <p className="page-header__subtitle">
            Verified knowledge base of README scans, code implementations, manual entries, and domain-tagged resume bullets.
          </p>
        </div>
        <div className="page-header__actions">
          <span className="folio-badge mono tabular">
            {counts.indexed} projects indexed · {counts.total} total projects
          </span>
          <button type="button" className="folio-btn folio-btn--secondary" disabled={scanning} onClick={handleScan}>
            <span className="material-symbols-outlined" aria-hidden="true">sync</span>
            <span>{scanning ? 'Scanning...' : 'Scan Changed Repos'}</span>
          </button>
          <button type="button" className="folio-btn folio-btn--primary" onClick={openAddManualModal}>
            <span className="material-symbols-outlined" aria-hidden="true">add</span>
            <span>Add Project</span>
          </button>
        </div>
      </div>

      {scanning && scanEvent && (
        <div className="folio-card" style={{ gap: 'var(--space-sm)' }}>
          <div className="row-between">
            <span style={{ fontSize: 'var(--text-body-sm)' }}>
              {scanEvent.current_item ? `${scanEvent.current_item}: ` : ''}
              {scanEvent.detail || 'Indexing repositories...'}
            </span>
            <span className="mono tabular">{scanEvent.progress_pct}%</span>
          </div>
          <div className="progress-bar">
            <div className="progress-bar__fill" style={{ inlineSize: `${scanEvent.progress_pct}%` }} />
          </div>
        </div>
      )}

      <div className="row-between" style={{ flexWrap: 'wrap', gap: 'var(--space-md)' }}>
        <label className="input-with-icon">
          <span className="sr-only">Filter projects DB</span>
          <span className="material-symbols-outlined" aria-hidden="true">search</span>
          <input
            type="text"
            className="folio-input"
            placeholder="Search repositories, local paths, or bullets..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>

        <div className="row-wrap">
          {DOMAINS.map((d) => (
            <button
              key={d}
              type="button"
              className="folio-chip"
              aria-pressed={domain === d}
              onClick={() => setDomain(d)}
            >
              {d === 'All' ? `All (${counts.total})` : d}
            </button>
          ))}
        </div>
      </div>

      {items.length === 0 ? (
        <div className="folio-card">
          <p className="text-muted">
            No matching projects in Projects DB yet. Click <strong>Add Project</strong> to add one manually, or connect GitHub / a local directory in Profile &amp; Sources and click <strong>Scan Changed Repos</strong>.
          </p>
        </div>
      ) : (
        <div className="grid-2">
          {items.map((proj) => {
            const isManual = proj.index_status === 'manual' || proj.source?.type === 'manual';
            const activeCardTag = cardTagFilter[proj.project_id] || null;
            const cardTags = Array.from(
              new Set([
                ...proj.domains,
                ...proj.stage3_bullets.flatMap((b) => b.domain_tags),
              ])
            );
            const visibleBullets = activeCardTag
              ? proj.stage3_bullets.filter((b) =>
                  b.domain_tags.some((t) => t.toLowerCase() === activeCardTag.toLowerCase())
                )
              : proj.stage3_bullets;

            return (
              <article key={proj.project_id} className="folio-card folio-card--stretch">
                <div className="stack-md">
                  <header className="folio-card__header" style={{ alignItems: 'flex-start' }}>
                    <div className="stack-sm" style={{ gap: '2px', minInlineSize: 0 }}>
                      <div className="row-wrap" style={{ gap: 'var(--space-sm)' }}>
                        <h2 className="folio-card__title">{proj.name}</h2>
                        <span className="mono text-muted">{proj.display_locator}</span>
                      </div>
                      <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
                        {isManual
                          ? 'Manual entry · User-authored'
                          : `${proj.stage1_readme?.has_readme ? 'README.md scanned' : 'Manifest scanned'} · ${
                              proj.stage2_verification?.performed
                                ? proj.stage2_verification.verification_method
                                : 'Pending deep code verification'
                            }`}
                      </p>
                    </div>
                    <div className="row-wrap" style={{ gap: '6px', flexShrink: 0 }}>
                      <span className="folio-badge">
                        {isManual ? 'Manual' : proj.index_status === 'code_verified' ? 'Verified' : 'README'}
                      </span>
                      <div
                        className="folio-menu-wrap"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <button
                          type="button"
                          className="folio-icon-btn"
                          aria-label={`Actions for ${proj.name}`}
                          aria-haspopup="menu"
                          aria-expanded={openMenuId === proj.project_id}
                          onClick={() =>
                            setOpenMenuId((prev) => (prev === proj.project_id ? null : proj.project_id))
                          }
                        >
                          <KebabIcon />
                        </button>
                        {openMenuId === proj.project_id && (
                          <div role="menu" className="folio-menu">
                            <button
                              type="button"
                              role="menuitem"
                              className="folio-menu__item"
                              onClick={() => {
                                setOpenMenuId(null);
                                openEditProjectModal(proj);
                              }}
                            >
                              Edit
                            </button>
                            {!isManual && (
                              <>
                                <button
                                  type="button"
                                  role="menuitem"
                                  className="folio-menu__item"
                                  disabled={verifyingId === proj.project_id}
                                  onClick={() => {
                                    setOpenMenuId(null);
                                    void handleVerifySingle(proj.project_id);
                                  }}
                                >
                                  {verifyingId === proj.project_id ? 'Rescanning...' : 'Rescan & Verify'}
                                </button>
                                <button
                                  type="button"
                                  role="menuitem"
                                  className="folio-menu__item"
                                  onClick={() => {
                                    setOpenMenuId(null);
                                    void handleInspectFiles(proj);
                                  }}
                                >
                                  Inspect Verified Files
                                </button>
                              </>
                            )}
                            <div className="folio-menu__sep" />
                            <button
                              type="button"
                              role="menuitem"
                              className="folio-menu__item folio-menu__item--danger"
                              onClick={() => {
                                setOpenMenuId(null);
                                void handleDeleteProject(proj);
                              }}
                            >
                              Delete
                            </button>
                          </div>
                        )}
                      </div>
                    </div>
                    {(verifyingId === proj.project_id || inspectLoadingId === proj.project_id) && (
                      <div
                        className="card-header-progress"
                        role="progressbar"
                        aria-label={`Updating ${proj.name}`}
                        aria-valuenow={verifyingId === proj.project_id ? verifyEvent?.progress_pct ?? 10 : undefined}
                        aria-valuemin={0}
                        aria-valuemax={100}
                      >
                        {verifyingId === proj.project_id && (verifyEvent?.progress_pct ?? 0) > 5 ? (
                          <div
                            className="card-header-progress__bar"
                            style={{ inlineSize: `${verifyEvent?.progress_pct ?? 10}%` }}
                          />
                        ) : (
                          <div className="card-header-progress__bar card-header-progress__bar--indeterminate" />
                        )}
                      </div>
                    )}
                  </header>

                  <div className="row-wrap" role="group" aria-label={`Filter ${proj.name} bullets by tag`}>
                    {cardTags.map((tag) => {
                      const pressed = activeCardTag === tag;
                      return (
                        <button
                          key={tag}
                          type="button"
                          className="folio-chip folio-chip--sm"
                          aria-pressed={pressed}
                          onClick={() =>
                            setCardTagFilter((prev) => ({
                              ...prev,
                              [proj.project_id]: prev[proj.project_id] === tag ? null : tag,
                            }))
                          }
                        >
                          {tag}
                        </button>
                      );
                    })}
                  </div>

                  {visibleBullets.length === 0 ? (
                    <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
                      No bullets tagged under <strong>{activeCardTag}</strong> yet.
                    </p>
                  ) : (
                    <ul className="bullet-list">
                      {visibleBullets.map((b) => (
                        <li key={b.bullet_id}>
                          {!activeCardTag && cardTags.length > 1 && b.domain_tags[0] && (
                            <strong>[{b.domain_tags[0]}] </strong>
                          )}
                          {b.text}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Add / Edit Project Dialog */}
      <Dialog
        open={manualOpen}
        onClose={() => setManualOpen(false)}
        title={editingId ? 'Edit Project' : 'Add Project to Projects DB'}
        subtitle={
          editingId && !editingIsManual
            ? "Edited bullets are pinned so future repo scans won't overwrite your changes."
            : 'Add or refine project details, tech stack, and domain-tagged resume bullets.'
        }
        maxWidth="680px"
        footer={
          <>
            <span className="mono text-muted">
              {editingId && !editingIsManual ? 'Preserves repo fingerprint · Bullets pinned' : 'Saved to Projects DB · FTS5 searchable'}
            </span>
            <div className="row-wrap" style={{ gap: 'var(--space-sm)' }}>
              <button type="button" className="folio-btn folio-btn--secondary folio-btn--sm" onClick={() => setManualOpen(false)}>
                Cancel
              </button>
              <button
                type="button"
                className="folio-btn folio-btn--primary folio-btn--sm"
                disabled={savingManual}
                onClick={handleSaveManualProject}
              >
                {savingManual ? 'Saving...' : editingId ? 'Save Changes' : 'Add Project'}
              </button>
            </div>
          </>
        }
      >
        <div className="profile-form-grid">
          <label className="field">
            <span className="field__label">Project Name *</span>
            <input
              type="text"
              className="folio-input"
              placeholder="e.g. edge-wasm-router"
              value={formName}
              onChange={(e) => setFormName(e.target.value)}
            />
          </label>
          <label className="field">
            <span className="field__label">Locator / URL (optional)</span>
            <input
              type="text"
              className="folio-input mono"
              placeholder="github.com/you/repo or manual/project"
              value={formLocator}
              onChange={(e) => setFormLocator(e.target.value)}
            />
          </label>
        </div>

        <label className="field">
          <span className="field__label">Tech Stack (comma-separated)</span>
          <input
            type="text"
            className="folio-input"
            placeholder="Rust, Wasmtime, Tokio, GitHub Actions"
            value={formTech}
            onChange={(e) => setFormTech(e.target.value)}
          />
        </label>

        <div className="field">
          <span className="field__label">Domains</span>
          <div className="row-wrap">
            {EDITABLE_DOMAINS.map((dom) => (
              <button
                key={dom}
                type="button"
                className="folio-chip"
                aria-pressed={formDomains.includes(dom)}
                onClick={() => toggleFormDomain(dom)}
              >
                {dom}
              </button>
            ))}
          </div>
        </div>

        <label className="field">
          <span className="field__label">Short Summary (optional)</span>
          <input
            type="text"
            className="folio-input"
            placeholder="One-line overview of what the project does"
            value={formSummary}
            onChange={(e) => setFormSummary(e.target.value)}
          />
        </label>

        <div className="stack-sm">
          <div className="row-between">
            <span className="field__label">Resume Bullets</span>
            <button
              type="button"
              className="folio-btn folio-btn--secondary folio-btn--sm"
              onClick={() => setFormBullets((prev) => [...prev, { text: '', domain: '' }])}
            >
              + Add bullet
            </button>
          </div>
          {formBullets.map((b, idx) => (
            <div key={idx} className="folio-subcard" style={{ gap: 'var(--space-xs)' }}>
              <div className="row-between">
                <select
                  aria-label={`Bullet ${idx + 1} domain tag`}
                  className="folio-select"
                  style={{ inlineSize: 'auto', paddingBlock: '4px', fontSize: 'var(--text-label-md)' }}
                  value={b.domain}
                  onChange={(e) => {
                    const next = [...formBullets];
                    next[idx] = { ...b, domain: e.target.value };
                    setFormBullets(next);
                  }}
                >
                  <option value="">All selected domains</option>
                  {EDITABLE_DOMAINS.map((d) => (
                    <option key={d} value={d}>{d}</option>
                  ))}
                </select>
                {formBullets.length > 1 && (
                  <button
                    type="button"
                    className="folio-btn folio-btn--ghost folio-btn--sm"
                    aria-label="Remove bullet"
                    onClick={() => setFormBullets((prev) => prev.filter((_, i) => i !== idx))}
                  >
                    <span className="material-symbols-outlined" aria-hidden="true">close</span>
                  </button>
                )}
              </div>
              <textarea
                rows={2}
                className="folio-textarea"
                placeholder="Action verb + what you built + verified metric..."
                value={b.text}
                onChange={(e) => {
                  const next = [...formBullets];
                  next[idx] = { ...b, text: e.target.value };
                  setFormBullets(next);
                }}
              />
            </div>
          ))}
        </div>
      </Dialog>

      {/* Inspect Verified Files Drawer/Modal */}
      <Dialog
        open={inspectProject !== null}
        onClose={() => setInspectProject(null)}
        title={inspectProject ? `${inspectProject.name} — Verification Ledger` : ''}
        subtitle={inspectProject?.display_locator}
        maxWidth="760px"
        footer={
          <>
            <span className="mono text-muted">
              {inspectProject?.stage2_verification?.files_inspected.length ?? 0} file(s) inspected (read-only)
            </span>
            <div className="row-wrap">
              <button
                type="button"
                className="folio-btn folio-btn--primary folio-btn--sm"
                disabled={!inspectProject || verifyingId === inspectProject.project_id}
                onClick={() => inspectProject && handleVerifySingle(inspectProject.project_id)}
              >
                {verifyingId === inspectProject?.project_id ? 'Verifying...' : 'Run Deep Code Verification'}
              </button>
            </div>
          </>
        }
      >
        {inspectProject?.stage2_verification?.claims_ledger?.length ? (
          inspectProject.stage2_verification.claims_ledger.map((c) => (
            <div key={c.claim_id} className="folio-subcard">
              <div className="row-between">
                <strong style={{ fontSize: 'var(--text-body-sm)' }}>{c.claim_text}</strong>
                <span className={`folio-badge ${c.status === 'contradicted' ? 'folio-badge--error' : ''}`}>
                  {c.status.replace('_', ' ')}
                </span>
              </div>
              <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>{c.notes}</p>
              {c.evidence.map((ev, i) => (
                <div key={i} className="stack-sm" style={{ gap: '2px', marginBlockStart: '4px' }}>
                  <span className="mono" style={{ fontSize: '11.5px' }}>
                    {ev.path}:{ev.start_line}–{ev.end_line} {ev.symbol ? `(${ev.symbol})` : ''}
                  </span>
                  {ev.snippet && <pre className="code-pre" style={{ padding: '6px 8px', fontSize: '11px' }}>{ev.snippet}</pre>}
                </div>
              ))}
            </div>
          ))
        ) : (
          <p className="text-muted">
            No deep code verification ledger yet. Click <strong>Run Deep Code Verification</strong> to inspect AST symbols and source lines read-only.
          </p>
        )}
      </Dialog>
    </main>
  );
}
