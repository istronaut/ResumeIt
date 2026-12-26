import { useEffect, useRef, type ReactNode } from 'react';

interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  children: ReactNode;
  footer?: ReactNode;
  maxWidth?: string;
}

export function Dialog({ open, onClose, title, subtitle, children, footer, maxWidth }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) {
      el.showModal();
    } else if (!open && el.open) {
      el.close();
    }
  }, [open]);

  return (
    <dialog
      ref={ref}
      className="ui-dialog"
      style={maxWidth ? { inlineSize: `min(${maxWidth}, calc(100vw - 2rem))` } : undefined}
      onClose={onClose}
      onClick={(e) => {
        if (e.target === ref.current) {
          onClose();
        }
      }}
    >
      <header className="ui-dialog__header">
        <div className="stack-sm" style={{ gap: '2px' }}>
          <h2 className="ui-dialog__title">{title}</h2>
          {subtitle && <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>{subtitle}</p>}
        </div>
        <button
          type="button"
          className="ui-btn ui-btn--ghost ui-btn--icon"
          aria-label="Close modal"
          onClick={onClose}
        >
          <span className="material-symbols-outlined" aria-hidden="true">close</span>
        </button>
      </header>
      <div className="ui-dialog__body">{children}</div>
      {footer && <footer className="ui-dialog__footer">{footer}</footer>}
    </dialog>
  );
}
