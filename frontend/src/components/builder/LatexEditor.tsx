import { useEffect, useRef } from 'react';
import { EditorState } from '@codemirror/state';
import { EditorView, lineNumbers, highlightActiveLine, keymap } from '@codemirror/view';
import { defaultKeymap, history, historyKeymap } from '@codemirror/commands';
import { linter, type Diagnostic } from '@codemirror/lint';
import type { CompilationLogError } from '../../api/types';

interface LatexEditorProps {
  value: string;
  onChange: (next: string) => void;
  errors: CompilationLogError[];
}

export function LatexEditor({ value, onChange, errors }: LatexEditorProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef<EditorView | null>(null);
  const onChangeRef = useRef(onChange);
  const errorsRef = useRef(errors);

  onChangeRef.current = onChange;
  errorsRef.current = errors;

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    const diagLinter = linter((view) => {
      const diags: Diagnostic[] = [];
      const doc = view.state.doc;
      for (const err of errorsRef.current) {
        if (!err.line || err.line < 1 || err.line > doc.lines) continue;
        const line = doc.line(err.line);
        diags.push({
          from: line.from,
          to: line.to,
          severity: 'error',
          message: err.message,
        });
      }
      return diags;
    });

    const theme = EditorView.theme({
      '&': { backgroundColor: 'var(--color-surface-lowest)', color: 'var(--color-on-surface)' },
      '.cm-content': { fontFamily: 'var(--font-mono)', fontSize: '13px', lineHeight: '1.55', padding: '12px 0' },
      '.cm-gutters': {
        backgroundColor: 'var(--color-surface-low)',
        color: 'var(--color-on-surface-variant)',
        borderRight: '1px solid var(--color-surface-highest)',
      },
      '.cm-activeLine': { backgroundColor: 'var(--color-surface-low)' },
    });

    const state = EditorState.create({
      doc: value,
      extensions: [
        lineNumbers(),
        highlightActiveLine(),
        history(),
        EditorView.lineWrapping,
        keymap.of([...defaultKeymap, ...historyKeymap]),
        diagLinter,
        theme,
        EditorView.updateListener.of((update) => {
          if (update.docChanged) {
            onChangeRef.current(update.state.doc.toString());
          }
        }),
      ],
    });

    const view = new EditorView({ state, parent: host });
    viewRef.current = view;

    return () => {
      view.destroy();
      viewRef.current = null;
    };
  }, []);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    const current = view.state.doc.toString();
    if (current !== value) {
      view.dispatch({
        changes: { from: 0, to: current.length, insert: value },
      });
    }
  }, [value]);

  return <div ref={hostRef} className="cm-host" aria-label="LaTeX source code editor" />;
}
