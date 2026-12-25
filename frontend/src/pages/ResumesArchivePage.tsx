import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { ArchiveEntry } from '../api/types';
import { Dialog } from '../components/ui/Dialog';

interface ResumesArchivePageProps {
  onOpenInBuilder: (resumeId: string) => void;
}

export function ResumesArchivePage({ onOpenInBuilder }: ResumesArchivePageProps) {
  const [query, setQuery] = useState('');
  const [entries, setEntries] = useState<ArchiveEntry[]>([]);
  const [snapshotModal, setSnapshotModal] = useState<{ title: string; version: string; raw: string; reqMd: string } | null>(null);

  useEffect(() => {
    api.listArchive(query).then(setEntries).catch(() => {});
  }, [query]);

  async function openSnapshot(entry: ArchiveEntry) {
    const res = await api.getJdSnapshot(entry.resume_id);
    const snap = res.jd_snapshot as { raw_text?: string; requirements_md?: string };
    setSnapshotModal({
      title: res.title,
      version: res.version_label,
      raw: snap.raw_text || '(No raw JD stored)',
      reqMd: snap.requirements_md || '(No requirements.md stored)',
    });
  }

  return (
    <main className="folio-page">
      <div className="page-header">
        <div className="page-header__titles">
          <h1 className="page-header__title">Resumes Archive</h1>
          <p className="page-header__subtitle">
            Previously assembled resumes stored alongside their target job descriptions, templates, and LaTeX snapshots.
          </p>
        </div>

        <label className="input-with-icon" style={{ maxInlineSize: '20rem' }}>
          <span className="sr-only">Search archived resumes</span>
          <span className="material-symbols-outlined" aria-hidden="true">search</span>
          <input
            type="text"
            className="folio-input"
            placeholder="Filter by company or role..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
      </div>

      {entries.length === 0 ? (
        <div className="folio-card">
          <p className="text-muted">No archived resumes yet. Assemble your first resume in Resume Builder.</p>
        </div>
      ) : (
        <div className="grid-2">
          {entries.map((entry, idx) => (
            <article key={entry.resume_id} className="folio-card folio-card--stretch">
              <div className="stack-md">
                <header className="folio-card__header" style={{ alignItems: 'flex-start' }}>
                  <div className="stack-sm" style={{ gap: '2px' }}>
                    <h2 className="folio-card__title">{entry.title}</h2>
                    <p className="text-muted tabular" style={{ fontSize: 'var(--text-body-sm)' }}>
                      {entry.updated_at.slice(0, 10)} · Template: {entry.template_name} · {entry.page_count} Page
                    </p>
                  </div>
                  <span className="mono text-muted">{entry.version_label}</span>
                </header>

                <div className="folio-subcard">
                  <div className="row-between">
                    <span style={{ fontSize: 'var(--text-label-md)', fontWeight: 500 }}>Stored JD &amp; requirements.md</span>
                    <span className="mono text-muted">{entry.source_display}</span>
                  </div>
                  <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)', lineHeight: 1.45 }}>
                    {entry.included_projects.length > 0 ? `Included: ${entry.included_projects.join(', ')}. ` : ''}
                    {entry.jd_excerpt}
                  </p>
                </div>
              </div>

              <footer className="folio-card__footer">
                <div className="row-wrap" style={{ gap: '6px' }}>
                  <button type="button" className="folio-btn folio-btn--secondary folio-btn--sm" onClick={() => openSnapshot(entry)}>
                    View JD
                  </button>
                  <a
                    href={`/api/resumes/${entry.resume_id}/export`}
                    className="folio-btn folio-btn--secondary folio-btn--sm"
                    style={{ textDecoration: 'none' }}
                  >
                    Download PDF
                  </a>
                </div>
                <button
                  type="button"
                  className={`folio-btn folio-btn--sm ${idx === 0 ? 'folio-btn--primary' : 'folio-btn--secondary'}`}
                  onClick={() => onOpenInBuilder(entry.resume_id)}
                >
                  Open in Builder
                </button>
              </footer>
            </article>
          ))}
        </div>
      )}

      <Dialog
        open={snapshotModal !== null}
        onClose={() => setSnapshotModal(null)}
        title={snapshotModal ? `${snapshotModal.title} (${snapshotModal.version})` : ''}
        subtitle="Immutable snapshot captured when this resume version was assembled."
        maxWidth="740px"
      >
        <h3 className="folio-card__title">requirements.md</h3>
        <pre className="code-pre">{snapshotModal?.reqMd}</pre>
        <h3 className="folio-card__title" style={{ marginBlockStart: 'var(--space-sm)' }}>Stored Raw JD</h3>
        <pre className="code-pre" style={{ maxBlockSize: '260px', overflowY: 'auto' }}>{snapshotModal?.raw}</pre>
      </Dialog>
    </main>
  );
}
