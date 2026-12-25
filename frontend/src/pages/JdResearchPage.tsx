import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { JDSessionResponse, VerifiedClaim } from '../api/types';
import { useJobStream } from '../api/useJobStream';

interface JdResearchPageProps {
  activeJdId: string | null;
  onJdSelected: (jdId: string) => void;
  onAssembleFromJd: (jdId: string) => void;
  notify: (msg: string) => void;
}

function ClaimCard({ heading, claims }: { heading: string; claims: VerifiedClaim[] }) {
  return (
    <article className="folio-subcard" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
      <h3 className="folio-card__title">{heading}</h3>
      {claims.length === 0 ? (
        <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
          No verified public source found for this section. Unverified claims are omitted.
        </p>
      ) : (
        claims.map((c) => (
          <div key={c.claim_id} className="stack-sm" style={{ gap: '4px', marginBlockStart: '6px' }}>
            <a
              href={c.source_url}
              target="_blank"
              rel="noreferrer"
              className="mono text-muted"
              style={{ fontSize: '11.5px', textDecoration: 'underline' }}
            >
              Source: {c.source_display}
            </a>
            <p style={{ fontSize: 'var(--text-body-sm)', lineHeight: 1.5 }}>{c.claim_text}</p>
            <details>
              <summary className="text-muted" style={{ fontSize: '11.5px', cursor: 'pointer' }}>
                Verified quote
              </summary>
              <blockquote className="mono text-muted" style={{ margin: '4px 0 0', fontSize: '11px', borderInlineStart: '2px solid var(--color-outline-variant)', paddingInlineStart: '8px' }}>
                “{c.exact_quote}”
              </blockquote>
            </details>
          </div>
        ))
      )}
    </article>
  );
}

