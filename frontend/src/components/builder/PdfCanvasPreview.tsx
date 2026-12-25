import { useEffect, useRef, useState } from 'react';
import * as pdfjsLib from 'pdfjs-dist';
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';

pdfjsLib.GlobalWorkerOptions.workerSrc = workerUrl;

interface PdfCanvasPreviewProps {
  pdfUrl: string;
  revisionKey: string;
}

export function PdfCanvasPreview({ pdfUrl, revisionKey }: PdfCanvasPreviewProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [pageCount, setPageCount] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function render() {
      setError(null);
      const container = containerRef.current;
      if (!container) return;
      container.innerHTML = '';

      try {
        const loadingTask = pdfjsLib.getDocument(`${pdfUrl}${pdfUrl.includes('?') ? '&' : '?'}t=${encodeURIComponent(revisionKey)}`);
        const pdf = await loadingTask.promise;
        if (cancelled) return;
        setPageCount(pdf.numPages);

        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        for (let p = 1; p <= pdf.numPages; p += 1) {
          const page = await pdf.getPage(p);
          if (cancelled) return;
          const baseViewport = page.getViewport({ scale: 1 });
          const targetWidth = 780;
          const scale = (targetWidth / baseViewport.width) * dpr;
          const viewport = page.getViewport({ scale });

          const sheet = document.createElement('article');
          sheet.className = 'paper-sheet';
          const canvas = document.createElement('canvas');
          canvas.width = Math.floor(viewport.width);
          canvas.height = Math.floor(viewport.height);
          canvas.setAttribute('aria-label', `Resume page ${p} of ${pdf.numPages}`);
          const ctx = canvas.getContext('2d');
          if (ctx) {
            await page.render({ canvasContext: ctx, viewport }).promise;
          }
          sheet.appendChild(canvas);
          container.appendChild(sheet);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Unable to render compiled PDF.');
        }
      }
    }
    render();
    return () => {
      cancelled = true;
    };
  }, [pdfUrl, revisionKey]);

  return (
    <div className="stack-md" style={{ inlineSize: '100%', alignItems: 'center' }}>
      {error && (
        <div className="folio-notice folio-notice--error" style={{ maxInlineSize: '780px', inlineSize: '100%' }}>
          <span className="material-symbols-outlined" aria-hidden="true">error</span>
          <span>{error}</span>
        </div>
      )}
      <div ref={containerRef} className="stack-lg" style={{ inlineSize: '100%', alignItems: 'center' }} />
      {pageCount > 1 && (
        <div className="folio-notice folio-notice--error" style={{ maxInlineSize: '780px', inlineSize: '100%' }}>
          <span className="material-symbols-outlined" aria-hidden="true">warning</span>
          <span>Document spans {pageCount} pages. Ask Resume Agent or edit LaTeX Code to fit on 1 page.</span>
        </div>
      )}
    </div>
  );
}
