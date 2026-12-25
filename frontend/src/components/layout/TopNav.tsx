export type WorkspaceTab = 'builder' | 'research' | 'projects' | 'profile' | 'archive';

interface TopNavProps {
  activeTab: WorkspaceTab;
  onSelectTab: (tab: WorkspaceTab) => void;
  onExportPdf: () => void;
  canExport: boolean;
  onOpenLlmModal: () => void;
  resolvedProvider?: string | null;
}

const NAV_ITEMS: { id: WorkspaceTab; label: string }[] = [
  { id: 'builder', label: 'Resume Builder' },
  { id: 'research', label: 'JD & Research' },
  { id: 'projects', label: 'Projects DB' },
  { id: 'profile', label: 'Profile & Sources' },
  { id: 'archive', label: 'Resumes Archive' },
];

export function TopNav({
  activeTab,
  onSelectTab,
  onExportPdf,
  canExport,
  onOpenLlmModal,
  resolvedProvider,
}: TopNavProps) {
  return (
    <header className="folio-topbar">
      <div className="folio-topbar__inner">
        <div className="folio-topbar__left">
          <div className="folio-brand">
            <div className="folio-brand__mark" aria-hidden="true">
              <span className="material-symbols-outlined">article</span>
            </div>
            <span className="folio-brand__name">resume it</span>
          </div>

          <nav aria-label="Workspace pages">
            <div role="tablist" aria-label="Workspace pages" className="folio-nav-tabs">
              {NAV_ITEMS.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === item.id}
                  className="folio-nav-tab"
                  onClick={() => onSelectTab(item.id)}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </nav>
        </div>

        <div className="folio-topbar__right">
          <button
            type="button"
            className="folio-btn folio-btn--ghost folio-btn--sm"
            onClick={onOpenLlmModal}
            title="Configure LLM & search providers"
          >
            <span className="material-symbols-outlined" aria-hidden="true">tune</span>
            <span className="mono">{resolvedProvider || 'offline'}</span>
          </button>
          <button
            type="button"
            className="folio-btn folio-btn--primary"
            disabled={!canExport}
            onClick={onExportPdf}
          >
            Export PDF
          </button>
        </div>
      </div>
    </header>
  );
}