export function JdResearchPage({ activeJdId, onJdSelected, onAssembleFromJd, notify }: JdResearchPageProps) {
  const [sourceUrl, setSourceUrl] = useState('');
  const [rawText, setRawText] = useState('');
  const [session, setSession] = useState<JDSessionResponse | null>(null);
  const [reqMarkdown, setReqMarkdown] = useState('');
  const [parsing, setParsing] = useState(false);
  const [savingMd, setSavingMd] = useState(false);
  const [researchJobId, setResearchJobId] = useState<string | null>(null);

  const { event: jobEvent, running: jobRunning } = useJobStream(
    researchJobId,
    async () => {
      if (session?.parsed_jd.jd_id) {
        const refreshed = await api.getJd(session.parsed_jd.jd_id);
        setSession(refreshed);
        setReqMarkdown(refreshed.requirements_spec?.rendered_markdown || '');
      }
      setResearchJobId(null);
      notify('Company research completed.');
    },
    (ev) => {
      setResearchJobId(null);
      notify(ev.error || 'Research job failed.');
    }
  );

  useEffect(() => {
    if (!activeJdId) return;
    api.getJd(activeJdId)
      .then((res) => {
        setSession(res);
        setSourceUrl(res.parsed_jd.source_url || '');
        setRawText(res.parsed_jd.raw_text || '');
        setReqMarkdown(res.requirements_spec?.rendered_markdown || '');
      })
      .catch(() => {});
  }, [activeJdId]);

  async function handleParse() {
    if (!rawText.trim() && !sourceUrl.trim()) {
      notify('Paste raw JD text or provide a JD URL.');
      return;
    }
    setParsing(true);
    try {
      const res = await api.parseJd({ raw_text: rawText, source_url: sourceUrl || undefined });
      setSession(res);
      setRawText(res.parsed_jd.raw_text || rawText);
      setReqMarkdown(res.requirements_spec?.rendered_markdown || '');
      onJdSelected(res.parsed_jd.jd_id);
      notify('JD parsed successfully.');
    } catch (err) {
      notify(err instanceof Error ? err.message : 'JD parsing failed.');
    } finally {
      setParsing(false);
    }
  }

  async function handlePdfUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setParsing(true);
    try {
      const res = await api.uploadJdPdf(file);
      setSession(res);
      setRawText(res.parsed_jd.raw_text);
      setReqMarkdown(res.requirements_spec?.rendered_markdown || '');
      onJdSelected(res.parsed_jd.jd_id);
      notify(`Parsed ${file.name}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'PDF upload failed.');
    } finally {
      setParsing(false);
      e.target.value = '';
    }
  }

  async function handleRunResearch() {
    let jdId = session?.parsed_jd.jd_id;
    if (!jdId) {
      await handleParse();
      return;
    }
    try {
      const { job_id } = await api.runResearch(jdId, true);
      setResearchJobId(job_id);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Could not start research.');
    }
  }

  async function handleGenerateReq() {
    if (!session?.parsed_jd.jd_id) {
      await handleParse();
      return;
    }
    const res = await api.generateRequirements(session.parsed_jd.jd_id);
    setSession((prev) => (prev ? { ...prev, requirements_spec: res.requirements_spec } : prev));
    setReqMarkdown(res.requirements_spec?.rendered_markdown || '');
    notify('Regenerated requirements.md');
  }

  async function handleSaveMarkdown() {
    if (!session?.parsed_jd.jd_id) return;
    setSavingMd(true);
    try {
      const res = await api.saveRequirementsMd(session.parsed_jd.jd_id, reqMarkdown);
      setSession((prev) => (prev ? { ...prev, requirements_spec: res.requirements_spec } : prev));
      notify('Saved edits to requirements.md');
    } finally {
      setSavingMd(false);
    }
  }

  const dossier = session?.research_dossier;
  const statusLabel =
    dossier?.grounding_status === 'verified'
      ? 'Verified'
      : dossier?.grounding_status === 'partially_verified'
      ? 'Partially Verified'
      : 'Unresearched / Insufficient';

  return (
    <main className="folio-page">
      <div className="page-header">
        <div className="page-header__titles">
          <h1 className="page-header__title">JD Parsing &amp; Company Research</h1>
          <p className="page-header__subtitle">
            Extract verified company preferences from retrievable sources and compile <span className="mono">requirements.md</span> without fabrication.
          </p>
        </div>
        <div className="page-header__actions">
          <button
            type="button"
            className="folio-btn folio-btn--secondary"
            disabled={!session || jobRunning}
            onClick={handleRunResearch}
          >
            <span className="material-symbols-outlined" aria-hidden="true">refresh</span>
            <span>{jobRunning ? 'Researching...' : 'Re-run Research'}</span>
          </button>
          <button
            type="button"
            className="folio-btn folio-btn--primary"
            disabled={parsing}
            onClick={handleGenerateReq}
          >
            Generate requirements.md
          </button>
        </div>
      </div>

      {jobRunning && jobEvent && (
        <div className="folio-card" style={{ gap: 'var(--space-sm)' }}>
          <div className="row-between">
            <span style={{ fontSize: 'var(--text-body-sm)', fontWeight: 500 }}>{jobEvent.detail || 'Running grounded web research...'}</span>
            <span className="mono tabular">{jobEvent.progress_pct}%</span>
          </div>
          <div className="progress-bar">
            <div className="progress-bar__fill" style={{ inlineSize: `${jobEvent.progress_pct}%` }} />
          </div>
        </div>
      )}

      <div className="grid-3">
        {/* Column 1: Target JD */}
        <section className="folio-card">
          <header className="folio-card__header">
            <div className="folio-card__title-group">
              <span className="material-symbols-outlined" aria-hidden="true">work_outline</span>
              <h2 className="folio-card__title">Target Job Description</h2>
            </div>
            <span className="mono text-muted">{session ? 'Parsed' : 'Input'}</span>
          </header>

          <label className="dropzone">
            <div className="row-wrap" style={{ gap: 'var(--space-sm)' }}>
              <span className="material-symbols-outlined text-muted" aria-hidden="true">upload_file</span>
              <div className="stack-sm" style={{ gap: '1px' }}>
                <span style={{ fontSize: 'var(--text-label-md)', fontWeight: 500 }}>Upload JD PDF</span>
                <span className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>Select a local PDF file</span>
              </div>
            </div>
            <span className="folio-badge folio-badge--strong">Choose PDF</span>
            <input type="file" accept=".pdf" className="sr-only" onChange={handlePdfUpload} />
          </label>

          <label className="field">
            <span className="field__label">JD Source URL</span>
            <input
              type="url"
              className="folio-input mono"
              placeholder="https://company.com/jobs/..."
              value={sourceUrl}
              onChange={(e) => setSourceUrl(e.target.value)}
            />
          </label>

          <label className="field">
            <span className="field__label">Raw JD Text</span>
            <textarea
              rows={11}
              className="folio-textarea"
              placeholder="Paste the full job description text here..."
              value={rawText}
              onChange={(e) => setRawText(e.target.value)}
            />
          </label>

          <button type="button" className="folio-btn folio-btn--secondary" disabled={parsing} onClick={handleParse}>
            {parsing ? 'Parsing JD...' : 'Parse JD'}
          </button>

          {session?.parsed_jd.parse_warnings && session.parsed_jd.parse_warnings.length > 0 && (
            <div className="folio-notice folio-notice--error">
              <span className="material-symbols-outlined" aria-hidden="true">warning</span>
              <span>{session.parsed_jd.parse_warnings.join(' · ')}</span>
            </div>
          )}

          {session && session.parsed_jd.extracted_tags.length > 0 && (
            <div className="row-wrap" style={{ paddingBlockStart: 'var(--space-xs)', borderBlockStart: '1px solid var(--color-surface-container)' }}>
              <span className="text-muted" style={{ fontSize: 'var(--text-label-md)' }}>Extracted:</span>
              {session.parsed_jd.extracted_tags.map((t) => (
                <span key={t} className="folio-badge mono">{t}</span>
              ))}
            </div>
          )}
        </section>

        {/* Column 2: Grounded Company Research */}
        <section className="folio-card">
          <header className="folio-card__header">
            <div className="folio-card__title-group">
              <span className="material-symbols-outlined" aria-hidden="true">fact_check</span>
              <h2 className="folio-card__title">
                {session?.parsed_jd.company_name ? `${session.parsed_jd.company_name} Research` : 'Company Research'}
              </h2>
            </div>
            <span className="folio-badge">{statusLabel}</span>
          </header>

          <div className="folio-notice">
            <span className="material-symbols-outlined" aria-hidden="true">verified_user</span>
            <span>
              Every preference below is anchored to retrievable public docs with deterministic quote verification. Unverified claims are omitted.
            </span>
          </div>

          {dossier?.notes && <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>{dossier.notes}</p>}

          <div className="stack-md">
            <ClaimCard heading="What they prefer" claims={dossier?.what_they_prefer || []} />
            <ClaimCard heading="Why they prefer it" claims={dossier?.why_they_prefer_it || []} />
            <ClaimCard heading="Profiles that succeed" claims={dossier?.profiles_that_succeed || []} />
          </div>
        </section>

        {/* Column 3: requirements.md */}
        <section className="folio-card">
          <header className="folio-card__header">
            <div className="folio-card__title-group">
              <span className="material-symbols-outlined" aria-hidden="true">markdown</span>
              <h2 className="folio-card__title mono">requirements.md</h2>
            </div>
            <span className="text-muted tabular" style={{ fontSize: 'var(--text-label-md)' }}>
              {session?.requirements_spec?.criteria_count ?? 0} criteria
            </span>
          </header>

          <textarea
            aria-label="requirements.md editor"
            rows={18}
            className="folio-textarea folio-textarea--mono"
            placeholder="# Target: Company — Role\n\nParse a JD to compile requirements.md..."
            value={reqMarkdown}
            onChange={(e) => setReqMarkdown(e.target.value)}
          />

          <div className="row-wrap" style={{ gap: 'var(--space-sm)' }}>
            <button
              type="button"
              className="folio-btn folio-btn--secondary folio-btn--sm"
              disabled={!session || savingMd}
              onClick={handleSaveMarkdown}
            >
              {savingMd ? 'Saving...' : 'Save Edits'}
            </button>
            <button
              type="button"
              className="folio-btn folio-btn--primary folio-btn--sm"
              disabled={!session}
              onClick={() => session && onAssembleFromJd(session.parsed_jd.jd_id)}
            >
              Assemble Resume
            </button>
          </div>

          <footer className="folio-card__footer">
            <span className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
              {session?.requirements_spec?.user_edited ? 'Edited manually · Synced' : 'Synced with Resume Builder'}
            </span>
            <span className="material-symbols-outlined" aria-hidden="true">check_circle</span>
          </footer>
        </section>
      </div>
    </main>
  );
}
