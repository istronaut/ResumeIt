import { useCallback, useEffect, useState } from 'react';
import { api } from './api/client';
import type { LatexTemplateManifest, LlmStatus, ResumeBuildRecord } from './api/types';
import { TopNav, type WorkspaceTab } from './components/layout/TopNav';
import { LlmStatusDialog } from './components/ui/LlmStatusDialog';
import { JdResearchPage } from './pages/JdResearchPage';
import { ProfileSourcesPage } from './pages/ProfileSourcesPage';
import { ProjectsDbPage } from './pages/ProjectsDbPage';
import { ResumeBuilderPage } from './pages/ResumeBuilderPage';
import { ResumesArchivePage } from './pages/ResumesArchivePage';

export function App() {
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('builder');
  const [templates, setTemplates] = useState<LatexTemplateManifest[]>([]);
  const [activeResume, setActiveResume] = useState<ResumeBuildRecord | null>(null);
  const [activeJdId, setActiveJdId] = useState<string | null>(null);
  const [llmStatus, setLlmStatus] = useState<LlmStatus | null>(null);
  const [llmModalOpen, setLlmModalOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const notify = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => {
      setToast((prev) => (prev === msg ? null : prev));
    }, 3600);
  }, []);

  const refreshTemplates = useCallback(() => {
    api.listTemplates().then(setTemplates).catch(() => {});
  }, []);

  useEffect(() => {
    refreshTemplates();
    api.getLlmStatus().then(setLlmStatus).catch(() => {});
    api.getLatestResume().then((r) => {
      if (r.resume) {
        setActiveResume(r.resume);
        if (r.resume.jd_id) setActiveJdId(r.resume.jd_id);
      }
    }).catch(() => {});
    api.listJds().then((jds) => {
      if (jds[0]) setActiveJdId((prev) => prev || jds[0].jd_id);
    }).catch(() => {});
  }, [refreshTemplates]);

  async function handleAssembleFromJd(jdId: string) {
    try {
      const defaultTpl = templates.find((t) => t.is_default)?.template_id || templates[0]?.template_id;
      const built = await api.assembleResume({ jd_id: jdId, template_id: defaultTpl });
      setActiveJdId(jdId);
      setActiveResume(built);
      setActiveTab('builder');
      notify(`Assembled ${built.title} (${built.current_version_label})`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to assemble resume.');
    }
  }

  async function handleOpenArchived(resumeId: string) {
    try {
      const rec = await api.getResume(resumeId);
      setActiveResume(rec);
      if (rec.jd_id) setActiveJdId(rec.jd_id);
      setActiveTab('builder');
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Could not open archived resume.');
    }
  }

  function handleExportPdf() {
    if (!activeResume) return;
    window.location.href = `/api/resumes/${activeResume.resume_id}/export`;
  }

  return (
    <div className="app-shell">
      <TopNav
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        onExportPdf={handleExportPdf}
        canExport={Boolean(activeResume?.active_version?.compilation?.pdf_url)}
        onOpenLlmModal={() => setLlmModalOpen(true)}
        resolvedProvider={llmStatus?.resolved_provider}
      />

      {activeTab === 'builder' && (
        <ResumeBuilderPage
          activeResume={activeResume}
          onResumeChange={setActiveResume}
          activeJdId={activeJdId}
          templates={templates}
          onGoToResearch={() => setActiveTab('research')}
          notify={notify}
        />
      )}

      {activeTab === 'research' && (
        <JdResearchPage
          activeJdId={activeJdId}
          onJdSelected={setActiveJdId}
          onAssembleFromJd={handleAssembleFromJd}
          notify={notify}
        />
      )}

      {activeTab === 'projects' && <ProjectsDbPage notify={notify} />}

      {activeTab === 'profile' && (
        <ProfileSourcesPage
          templates={templates}
          onTemplatesChanged={refreshTemplates}
          notify={notify}
        />
      )}

      {activeTab === 'archive' && <ResumesArchivePage onOpenInBuilder={handleOpenArchived} />}

      <LlmStatusDialog
        open={llmModalOpen}
        onClose={() => setLlmModalOpen(false)}
        status={llmStatus}
        onUpdated={setLlmStatus}
      />

      {toast && (
        <div role="status" aria-live="polite" className="toast">
          {toast}
        </div>
      )}
    </div>
  );
}
