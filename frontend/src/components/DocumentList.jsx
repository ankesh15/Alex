import React, { useState } from 'react';
import { FileText, Trash2, CheckCircle, Clock, XCircle, AlertTriangle } from 'lucide-react';
import { deleteDocument, reindexDocument, retryDocument } from '../services/api';

export default function DocumentList({ documents, isLoading, error, onRetry, onRetrySettled, onDocumentDeleted }) {
  const [deletingId, setDeletingId] = useState(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const [deleteError, setDeleteError] = useState('');
  const [retryingId, setRetryingId] = useState(null);

  const queue = async (id, reindex = false) => {
    setRetryingId(id);
    setDeleteError('');
    try {
      await (reindex ? reindexDocument(id) : retryDocument(id));
      await onRetrySettled?.();
    } catch (err) { setDeleteError(err.message); }
    finally { setRetryingId(null); }
  };

  const handleDelete = async (docId) => {
    setDeletingId(docId);
    setDeleteError('');
    try {
      await deleteDocument(docId);
      setConfirmDeleteId(null);
      if (onDocumentDeleted) onDocumentDeleted(docId);
    } catch (err) {
      setDeleteError(err.message || 'Failed to delete document');
    } finally {
      setDeletingId(null);
    }
  };

  const formatDate = (isoString) => {
    if (!isoString) return '';
    const date = new Date(isoString);
    return date.toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  };

  const formatFileSize = (bytes) => {
    if (!bytes) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return `${(bytes / Math.pow(k, i)).toFixed(1)} ${sizes[i]}`;
  };

  const renderStatusBadge = (status) => {
    switch (status) {
      case 'READY':
        return (
          <span className="inline-flex items-center space-x-1 text-xs font-medium bg-emerald-50 text-emerald-700 px-2 py-0.5 rounded-full border border-emerald-200/50">
            <CheckCircle className="w-3 h-3" />
            <span>Ready</span>
          </span>
        );
      case 'PROCESSING':
        return (
          <span className="inline-flex items-center space-x-1 text-xs font-medium bg-amber-50 text-amber-700 px-2 py-0.5 rounded-full border border-amber-200/50">
            <Clock className="w-3 h-3 animate-spin" />
            <span>Processing</span>
          </span>
        );
      case 'PENDING':
        return <span className="text-xs font-medium text-slate-600">Queued</span>;
      case 'DELETING':
        return <span className="text-xs font-medium text-amber-700">File cleanup pending</span>;
      case 'FAILED':
        return (
          <span className="inline-flex items-center space-x-1 text-xs font-medium bg-red-50 text-red-700 px-2 py-0.5 rounded-full border border-red-200/50">
            <XCircle className="w-3 h-3" />
            <span>Failed</span>
          </span>
        );
      default:
        return (
          <span className="text-xs text-slate-500 bg-slate-100 px-2 py-0.5 rounded-full">
            {status}
          </span>
        );
    }
  };

  return (
    <div className="bg-white border border-slate-200 rounded-xl p-4 sm:p-5 shadow-sm">
      <div className="flex items-center justify-between mb-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Documents ({documents.length})</h3>
          <p className="text-xs text-slate-500">Indexed documents available for RAG question answering.</p>
        </div>
      </div>

      {deleteError && (
        <div role="alert" className="mb-3 p-2.5 bg-red-50 border border-red-200 text-red-700 rounded-lg text-xs">
          {deleteError}
        </div>
      )}

      {error ? (
        <div className="py-6 px-4 text-center bg-red-50 border border-red-200 rounded-lg">
          <AlertTriangle className="w-6 h-6 text-red-500 mx-auto mb-2" />
          <p className="text-xs font-medium text-red-800">{error}</p>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="mt-2 text-xs text-sky-600 hover:text-sky-700 font-medium underline"
            >
              Try again
            </button>
          )}
        </div>
      ) : isLoading ? (
        <div role="status" className="py-8 text-center text-sm text-slate-500">Loading documents…</div>
      ) : documents.length === 0 ? (
        <div className="py-8 text-center border border-dashed border-slate-200 rounded-lg">
          <FileText className="w-8 h-8 text-slate-300 mx-auto mb-2" />
          <p className="text-xs font-medium text-slate-600">No documents uploaded yet</p>
          <p className="text-xs text-slate-500 mt-1">Upload a PDF, DOCX, or TXT file to begin</p>
        </div>
      ) : (
        <div className="divide-y divide-slate-100">
          {documents.map((doc) => (
            <div
              key={doc.id}
              className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 hover:bg-slate-50/50 rounded-lg px-2 transition-colors"
            >
              {/* Document Info */}
              <div className="flex items-center space-x-3 min-w-0">
                <div className="w-8 h-8 rounded bg-slate-100 flex items-center justify-center text-slate-600 shrink-0 uppercase font-semibold text-[10px]">
                  {doc.file_type}
                </div>
                <div className="min-w-0">
                  <div className="text-sm font-medium text-slate-900 truncate" title={doc.filename}>
                    {doc.filename}
                  </div>
                  {doc.source_metadata?.author && <p className="truncate text-xs text-slate-500">{doc.source_metadata.author}</p>}
                  <div className="flex items-center space-x-2 text-xs text-slate-500 mt-1">
                    <span>{formatFileSize(doc.file_size)}</span>
                    <span>•</span>
                    <span>{formatDate(doc.created_at)}</span>
                  </div>
                  {(['PENDING', 'PROCESSING'].includes(doc.status) || ['PENDING', 'PROCESSING'].includes(doc.reindex_status))
                    && <div className="mt-2 flex items-center gap-2 text-xs text-slate-600">
                    <progress className="h-2 w-24 max-w-full accent-sky-600" value={doc.processing_progress ?? 0} max={100}
                      aria-label={`Indexing progress for ${doc.filename}`} />{doc.processing_progress ?? 0}%
                    {doc.reindex_status && ' · Re-indexing'}
                  </div>}
                  {(doc.status === 'FAILED' || doc.reindex_status === 'FAILED') && doc.error_message
                    && <p className="mt-1 text-xs text-red-700">{doc.error_message}</p>}
                </div>
              </div>

              {/* Status & Actions */}
              <div className="flex items-center justify-between sm:justify-end space-x-3 shrink-0">
                {renderStatusBadge(doc.status)}
                {doc.status === 'FAILED' && <button type="button" disabled={!!retryingId || !!deletingId}
                  className="secondary-button text-xs" onClick={() => queue(doc.id)}>
                  {retryingId === doc.id ? 'Queuing…' : 'Retry processing'}
                </button>}
                {doc.status === 'READY' && !['PENDING', 'PROCESSING'].includes(doc.reindex_status)
                  && <button type="button" disabled={!!retryingId || !!deletingId} className="secondary-button text-xs"
                    onClick={() => queue(doc.id, true)}>
                    {retryingId === doc.id ? 'Queuing…' : doc.reindex_status === 'FAILED' ? 'Retry re-index' : 'Re-index'}
                  </button>}

                {confirmDeleteId === doc.id ? (
                  <div className="flex items-center space-x-1.5 bg-red-50 p-1 rounded-md border border-red-200">
                    <span className="text-xs text-red-700 px-1">Confirm?</span>
                    <button
                      type="button"
                      disabled={!!deletingId}
                      onClick={() => handleDelete(doc.id)}
                      className="text-xs font-semibold bg-red-600 hover:bg-red-700 text-white px-2 py-0.5 rounded transition-colors"
                    >
                      {deletingId === doc.id ? '...' : 'Delete'}
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteId(null)}
                      className="text-xs text-slate-500 hover:text-slate-800 px-1"
                    >
                      Cancel
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    disabled={!!deletingId}
                    onClick={() => setConfirmDeleteId(doc.id)}
                    className="p-2.5 text-slate-500 hover:text-red-600 hover:bg-red-50 rounded-md transition-colors"
                    title="Delete document"
                    aria-label={`Delete document ${doc.filename}`}
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
