import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { JDSessionResponse, VerifiedClaim } from '../api/types';
import { useJobStream } from '../api/useJobStream';
import { PdfCanvasPreview } from '../components/builder/PdfCanvasPreview';
import { Dialog } from '../components/ui/Dialog';

interface JdResearchPageProps {
  activeJdId: string | null;
  onJdSelected: (jdId: string) => void;
  onAssembleFromJd: (jdId: string) => void;
  notify: (msg: string) => void;
}

function ClaimCard({ heading, claims }: { heading: string; claims: VerifiedClaim[] }) {
  return (
    <article className="ui-subcard" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
      <h3 className="ui-card__title">{heading}</h3>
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
              <blockquote
                className="mono text-muted"
                style={{
                  margin: '4px 0 0',
                  fontSize: '11px',
                  borderInlineStart: '2px solid var(--color-outline-variant)',
                  paddingInlineStart: '8px',
                }}
              >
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
  const [uploadedFilename, setUploadedFilename] = useState<string | null>(null);
  const [pdfPreviewOpen, setPdfPreviewOpen] = useState(false);
  const [session, setSession] = useState<JDSessionResponse | null>(null);
  const [reqMarkdown, setReqMarkdown] = useState('');
  const [parsing, setParsing] = useState(false);
  const [savingMd, setSavingMd] = useState(false);
  const [researchJobId, setResearchJobId] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);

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
        setUploadedFilename(res.parsed_jd.source_filename || null);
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
      setUploadedFilename(res.parsed_jd.source_filename || null);
      setReqMarkdown(res.requirements_spec?.rendered_markdown || '');
      onJdSelected(res.parsed_jd.jd_id);
      notify('JD parsed successfully.');
    } catch (err) {
      notify(err instanceof Error ? err.message : 'JD parsing failed.');
    } finally {
      setParsing(false);
    }
  }

  async function processPdfFile(file: File) {
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      notify('Please select a .pdf file.');
      return;
    }
    setUploadedFilename(file.name);
    setParsing(true);
    try {
      const res = await api.uploadJdPdf(file);
      setSession(res);
      setRawText(res.parsed_jd.raw_text);
      setUploadedFilename(res.parsed_jd.source_filename || file.name);
      setReqMarkdown(res.requirements_spec?.rendered_markdown || '');
      onJdSelected(res.parsed_jd.jd_id);
      notify(`Parsed ${file.name}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'PDF upload failed.');
    } finally {
      setParsing(false);
    }
  }

  async function handlePdfUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    await processPdfFile(file);
    e.target.value = '';
  }

  async function handleRunResearch() {
    const jdId = session?.parsed_jd.jd_id;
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

  const parsed = session?.parsed_jd || null;
  const activePdfName = uploadedFilename || parsed?.source_filename || null;
  const hasUploadedPdf = Boolean(parsed?.source_filename);
  const dossier = session?.research_dossier;
  const statusLabel =
    dossier?.grounding_status === 'verified'
      ? 'Verified'
      : dossier?.grounding_status === 'partially_verified'
      ? 'Partially Verified'
      : 'Unresearched / Insufficient';

  return (
    <main className="ui-page">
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
            className="ui-btn ui-btn--secondary"
            disabled={!session || jobRunning}
            onClick={handleRunResearch}
          >
            <span className="material-symbols-outlined" aria-hidden="true">refresh</span>
            <span>{jobRunning ? 'Researching...' : 'Re-run Research'}</span>
          </button>
          <button
            type="button"
            className="ui-btn ui-btn--primary"
            disabled={parsing}
            onClick={handleGenerateReq}
          >
            Generate requirements.md
          </button>
        </div>
      </div>

      {jobRunning && jobEvent && (
        <div className="ui-card" style={{ gap: 'var(--space-sm)' }}>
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
        {/* Column 1: Target JD + Parsed Summary & Breakdown */}
        <section className="ui-card">
          <header className="ui-card__header">
            <div className="ui-card__title-group">
              <span className="material-symbols-outlined" aria-hidden="true">work_outline</span>
              <h2 className="ui-card__title">Target Job Description</h2>
            </div>
            <span className="mono text-muted">{parsing ? 'Parsing...' : parsed ? 'Parsed' : 'Input'}</span>
            {parsing && (
              <div className="card-header-progress" role="progressbar" aria-label="Parsing job description">
                <div className="card-header-progress__bar card-header-progress__bar--indeterminate" />
              </div>
            )}
          </header>

          {/* PDF Upload Dropzone with Uploaded Filename & Preview */}
          <div
            className="dropzone"
            style={dragOver ? { borderColor: 'var(--color-primary)', backgroundColor: 'var(--color-surface-container)' } : undefined}
            onDragOver={(e) => {
              e.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragOver(false);
              const file = e.dataTransfer.files?.[0];
              if (file) void processPdfFile(file);
            }}
          >
            <div className="row-wrap" style={{ gap: 'var(--space-sm)', minInlineSize: 0 }}>
              <span className="material-symbols-outlined text-muted" aria-hidden="true">
                {activePdfName ? 'picture_as_pdf' : 'upload_file'}
              </span>
              <div className="stack-sm" style={{ gap: '1px', minInlineSize: 0 }}>
                <span
                  className={activePdfName ? 'mono' : undefined}
                  style={{
                    fontSize: 'var(--text-label-md)',
                    fontWeight: 600,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                    maxInlineSize: '185px',
                  }}
                  title={activePdfName || 'Upload JD PDF'}
                >
                  {activePdfName || 'Upload JD PDF'}
                </span>
                <span className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
                  {activePdfName ? 'PDF uploaded · Drop or replace' : 'Drop a PDF or browse local files'}
                </span>
              </div>
            </div>
            <div className="row-wrap" style={{ gap: '6px', flexShrink: 0 }}>
              {hasUploadedPdf && parsed && (
                <button
                  type="button"
                  className="ui-btn ui-btn--secondary ui-btn--sm"
                  onClick={() => setPdfPreviewOpen(true)}
                  title="Preview uploaded JD PDF"
                >
                  Preview
                </button>
              )}
              <label className="ui-btn ui-btn--secondary ui-btn--sm" style={{ cursor: 'pointer' }}>
                {activePdfName ? 'Replace' : 'Choose PDF'}
                <input type="file" accept=".pdf" className="sr-only" onChange={handlePdfUpload} />
              </label>
            </div>
          </div>

          <label className="field">
            <span className="field__label">JD Source URL</span>
            <input
              type="url"
              className="ui-input mono"
              placeholder="https://company.com/jobs/..."
              value={sourceUrl}
              onChange={(e) => setSourceUrl(e.target.value)}
            />
          </label>

          <label className="field">
            <span className="field__label">Raw JD Text</span>
            <textarea
              rows={7}
              className="ui-textarea"
              placeholder="Paste the full job description text here (or upload a PDF above)..."
              value={rawText}
              onChange={(e) => setRawText(e.target.value)}
            />
          </label>

          <button type="button" className="ui-btn ui-btn--secondary" disabled={parsing} onClick={handleParse}>
            {parsing ? 'Parsing JD...' : 'Parse JD'}
          </button>

          {parsed?.parse_warnings && parsed.parse_warnings.length > 0 && (
            <div className="ui-notice ui-notice--error">
              <span className="material-symbols-outlined" aria-hidden="true">warning</span>
              <span>{parsed.parse_warnings.join(' · ')}</span>
            </div>
          )}

          {/* Key Summary — Important Stuff */}
          {parsed && (parsed.summary || (parsed.key_takeaways && parsed.key_takeaways.length > 0)) && (
            <div className="ui-subcard" style={{ gap: 'var(--space-xs)' }}>
              <strong style={{ fontSize: 'var(--text-label-lg)' }}>Important Summary</strong>
              {parsed.summary && (
                <p style={{ fontSize: 'var(--text-body-sm)', lineHeight: 1.5 }}>{parsed.summary}</p>
              )}
              {parsed.key_takeaways && parsed.key_takeaways.length > 0 && (
                <ul className="bullet-list" style={{ marginBlockStart: '4px' }}>
                  {parsed.key_takeaways.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* Structured Parsed Breakdown */}
          {parsed && (
            <div className="ui-subcard" style={{ gap: 'var(--space-sm)' }}>
              <div className="row-between">
                <strong style={{ fontSize: 'var(--text-label-lg)' }}>Parsed Details</strong>
                {parsed.seniority && parsed.seniority !== 'unknown' && (
                  <span className="ui-badge mono">{parsed.seniority}</span>
                )}
              </div>

              <div className="stack-sm" style={{ gap: '4px', fontSize: 'var(--text-body-sm)' }}>
                <div>
                  <span className="text-muted">Company: </span>
                  <strong>{parsed.company_name || 'Not detected'}</strong>
                </div>
                <div>
                  <span className="text-muted">Role: </span>
                  <strong>{parsed.role_title || 'Not detected'}</strong>
                </div>
                {parsed.location && (
                  <div>
                    <span className="text-muted">Location: </span>
                    <span>{parsed.location}</span>
                  </div>
                )}
              </div>

              {parsed.target_domains.length > 0 && (
                <div className="stack-sm" style={{ gap: '4px' }}>
                  <span className="text-muted" style={{ fontSize: 'var(--text-label-md)' }}>Target Domains</span>
                  <div className="row-wrap">
                    {parsed.target_domains.map((d) => (
                      <span key={d} className="ui-badge ui-badge--strong">{d}</span>
                    ))}
                  </div>
                </div>
              )}

              {parsed.required_skills.length > 0 && (
                <div className="stack-sm" style={{ gap: '4px' }}>
                  <span className="text-muted" style={{ fontSize: 'var(--text-label-md)' }}>Required Skills</span>
                  <div className="row-wrap">
                    {parsed.required_skills.map((s) => (
                      <span key={s} className="ui-badge mono">{s}</span>
                    ))}
                  </div>
                </div>
              )}

              {parsed.preferred_skills.length > 0 && (
                <div className="stack-sm" style={{ gap: '4px' }}>
                  <span className="text-muted" style={{ fontSize: 'var(--text-label-md)' }}>Preferred Skills</span>
                  <div className="row-wrap">
                    {parsed.preferred_skills.map((s) => (
                      <span key={s} className="ui-badge mono">{s}</span>
                    ))}
                  </div>
                </div>
              )}

              {parsed.emphasized_metrics.length > 0 && (
                <div className="stack-sm" style={{ gap: '4px' }}>
                  <span className="text-muted" style={{ fontSize: 'var(--text-label-md)' }}>Emphasized Metrics</span>
                  <div className="row-wrap">
                    {parsed.emphasized_metrics.map((m) => (
                      <span key={m} className="ui-badge">{m}</span>
                    ))}
                  </div>
                </div>
              )}

              {parsed.responsibilities && parsed.responsibilities.length > 0 && (
                <details>
                  <summary className="text-muted" style={{ fontSize: 'var(--text-label-md)', cursor: 'pointer' }}>
                    Key Responsibilities ({parsed.responsibilities.length})
                  </summary>
                  <ul className="bullet-list" style={{ marginBlockStart: '6px' }}>
                    {parsed.responsibilities.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          )}
        </section>

        {/* Column 2: Grounded Company Research */}
        <section className="ui-card">
          <header className="ui-card__header">
            <div className="ui-card__title-group">
              <span className="material-symbols-outlined" aria-hidden="true">fact_check</span>
              <h2 className="ui-card__title">
                {parsed?.company_name ? `${parsed.company_name} Research` : 'Company Research'}
              </h2>
            </div>
            <span className="ui-badge">{statusLabel}</span>
          </header>

          <div className="ui-notice">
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
        <section className="ui-card">
          <header className="ui-card__header">
            <div className="ui-card__title-group">
              <span className="material-symbols-outlined" aria-hidden="true">markdown</span>
              <h2 className="ui-card__title mono">requirements.md</h2>
            </div>
            <span className="text-muted tabular" style={{ fontSize: 'var(--text-label-md)' }}>
              {session?.requirements_spec?.criteria_count ?? 0} criteria
            </span>
          </header>

          <textarea
            aria-label="requirements.md editor"
            rows={18}
            className="ui-textarea ui-textarea--mono"
            placeholder="# Target: Company — Role\n\nParse a JD to compile requirements.md..."
            value={reqMarkdown}
            onChange={(e) => setReqMarkdown(e.target.value)}
          />

          <div className="row-wrap" style={{ gap: 'var(--space-sm)' }}>
            <button
              type="button"
              className="ui-btn ui-btn--secondary ui-btn--sm"
              disabled={!session || savingMd}
              onClick={handleSaveMarkdown}
            >
              {savingMd ? 'Saving...' : 'Save Edits'}
            </button>
            <button
              type="button"
              className="ui-btn ui-btn--primary ui-btn--sm"
              disabled={!session}
              onClick={() => session && onAssembleFromJd(session.parsed_jd.jd_id)}
            >
              Assemble Resume
            </button>
          </div>

          <footer className="ui-card__footer">
            <span className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
              {session?.requirements_spec?.user_edited ? 'Edited manually · Synced' : 'Synced with Resume Builder'}
            </span>
            <span className="material-symbols-outlined" aria-hidden="true">check_circle</span>
          </footer>
        </section>
      </div>

      {/* Uploaded JD PDF Preview Dialog */}
      <Dialog
        open={pdfPreviewOpen && Boolean(parsed?.jd_id)}
        onClose={() => setPdfPreviewOpen(false)}
        title={activePdfName || 'Uploaded JD PDF'}
        subtitle="Original uploaded job description PDF"
        maxWidth="860px"
      >
        {parsed && (
          <div className="template-preview-surface">
            <PdfCanvasPreview pdfUrl={`/api/jds/${parsed.jd_id}/pdf`} revisionKey={parsed.jd_id} />
          </div>
        )}
      </Dialog>
    </main>
  );
}
