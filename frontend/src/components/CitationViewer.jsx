import React, { useEffect, useState } from 'react';
import { ArrowUpRight, ChevronLeft, ChevronRight } from 'lucide-react';
import { fetchDocument, fetchPdfPage } from '../services/api';
import { Button, Loading, Modal } from './ui';

export function reliableBoxes(location) {
  if (!Array.isArray(location?.boxes)) return [];
  return location.boxes.filter(box => Array.isArray(box) && box.length === 4
    && box.every(value => Number.isFinite(value) && value >= 0 && value <= 1)
    && box[2] > box[0] && box[3] > box[1]);
}

function publicLink(url) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' && !parsed.username && !parsed.password ? parsed.href : null;
  } catch { return null; }
}

export default function CitationViewer({ citation, onClose }) {
  const [page, setPage] = useState(citation.page_number ?? 1);
  const [pageCount, setPageCount] = useState(null);
  const [image, setImage] = useState(null);
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const isPdf = (citation.file_type === 'pdf' || (!citation.file_type && /\.pdf$/i.test(citation.filename)))
    && Number.isInteger(citation.page_number) && citation.page_number > 0;
  const webUrl = citation.source_type === 'web' ? publicLink(citation.url) : null;

  useEffect(() => {
    if (!isPdf) return;
    const controller = new AbortController();
    fetchDocument(citation.document_id, controller.signal).then(data => {
      if (!controller.signal.aborted) setPageCount(data.page_count || null);
    }).catch(() => {});
    return () => controller.abort();
  }, [isPdf, citation.document_id]);

  useEffect(() => {
    if (!isPdf) return;
    const controller = new AbortController();
    let url;
    fetchPdfPage(citation.document_id, page, controller.signal).then(blob => {
      if (controller.signal.aborted) return;
      url = URL.createObjectURL(blob);
      setImage({ url, page, attempt });
    }).catch(err => {
      if (!controller.signal.aborted) setError({ message: err.message, page, attempt });
    });
    return () => { controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [isPdf, citation.document_id, page, attempt]);

  const matches = value => value?.page === page && value?.attempt === attempt;
  const boxes = page === citation.page_number ? reliableBoxes(citation.location) : [];
  return <Modal title={citation.label ? `${citation.label} · ${citation.filename}` : citation.filename}
    closeLabel="Close source viewer" onClose={onClose}>
    {citation.section && <p className="viewer-meta">{citation.section}</p>}
    {citation.quote && <blockquote className="viewer-excerpt">{citation.quote}</blockquote>}
    {webUrl && <div className="viewer-web">
      <Button asChild size="sm" variant="outline"><a href={webUrl} target="_blank" rel="noopener noreferrer">
        Open public source<ArrowUpRight size={15} /></a></Button>
      <p className="muted">{webUrl}</p>
      {citation.retrieved_at && <p className="muted">Retrieved {citation.retrieved_at.slice(0, 10)}</p>}
    </div>}
    {isPdf && <>
      <nav className="pdf-navigation" aria-label="PDF page navigation">
        <Button variant="outline" size="icon-sm" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous PDF page"><ChevronLeft size={17} /></Button>
        <span>Page {page}{pageCount ? ` of ${pageCount}` : ''}</span>
        <Button variant="outline" size="icon-sm" disabled={pageCount === null || page >= pageCount} onClick={() => setPage(page + 1)} aria-label="Next PDF page"><ChevronRight size={17} /></Button>
      </nav>
      {matches(error) ? <div className="form-error"><p role="alert">{error.message}</p>
        <Button variant="link" onClick={() => setAttempt(value => value + 1)}>Retry page</Button></div> :
        matches(image) ? <figure className="pdf-page">
          <div className="pdf-image">
            <img src={image.url} alt={`PDF page ${page}`} />
            {boxes.map(([x0, y0, x1, y1], index) => <span key={index} aria-hidden="true" className="pdf-highlight"
              style={{ left: `${x0 * 100}%`, top: `${y0 * 100}%`, width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%` }} />)}
          </div>
          {boxes.length > 0 && <figcaption>Highlighted lines correspond to the cited passage.</figcaption>}
        </figure> : <Loading>Loading PDF page…</Loading>}
    </>}
    {!isPdf && !citation.quote && !webUrl && <p className="muted">No excerpt is available for this citation.</p>}
  </Modal>;
}
