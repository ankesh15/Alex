import React, { useEffect, useState } from 'react';
import { FileText } from 'lucide-react';
import { fetchDocument } from '../services/api';
import CitationViewer from './CitationViewer';
import { Button, EmptyState, Loading, Modal } from './ui';

export default function DocumentPreview({ document: item, onClose }) {
  const [state, setState] = useState({ loading: true });
  const [revision, setRevision] = useState(0);
  const readyPdf = item.file_type === 'pdf' && item.status === 'READY';
  useEffect(() => {
    if (readyPdf) return;
    const abort = new AbortController();
    fetchDocument(item.id, abort.signal, item.file_type !== 'pdf')
      .then(data => { if (!abort.signal.aborted) setState({ data }); })
      .catch(error => { if (!abort.signal.aborted) setState({ error: error.message }); });
    return () => abort.abort();
  }, [item.id, item.file_type, item.status, readyPdf, revision]);

  const detail = state.data;
  if (readyPdf || (detail?.file_type === 'pdf' && detail.status === 'READY')) {
    return <CitationViewer citation={{ ...item, ...detail, document_id: item.id, page_number: 1 }} onClose={onClose} />;
  }
  const reload = () => { setState({ loading: true }); setRevision(value => value + 1); };
  return <Modal title={item.filename} closeLabel="Close document preview" onClose={onClose}>
    {state.loading && <Loading>Loading preview…</Loading>}
    {state.error && <div className="form-error" role="alert">{state.error}
      <Button variant="link" onClick={reload}>Retry preview</Button></div>}
    {detail && <>
      <dl className="document-facts">
        <div><dt>File type</dt><dd>{detail.file_type.toUpperCase()}</dd></div>
        <div><dt>Status</dt><dd>{detail.status.toLowerCase()}</dd></div>
        {detail.source_metadata?.author && <div><dt>Author</dt><dd>{detail.source_metadata.author}</dd></div>}
      </dl>
      {detail.preview_text ? <div className="text-preview"><h3>Extracted text preview</h3><p>{detail.preview_text}</p></div> :
        <EmptyState icon={FileText} title="Preview unavailable"
          action={['PENDING', 'PROCESSING'].includes(detail.status) && <Button variant="outline" size="sm" onClick={reload}>Check status</Button>}>
          {detail.error_message || 'A preview appears when the file is indexed.'}
        </EmptyState>}
    </>}
  </Modal>;
}
