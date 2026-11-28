import React, { useState } from 'react';
import { ArrowUpRight, Eye, FileText, RefreshCw, Trash2 } from 'lucide-react';
import { deleteDocument, reindexDocument, retryDocument } from '../services/api';
import { Button, EmptyState, Loading, Modal } from './ui';

const statuses = { READY: 'Ready', PROCESSING: 'Processing', PENDING: 'Queued', FAILED: 'Failed', DELETING: 'Cleanup pending' };
const pending = status => status === 'PENDING' || status === 'PROCESSING';
const fileSize = bytes => !Number.isFinite(bytes) ? null : bytes < 1024 ? `${bytes} B` :
  bytes < 1048576 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1048576).toFixed(1)} MB`;

export default function DocumentList({ documents, isLoading, error, onRetry, onRetrySettled, onDocumentDeleted, onPreview,
  onSelectDocument, filtered = false }) {
  const [busy, setBusy] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [actionError, setActionError] = useState(null);
  const run = async (document, operation, removing = false) => {
    if (busy) return;
    setBusy(document.id);
    setActionError(null);
    try {
      await operation(document.id);
      if (removing) {
        setConfirm(null);
        onDocumentDeleted?.(document.id);
      }
      await onRetrySettled?.();
    } catch (error) { setActionError(error.message); }
    finally { setBusy(null); }
  };

  return <section className="document-list" aria-label="Document library results">
    {actionError && !confirm && <div role="alert" className="form-error">{actionError}</div>}
    {error ? <div role="alert" className="form-error">{error}<Button variant="link" onClick={onRetry}>Reload library</Button></div> :
      isLoading && !documents.length ? <Loading>Loading documents…</Loading> :
        !documents.length ? <EmptyState icon={FileText} title={filtered ? 'No matching documents' : 'No documents yet'}>
          {filtered ? 'Change the search or status filter.' : 'Add a PDF, DOCX, or TXT file to start researching.'}
        </EmptyState> : <ul>
          {documents.map(item => {
            const indexing = pending(item.status) || pending(item.reindex_status);
            const hasProgress = Number.isFinite(item.processing_progress);
            const readable = item.status !== 'DELETING';
            const ready = item.status === 'READY';
            const canResearch = ready && item.chat_id && onSelectDocument;
            return <li key={item.id} className="document-entry">
              <span className="file-tag" aria-hidden="true">{item.file_type || 'File'}</span>
              <div className="document-entry-content">
                <strong title={item.filename}>{item.filename}</strong>
                <div className="document-meta">
                  <span className={`status-badge status-badge--${item.status.toLowerCase()}`}>{statuses[item.status] || item.status}</span>
                  {fileSize(item.file_size) && <span>{fileSize(item.file_size)}</span>}
                  {item.source_metadata?.author && <span>{item.source_metadata.author}</span>}
                </div>
                {indexing && <div className="document-progress">
                  <progress max={100} value={hasProgress ? item.processing_progress : undefined}
                    aria-label={`Indexing progress for ${item.filename}`} />
                  {hasProgress && <span>{item.processing_progress}%</span>}{item.reindex_status && <span>Re-indexing</span>}
                </div>}
                {(item.status === 'FAILED' || item.reindex_status === 'FAILED') && item.error_message &&
                  <p className="document-error">{item.error_message}</p>}
              </div>
              <div className="document-entry-actions">
                {readable && onPreview && <Button variant="ghost" size="icon-sm" title="Preview" aria-label={`Preview ${item.filename}`} onClick={() => onPreview(item)}><Eye size={16} /></Button>}
                {canResearch && <Button variant="outline" size="sm" aria-label={`Research ${item.filename}`} onClick={() => onSelectDocument(item)}>
                  <ArrowUpRight size={15} /><span>Research</span>
                </Button>}
                {item.status === 'FAILED' && <Button variant="outline" size="sm" disabled={!!busy} onClick={() => run(item, retryDocument)}>
                  {busy === item.id ? 'Queuing…' : 'Retry processing'}</Button>}
                {ready && !indexing && <Button variant="ghost" size="icon-sm" title="Re-index" disabled={!!busy}
                  aria-label={`Re-index ${item.filename}`} onClick={() => run(item, reindexDocument)}><RefreshCw size={15} /></Button>}
                <Button variant="ghost" size="icon-sm" className="danger-action" disabled={!!busy}
                  onClick={() => { setActionError(null); setConfirm(item); }} title="Delete document" aria-label={`Delete document ${item.filename}`}><Trash2 size={16} /></Button>
              </div>
            </li>;
          })}
        </ul>}
    {confirm && <Modal title="Delete document?" className="compact-dialog" onClose={() => { if (!busy) setConfirm(null); }}>
      <p className="modal-description">Delete “{confirm.filename}” and remove it from future research?</p>
      {actionError && <p role="alert" className="form-error">{actionError}</p>}
      <div className="dialog-actions"><Button variant="outline" disabled={!!busy} onClick={() => setConfirm(null)}>Cancel</Button>
        <Button variant="destructive" disabled={!!busy} onClick={() => run(confirm, deleteDocument, true)}>{busy ? 'Deleting…' : 'Delete document'}</Button></div>
    </Modal>}
  </section>;
}
