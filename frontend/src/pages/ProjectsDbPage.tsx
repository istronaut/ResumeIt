import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { ProjectIndexRecord } from '../api/types';
import { useJobStream } from '../api/useJobStream';
import { Dialog } from '../components/ui/Dialog';

const DOMAINS = ['All', 'Backend', 'Frontend', 'AI', 'DevOps', 'CI/CD', 'Cloud'];

interface ProjectsDbPageProps {
  notify: (msg: string) => void;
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

  useJobStream(
    verifyJobId,
    async () => {
      const id = verifyingId;
      setVerifyJobId(null);
      setVerifyingId(null);
      await refresh();
      if (id) {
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

  return (
    <main className="folio-page">
      <div className="page-header">
        <div className="page-header__titles">
          <h1 className="page-header__title">Projects DB</h1>
          <p className="page-header__subtitle">
            Verified knowledge base of README scans, code implementations, and domain-tagged resume bullets.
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
            No matching projects indexed yet. Connect GitHub or add a local directory in Profile &amp; Sources, then click <strong>Scan Changed Repos</strong>.
          </p>
        </div>
      ) : (
        <div className="grid-2">
          {items.map((proj) => (
            <article key={proj.project_id} className="folio-card folio-card--stretch">
              <div className="stack-md">
                <header className="folio-card__header" style={{ alignItems: 'flex-start' }}>
                  <div className="stack-sm" style={{ gap: '2px' }}>
                    <div className="row-wrap" style={{ gap: 'var(--space-sm)' }}>
                      <h2 className="folio-card__title">{proj.name}</h2>
                      <span className="mono text-muted">{proj.display_locator}</span>
                    </div>
                    <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
                      {proj.stage1_readme?.has_readme ? 'README.md scanned' : 'Manifest scanned'} ·{' '}
                      {proj.stage2_verification?.performed
                        ? proj.stage2_verification.verification_method
                        : 'Pending deep code verification'}
                    </p>
                  </div>
                  <span className="folio-badge">
                    {proj.index_status === 'code_verified' ? 'Verified' : 'README'}
                  </span>
                </header>

                <div className="row-wrap">
                  {proj.domains.map((d) => (
                    <span key={d} className="folio-badge folio-badge--strong">{d}</span>
                  ))}
                </div>

                <ul className="bullet-list">
                  {proj.stage3_bullets.slice(0, 3).map((b) => (
                    <li key={b.bullet_id}>
                      {proj.domains.length > 1 && b.domain_tags[0] && (
                        <strong>[{b.domain_tags[0]}] </strong>
                      )}
                      {b.text}
                    </li>
                  ))}
                </ul>
              </div>

              <footer className="folio-card__footer">
                <span className="mono text-muted">
                  {proj.stage3_bullets.length} bullets · Read-only
                </span>
                <button
                  type="button"
                  className="folio-btn folio-btn--secondary folio-btn--sm"
                  onClick={() => setInspectProject(proj)}
                >
                  Inspect Verified Files
                </button>
              </footer>
            </article>
          ))}
        </div>
      )}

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
