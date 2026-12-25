import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type {
  AgentChatTurn,
  LatexTemplateManifest,
  ProjectIndexRecord,
  ResumeBuildRecord,
  UserProfile,
} from '../api/types';
import { LatexEditor } from '../components/builder/LatexEditor';
import { PdfCanvasPreview } from '../components/builder/PdfCanvasPreview';
import { ProposalDiffCard } from '../components/builder/ProposalDiffCard';
import { Dialog } from '../components/ui/Dialog';

interface ResumeBuilderPageProps {
  activeResume: ResumeBuildRecord | null;
  onResumeChange: (next: ResumeBuildRecord) => void;
  activeJdId: string | null;
  templates: LatexTemplateManifest[];
  onGoToResearch: () => void;
  notify: (msg: string) => void;
}

export function ResumeBuilderPage({
  activeResume,
  onResumeChange,
  activeJdId,
  templates,
  onGoToResearch,
  notify,
}: ResumeBuilderPageProps) {
  const [viewMode, setViewMode] = useState<'preview' | 'latex'>('preview');
  const [latexDraft, setLatexDraft] = useState('');
  const [unsaved, setUnsaved] = useState(false);
  const [compiling, setCompiling] = useState(false);
  const [assembling, setAssembling] = useState(false);

  const [messages, setMessages] = useState<AgentChatTurn[]>([]);
  const [chatInput, setChatInput] = useState('');
  const [sendingChat, setSendingChat] = useState(false);

  // Modals
  const [projectsOpen, setProjectsOpen] = useState(false);
  const [achievementsOpen, setAchievementsOpen] = useState(false);
  const [allProjects, setAllProjects] = useState<ProjectIndexRecord[]>([]);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [selectedProjIds, setSelectedProjIds] = useState<string[]>([]);
  const [selectedAchIds, setSelectedAchIds] = useState<string[]>([]);
  const [selectedCredIds, setSelectedCredIds] = useState<string[]>([]);
  const [pendingTemplateId, setPendingTemplateId] = useState<string | null>(null);

  const activeVer = activeResume?.active_version || null;

  useEffect(() => {
    if (activeVer) {
      setLatexDraft(activeVer.latex_source);
      setUnsaved(false);
      const projIds = activeVer.selection_snapshot.project_decisions
        .filter((d) => d.status === 'included')
        .map((d) => d.project_id);
      const achIds = activeVer.selection_snapshot.achievement_decisions
        .filter((d) => d.status === 'included')
        .map((d) => d.id);
      const credIds = activeVer.selection_snapshot.credential_decisions
        .filter((d) => d.status === 'included')
        .map((d) => d.id);
      setSelectedProjIds(projIds);
      setSelectedAchIds(achIds);
      setSelectedCredIds(credIds);
    }
  }, [activeVer?.version_id]);

  useEffect(() => {
    if (activeResume?.resume_id) {
      api.getAgentMessages(activeResume.resume_id).then(setMessages).catch(() => {});
    } else {
      setMessages([]);
    }
  }, [activeResume?.resume_id]);

  async function handleAssembleFresh() {
    setAssembling(true);
    try {
      const built = await api.assembleResume({
        jd_id: activeJdId,
        template_id: activeVer?.template_id || templates.find((t) => t.is_default)?.template_id || templates[0]?.template_id,
      });
      onResumeChange(built);
      notify(`Assembled ${built.title} (${built.current_version_label})`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to assemble resume.');
    } finally {
      setAssembling(false);
    }
  }

  async function handleRecompile() {
    if (!activeResume) return;
    setCompiling(true);
    try {
      const updated = await api.compileLatex(activeResume.resume_id, latexDraft);
      onResumeChange(updated);
      setUnsaved(false);
      if (updated.active_version?.compilation?.status === 'success') {
        setViewMode('preview');
        notify(`Compiled ${updated.current_version_label} cleanly.`);
      } else {
        notify('LaTeX compilation reported errors — inspect gutter markers.');
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Compile failed.');
    } finally {
      setCompiling(false);
    }
  }

  async function doTemplateSwitch(templateId: string) {
    if (!activeResume) return;
    setCompiling(true);
    try {
      const updated = await api.switchTemplate(activeResume.resume_id, templateId);
      onResumeChange(updated);
      notify(`Switched template to ${updated.active_version?.template_name || templateId}.`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Template switch failed.');
    } finally {
      setCompiling(false);
      setPendingTemplateId(null);
    }
  }

  function handleTemplateChange(nextId: string) {
    if (!activeResume || !activeVer) return;
    if (nextId === activeVer.template_id) return;
    if (activeVer.latex_dirty_manual_edit || unsaved) {
      setPendingTemplateId(nextId);
    } else {
      void doTemplateSwitch(nextId);
    }
  }

  async function openProjectsModal() {
    try {
      const res = await api.listProjects();
      setAllProjects(res.items);
    } catch {
      setAllProjects([]);
    }
    setProjectsOpen(true);
  }

  async function openAchievementsModal() {
    try {
      const p = await api.getProfile();
      setProfile(p);
    } catch {
      setProfile(null);
    }
    setAchievementsOpen(true);
  }

  async function applySelection() {
    if (!activeResume) return;
    setCompiling(true);
    try {
      const updated = await api.updateSelection(activeResume.resume_id, {
        project_ids: selectedProjIds,
        achievement_ids: selectedAchIds,
        credential_ids: selectedCredIds,
      });
      onResumeChange(updated);
      setProjectsOpen(false);
      setAchievementsOpen(false);
      notify(`Re-assembled ${updated.current_version_label} with updated selection.`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to apply selection.');
    } finally {
      setCompiling(false);
    }
  }

  async function handleCopyLatex() {
    try {
      await navigator.clipboard.writeText(latexDraft);
      notify('Copied LaTeX source to clipboard.');
    } catch {
      notify('Clipboard unavailable.');
    }
  }

  async function handleSendMessage(e: React.FormEvent) {
    e.preventDefault();
    if (!activeResume || !chatInput.trim() || sendingChat) return;
    const text = chatInput.trim();
    setChatInput('');
    setSendingChat(true);
    const optimistic: AgentChatTurn = {
      message_id: `tmp_${Date.now()}`,
      resume_id: activeResume.resume_id,
      role: 'user',
      content: text,
      tool_trace: [],
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimistic]);
    try {
      const reply = await api.sendAgentMessage(activeResume.resume_id, text);
      setMessages((prev) => [...prev, reply]);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Agent request failed.');
    } finally {
      setSendingChat(false);
    }
  }

  async function handleApplyProposal(proposalId: string) {
    if (!activeResume) return;
    setCompiling(true);
    try {
      const updated = await api.applyProposal(activeResume.resume_id, proposalId);
      onResumeChange(updated);
      const refreshedMsgs = await api.getAgentMessages(activeResume.resume_id);
      setMessages(refreshedMsgs);
      notify(`Applied Agent diff → ${updated.current_version_label}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to apply diff.');
    } finally {
      setCompiling(false);
    }
  }

  async function handleDismissProposal(proposalId: string) {
    if (!activeResume) return;
    await api.dismissProposal(activeResume.resume_id, proposalId);
    setMessages((prev) =>
      prev.map((m) =>
        m.proposal?.proposal_id === proposalId
          ? { ...m, proposal: { ...m.proposal, status: 'dismissed' } }
          : m
      )
    );
  }

  const pageCount = activeVer?.compilation?.page_count ?? 0;
  const compileErrors = activeVer?.compilation?.log_errors ?? [];

  return (
    <main className="builder-split">
      {/* Left / Center Pane */}
      <section className="builder-canvas-pane">
        <div className="builder-toolbar">
          <div className="row-wrap" style={{ gap: 'var(--space-sm)' }}>
            <select
              aria-label="Resume template"
              className="folio-select"
              style={{ inlineSize: 'auto', paddingBlock: '5px', fontSize: 'var(--text-label-md)' }}
              value={activeVer?.template_id || templates.find((t) => t.is_default)?.template_id || ''}
              disabled={!activeResume || compiling}
              onChange={(e) => handleTemplateChange(e.target.value)}
            >
              {templates.map((t) => (
                <option key={t.template_id} value={t.template_id}>
                  {t.name}
                </option>
              ))}
            </select>

            {activeVer?.compilation && (
              <span
                className={`folio-badge mono tabular ${
                  activeVer.compilation.status !== 'success' || pageCount > 1 ? 'folio-badge--error' : ''
                }`}
              >
                {activeVer.compilation.status === 'success'
                  ? `${pageCount} ${pageCount === 1 ? 'Page' : 'Pages'}`
                  : `${compileErrors.length} Error${compileErrors.length === 1 ? '' : 's'}`}
              </span>
            )}
          </div>

          <div className="row-wrap" style={{ gap: 'var(--space-sm)' }}>
            <div role="tablist" aria-label="Document view mode" className="segmented">
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === 'preview'}
                className="segmented__btn"
                onClick={() => setViewMode('preview')}
              >
                <span className="material-symbols-outlined" aria-hidden="true">description</span>
                <span>Resume Preview</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === 'latex'}
                className="segmented__btn"
                onClick={() => setViewMode('latex')}
              >
                <span className="material-symbols-outlined" aria-hidden="true">code</span>
                <span>LaTeX Code</span>
              </button>
            </div>

            <button
              type="button"
              className="folio-btn folio-btn--secondary folio-btn--sm"
              disabled={!activeResume}
              onClick={handleCopyLatex}
            >
              <span className="material-symbols-outlined" aria-hidden="true">content_copy</span>
              <span>Copy LaTeX</span>
            </button>

            <a
              href={activeResume ? `/api/resumes/${activeResume.resume_id}/tex` : undefined}
              className="folio-btn folio-btn--secondary folio-btn--sm"
              style={{ textDecoration: 'none', opacity: activeResume ? 1 : 0.5, pointerEvents: activeResume ? 'auto' : 'none' }}
            >
              <span className="material-symbols-outlined" aria-hidden="true">download</span>
              <span>Download .tex</span>
            </a>
          </div>
        </div>

        {!activeResume ? (
          <div className="builder-preview-scroll">
            <div className="empty-state">
              <span className="material-symbols-outlined" style={{ fontSize: '36px' }} aria-hidden="true">description</span>
              <h1 style={{ fontFamily: 'var(--font-headline)', fontSize: 'var(--text-headline-md)' }}>
                No resume assembled yet
              </h1>
              <p className="text-muted" style={{ fontSize: 'var(--text-body-md)' }}>
                Parse a target job description in JD &amp; Research or assemble immediately using your current Profile &amp; Projects DB.
              </p>
              <div className="row-wrap" style={{ justifyContent: 'center', gap: 'var(--space-sm)' }}>
                <button type="button" className="folio-btn folio-btn--secondary" onClick={onGoToResearch}>
                  Open JD &amp; Research
                </button>
                <button type="button" className="folio-btn folio-btn--primary" disabled={assembling} onClick={handleAssembleFresh}>
                  {assembling ? 'Assembling...' : 'Assemble Resume'}
                </button>
              </div>
            </div>
          </div>
        ) : viewMode === 'preview' ? (
          <div className="builder-preview-scroll">
            {compileErrors.length > 0 && (
              <div className="folio-notice folio-notice--error" style={{ maxInlineSize: '780px', inlineSize: '100%' }}>
                <span className="material-symbols-outlined" aria-hidden="true">error</span>
                <div>
                  <strong>Compilation failed:</strong>{' '}
                  {compileErrors.map((e) => (e.line ? `L${e.line}: ${e.message}` : e.message)).join(' · ')}
                </div>
              </div>
            )}
            {activeVer?.compilation?.pdf_url ? (
              <PdfCanvasPreview pdfUrl={activeVer.compilation.pdf_url} revisionKey={activeVer.version_id} />
            ) : null}
          </div>
        ) : (
          <div className="builder-editor-pane">
            <div className="row-between">
              <span className="mono text-muted">
                {activeResume.title} · {activeVer?.version_label}
                {unsaved ? ' · Unsaved edits' : ''}
              </span>
              <button
                type="button"
                className="folio-btn folio-btn--primary folio-btn--sm"
                disabled={compiling}
                onClick={handleRecompile}
              >
                <span className="material-symbols-outlined" aria-hidden="true">play_arrow</span>
                <span>{compiling ? 'Compiling...' : 'Recompile Preview'}</span>
              </button>
            </div>
            {compileErrors.length > 0 && (
              <div className="folio-notice folio-notice--error">
                <span className="material-symbols-outlined" aria-hidden="true">error</span>
                <span>
                  {compileErrors.map((e) => (e.line ? `Line ${e.line}: ${e.message}` : e.message)).join(' | ')}
                </span>
              </div>
            )}
            <LatexEditor
              value={latexDraft}
              onChange={(val) => {
                setLatexDraft(val);
                setUnsaved(val !== (activeVer?.latex_source ?? ''));
              }}
              errors={compileErrors}
            />
          </div>
        )}
      </section>

      {/* Right Pane: Resume Agent */}
      <aside className="agent-pane">
        <div className="agent-pane__header">
          <div className="row-between">
            <div className="folio-card__title-group">
              <span className="material-symbols-outlined" aria-hidden="true">terminal</span>
              <h2 className="folio-card__title">Resume Agent</h2>
            </div>
            {activeResume && (
              <button
                type="button"
                className="folio-btn folio-btn--ghost folio-btn--sm"
                disabled={assembling}
                onClick={handleAssembleFresh}
                title="Re-assemble fresh from active JD"
              >
                Rebuild
              </button>
            )}
          </div>

          <div className="row-wrap" style={{ gap: '6px' }}>
            <span className="folio-badge mono">requirements.md</span>
            <button
              type="button"
              className="folio-btn folio-btn--secondary folio-btn--sm"
              disabled={!activeResume}
              onClick={openProjectsModal}
            >
              <span className="material-symbols-outlined" aria-hidden="true">checklist</span>
              <span className="tabular">Projects ({selectedProjIds.length})</span>
            </button>
            <button
              type="button"
              className="folio-btn folio-btn--secondary folio-btn--sm"
              disabled={!activeResume}
              onClick={openAchievementsModal}
            >
              <span className="material-symbols-outlined" aria-hidden="true">workspace_premium</span>
              <span className="tabular">Achievements ({selectedAchIds.length + selectedCredIds.length})</span>
            </button>
          </div>
        </div>

        <div className="agent-pane__thread">
          {messages.length === 0 ? (
            <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
              Assemble a resume to start editing bullets, swapping verified projects, or tightening layout to 1 page with Resume Agent.
            </p>
          ) : (
            messages.map((m) => (
              <div key={m.message_id} className={`chat-msg ${m.role === 'user' ? 'chat-msg--user' : ''}`}>
                <span className="chat-msg__label">{m.role === 'user' ? 'You' : 'Agent'}</span>
                {m.proposal ? (
                  <ProposalDiffCard
                    proposal={m.proposal}
                    onApply={handleApplyProposal}
                    onDismiss={handleDismissProposal}
                    busy={compiling}
                  />
                ) : (
                  <div className={`chat-msg__bubble ${m.role === 'user' ? 'chat-msg__bubble--user' : 'chat-msg__bubble--assistant'}`}>
                    {m.content}
                  </div>
                )}
              </div>
            ))
          )}
          {sendingChat && (
            <div className="chat-msg">
              <span className="chat-msg__label">Agent</span>
              <div className="chat-msg__bubble chat-msg__bubble--assistant text-muted">
                Checking verified sources &amp; dry-run compiling LaTeX...
              </div>
            </div>
          )}
        </div>

        <form className="agent-pane__composer" onSubmit={handleSendMessage}>
          <label htmlFor="agent-composer" className="sr-only">
            Ask agent to modify resume or LaTeX
          </label>
          <textarea
            id="agent-composer"
            rows={2}
            className="folio-textarea"
            style={{ resize: 'none' }}
            placeholder="Ask agent to edit bullets, swap projects, or adjust LaTeX..."
            value={chatInput}
            disabled={!activeResume || sendingChat}
            onChange={(e) => setChatInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                void handleSendMessage(e);
              }
            }}
          />
          <button
            type="submit"
            className="folio-btn folio-btn--primary folio-btn--icon"
            aria-label="Send instruction to agent"
            disabled={!activeResume || !chatInput.trim() || sendingChat}
          >
            <span className="material-symbols-outlined" aria-hidden="true">arrow_upward</span>
          </button>
        </form>
      </aside>

      {/* Projects Selection Modal */}
      <Dialog
        open={projectsOpen}
        onClose={() => setProjectsOpen(false)}
        title="Select Projects for Resume"
        subtitle="Choose verified projects from Projects DB to include in this tailored resume."
        footer={
          <>
            <span className="mono text-muted tabular">
              {selectedProjIds.length} of {allProjects.length} selected
            </span>
            <div className="row-wrap">
              <button type="button" className="folio-btn folio-btn--secondary folio-btn--sm" onClick={() => setProjectsOpen(false)}>
                Cancel
              </button>
              <button type="button" className="folio-btn folio-btn--primary folio-btn--sm" disabled={compiling} onClick={applySelection}>
                Apply Selection
              </button>
            </div>
          </>
        }
      >
        {allProjects.length === 0 ? (
          <p className="text-muted">No projects indexed yet. Add a local folder or GitHub source and scan in Projects DB.</p>
        ) : (
          allProjects.map((proj) => {
            const checked = selectedProjIds.includes(proj.project_id);
            return (
              <label key={proj.project_id} className="select-row">
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() =>
                    setSelectedProjIds((prev) =>
                      prev.includes(proj.project_id) ? prev.filter((id) => id !== proj.project_id) : [...prev, proj.project_id]
                    )
                  }
                />
                <div className="stack-sm" style={{ flex: 1, gap: '4px' }}>
                  <div className="row-between">
                    <span className="folio-card__title">{proj.name}</span>
                    <div className="row-wrap">
                      {proj.domains.slice(0, 2).map((d) => (
                        <span key={d} className="folio-badge">{d}</span>
                      ))}
                    </div>
                  </div>
                  <span className="mono text-muted">{proj.display_locator}</span>
                  {proj.stage3_bullets[0] && (
                    <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>{proj.stage3_bullets[0].text}</p>
                  )}
                </div>
              </label>
            );
          })
        )}
      </Dialog>

      {/* Achievements & Credentials Modal */}
      <Dialog
        open={achievementsOpen}
        onClose={() => setAchievementsOpen(false)}
        title="Select Achievements & Credentials"
        subtitle="Pick items from Profile & Sources to include in this resume."
        footer={
          <>
            <span className="mono text-muted tabular">
              {selectedAchIds.length + selectedCredIds.length} selected
            </span>
            <div className="row-wrap">
              <button type="button" className="folio-btn folio-btn--secondary folio-btn--sm" onClick={() => setAchievementsOpen(false)}>
                Cancel
              </button>
              <button type="button" className="folio-btn folio-btn--primary folio-btn--sm" disabled={compiling} onClick={applySelection}>
                Apply Selection
              </button>
            </div>
          </>
        }
      >
        {(profile?.credentials || []).map((c) => (
          <label key={c.id} className="select-row">
            <input
              type="checkbox"
              checked={selectedCredIds.includes(c.id)}
              onChange={() =>
                setSelectedCredIds((prev) =>
                  prev.includes(c.id) ? prev.filter((id) => id !== c.id) : [...prev, c.id]
                )
              }
            />
            <div className="stack-sm" style={{ flex: 1, gap: '4px' }}>
              <div className="row-between">
                <span className="folio-card__title">{c.title}</span>
                <span className="folio-badge">{c.type.replace('_', ' ')}</span>
              </div>
              <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>{c.description}</p>
            </div>
          </label>
        ))}
        {(profile?.achievements || []).map((a) => (
          <label key={a.id} className="select-row">
            <input
              type="checkbox"
              checked={selectedAchIds.includes(a.id)}
              onChange={() =>
                setSelectedAchIds((prev) =>
                  prev.includes(a.id) ? prev.filter((id) => id !== a.id) : [...prev, a.id]
                )
              }
            />
            <div className="stack-sm" style={{ flex: 1, gap: '4px' }}>
              <div className="row-between">
                <span className="folio-card__title">{a.title}</span>
                <span className="folio-badge">{a.category.replace('_', '-')}</span>
              </div>
              <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>{a.description}</p>
            </div>
          </label>
        ))}
        {(!profile || (profile.achievements.length === 0 && profile.credentials.length === 0)) && (
          <p className="text-muted">Add achievements or credentials in Profile &amp; Sources first.</p>
        )}
      </Dialog>

      {/* Template Switch Conflict Dialog */}
      <Dialog
        open={pendingTemplateId !== null}
        onClose={() => setPendingTemplateId(null)}
        title="Replace manual LaTeX edits?"
        subtitle="Switching templates regenerates the .tex file from your canonical resume content."
        maxWidth="480px"
        footer={
          <>
            <button type="button" className="folio-btn folio-btn--secondary folio-btn--sm" onClick={() => setPendingTemplateId(null)}>
              Keep Current .tex
            </button>
            <button
              type="button"
              className="folio-btn folio-btn--primary folio-btn--sm"
              onClick={() => pendingTemplateId && void doTemplateSwitch(pendingTemplateId)}
            >
              Switch &amp; Regenerate
            </button>
          </>
        }
      >
        <p style={{ fontSize: 'var(--text-body-md)' }}>
          Your current version remains saved in Resumes Archive, so you can always revert later.
        </p>
      </Dialog>
    </main>
  );
}
