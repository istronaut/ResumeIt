import { useState } from 'react';
import type { AgentDiffProposal } from '../../api/types';

interface ProposalDiffCardProps {
  proposal: AgentDiffProposal;
  onApply: (proposalId: string) => void;
  onDismiss: (proposalId: string) => void;
  busy: boolean;
}

export function ProposalDiffCard({ proposal, onApply, onDismiss, busy }: ProposalDiffCardProps) {
  const [showDiff, setShowDiff] = useState(false);

  return (
    <article className="folio-card" style={{ padding: '12px var(--space-md)', gap: 'var(--space-sm)' }}>
      <header className="stack-sm" style={{ gap: '2px' }}>
        <div className="row-between">
          <h3 className="folio-card__title" style={{ fontSize: 'var(--text-body-md)' }}>{proposal.title}</h3>
          <span className="folio-badge mono">
            {proposal.status === 'pending'
              ? `${proposal.dry_run_compile.page_count ?? 1}p OK`
              : proposal.status}
          </span>
        </div>
        {proposal.verified_source_labels.length > 0 && (
          <p className="text-muted mono" style={{ fontSize: '11.5px' }}>
            Verified from {proposal.verified_source_labels.join(', ')}
          </p>
        )}
      </header>

      <p style={{ fontSize: 'var(--text-body-sm)', lineHeight: 1.45 }}>{proposal.summary}</p>

      {proposal.grounding_warnings.length > 0 && (
        <div className="folio-notice folio-notice--error">
          <span className="material-symbols-outlined" aria-hidden="true">warning</span>
          <span>{proposal.grounding_warnings.join(' · ')}</span>
        </div>
      )}

      {proposal.unified_diff && (
        <div className="stack-sm" style={{ gap: '6px' }}>
          <button
            type="button"
            className="folio-btn folio-btn--ghost folio-btn--sm"
            style={{ alignSelf: 'flex-start', paddingInline: 0 }}
            onClick={() => setShowDiff((v) => !v)}
          >
            <span className="material-symbols-outlined" aria-hidden="true">
              {showDiff ? 'expand_less' : 'difference'}
            </span>
            <span>{showDiff ? 'Hide diff' : 'Inspect LaTeX diff'}</span>
          </button>
          {showDiff && (
            <pre className="diff-block">
              {proposal.unified_diff.split('\n').map((line, idx) => {
                if (line.startsWith('+') && !line.startsWith('+++')) {
                  return <span key={idx} className="diff-line--add">{line}</span>;
                }
                if (line.startsWith('-') && !line.startsWith('---')) {
                  return <span key={idx} className="diff-line--del">{line}</span>;
                }
                return <span key={idx}>{line}{'\n'}</span>;
              })}
            </pre>
          )}
        </div>
      )}

      {proposal.status === 'pending' && (
        <footer className="folio-card__footer" style={{ justifyContent: 'flex-end' }}>
          <button
            type="button"
            className="folio-btn folio-btn--secondary folio-btn--sm"
            disabled={busy}
            onClick={() => onDismiss(proposal.proposal_id)}
          >
            Dismiss
          </button>
          <button
            type="button"
            className="folio-btn folio-btn--primary folio-btn--sm"
            disabled={busy}
            onClick={() => onApply(proposal.proposal_id)}
          >
            Apply to LaTeX
          </button>
        </footer>
      )}
    </article>
  );
}
