import React, { useEffect, useId, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, X } from 'lucide-react';
import { fetchDocument, fetchPdfPage } from '../services/api';

export function reliableBoxes(location) {
  if (!Array.isArray(location?.boxes)) return [];
  return location.boxes.filter(box => Array.isArray(box) && box.length === 4
    && box.every(value => Number.isFinite(value) && value >= 0 && value <= 1)
    && box[2] > box[0] && box[3] > box[1]);
}

export default function CitationViewer({ citation, onClose }) {
  const dialog = useRef(null);
  const titleId = useId();
  const [page, setPage] = useState(citation.page_number ?? 1);
  const [pageCount, setPageCount] = useState(0);
  const [image, setImage] = useState(null);
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const isPdf = (citation.file_type === 'pdf' || (!citation.file_type && /\.pdf$/i.test(citation.filename)))
    && Number.isInteger(citation.page_number) && citation.page_number > 0;
  const webUrl = citation.source_type === 'web' && /^https:\/\/[^\s]+$/i.test(citation.url) ? citation.url : null;

  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);

  useEffect(() => {
    if (!isPdf) return;
    const controller = new AbortController();
    fetchDocument(citation.document_id, controller.signal)
      .then(data => { if (!controller.signal.aborted) setPageCount(data.page_count); })
      .catch(() => {});
    return () => controller.abort();
  }, [isPdf, citation.document_id]);

  useEffect(() => {
    if (!isPdf) return;
    const controller = new AbortController();
    let url;
    setImage(null);
    setError(null);
    fetchPdfPage(citation.document_id, page, controller.signal).then(blob => {
      if (controller.signal.aborted) return;
      url = URL.createObjectURL(blob);
      setImage({ url, page });
    }).catch(err => {
      if (!controller.signal.aborted) setError({ message: err.message, page });
    });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [isPdf, citation.document_id, page, attempt]);

  const boxes = page === citation.page_number ? reliableBoxes(citation.location) : [];
  return <dialog ref={dialog} aria-labelledby={titleId} onCancel={event => { event.preventDefault(); onClose(); }}
    className="w-[min(92vw,52rem)] max-h-[90dvh] rounded-xl border border-slate-200 p-0 text-slate-800 backdrop:bg-slate-900/50">
    <header className="sticky top-0 z-10 flex items-start justify-between gap-3 border-b bg-white px-4 py-3">
      <div className="min-w-0">
        <h2 id={titleId} className="truncate font-semibold" title={citation.filename}>
          {citation.label && `${citation.label} · `}{citation.filename}
        </h2>
        {citation.section && <p className="text-xs text-slate-500">{citation.section}</p>}
      </div>
      <button type="button" onClick={onClose} aria-label="Close source viewer" className="icon-button shrink-0">
        <X className="h-4 w-4" aria-hidden="true" />
      </button>
    </header>
    <div className="p-4">
      {citation.quote && <blockquote className="mb-4 whitespace-pre-wrap break-words border-l-2 border-sky-300 pl-3 text-sm">
        {citation.quote}
      </blockquote>}
      {webUrl && <div className="space-y-1 text-sm">
        <a href={webUrl} target="_blank" rel="noopener noreferrer" className="break-all text-sky-800 underline">Open public source</a>
        <p className="break-all text-xs text-slate-600">{webUrl}</p>
        {citation.retrieved_at && <p className="text-xs text-slate-600">Retrieved {citation.retrieved_at.slice(0, 10)}</p>}
      </div>}
      {isPdf && <>
        <nav className="mb-3 flex items-center justify-center gap-3" aria-label="PDF page navigation">
          <button type="button" className="icon-button disabled:opacity-40" disabled={page <= 1}
            onClick={() => setPage(page - 1)} aria-label="Previous PDF page"><ChevronLeft className="h-5 w-5" /></button>
          <span className="text-sm">Page {page}{pageCount > 0 && ` of ${pageCount}`}</span>
          <button type="button" className="icon-button disabled:opacity-40" disabled={page >= pageCount}
            onClick={() => setPage(page + 1)} aria-label="Next PDF page"><ChevronRight className="h-5 w-5" /></button>
        </nav>
        {error?.page === page ? <div className="space-y-2">
          <p role="alert" className="text-sm text-red-700">{error.message}</p>
          <button type="button" className="secondary-button text-xs" onClick={() => setAttempt(value => value + 1)}>
            Retry page
          </button>
        </div>
          : image?.page === page ? <figure className="mx-auto w-fit max-w-full">
            <div className="relative">
              <img className="block max-w-full rounded border border-slate-200" src={image.url} alt={`PDF page ${page}`} />
              {boxes.map(([x0, y0, x1, y1], index) => <span key={index} aria-hidden="true"
                className="pointer-events-none absolute border border-amber-500/50 bg-amber-300/40"
                style={{ left: `${x0 * 100}%`, top: `${y0 * 100}%`, width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%` }} />)}
            </div>
            {boxes.length > 0 && <figcaption className="mt-2 text-xs text-slate-600">Highlighted lines correspond to the cited passage.</figcaption>}
          </figure> : <p role="status" className="py-8 text-center text-sm">Loading PDF page…</p>}
      </>}
      {!isPdf && !citation.quote && <p className="text-sm text-slate-600">An excerpt is available for newly generated citations.</p>}
    </div>
  </dialog>;
}
