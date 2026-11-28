import React, { useEffect, useState } from 'react';
import { ArrowLeft, Files, Search } from 'lucide-react';
import UploadDocument from './UploadDocument';
import DocumentList from './DocumentList';
import { Button, EmptyState, Loading, PageHeading } from './ui';
import { fetchDocuments, listWorkspaceItems } from '../services/api';

const isIndexing = item => [item.status, item.reindex_status].some(status => ['PENDING', 'PROCESSING'].includes(status));

export function filterDocuments(documents, query, status, format) {
  const term = query.trim().toLowerCase();
  return documents.filter(item => (!term || item.filename.toLowerCase().includes(term))
    && (!status || (status === 'PROCESSING' ? isIndexing(item)
      : item.status === status || (status === 'FAILED' && item.reindex_status === 'FAILED')))
    && (!format || item.file_type === format));
}

export default function DocumentsView({ documents, chatId, workspaceId, isLoading, maxUploadSizeMb, error,
  onRetry, onUploadSettled, onDocumentDeleted, onBackToChat, onNewChat, creating, onPreview, onSelectDocument }) {
  const [range, setRange] = useState('chat');
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');
  const [format, setFormat] = useState('');
  const [remote, setRemote] = useState({ items: [], loading: false, error: null });
  const [revision, setRevision] = useState(0);
  const extended = range === 'workspace';

  useEffect(() => {
    if (!extended) return;
    const abort = new AbortController();
    setRemote(current => ({ ...current, loading: true, error: null }));
    const request = workspaceId ? listWorkspaceItems(workspaceId, 'documents', abort.signal) : fetchDocuments(null, abort.signal);
    request.then(result => {
      if (!abort.signal.aborted) setRemote({ items: result.documents || result, loading: false, error: null });
    }).catch(error => {
      if (!abort.signal.aborted) setRemote(current => ({ ...current, loading: false, error: error.message }));
    });
    return () => abort.abort();
  }, [extended, workspaceId, revision]);

  useEffect(() => {
    if (!extended || remote.loading || remote.error || !remote.items.some(isIndexing)) return;
    const timer = setTimeout(() => setRevision(value => value + 1), 2500);
    return () => clearTimeout(timer);
  }, [extended, remote.items, remote.loading, remote.error]);

  const refresh = async () => {
    if (extended) setRevision(value => value + 1);
    await onUploadSettled();
  };
  const items = extended ? remote.items : documents;
  const result = filterDocuments(items, search, status, format);
  return <div className="page-scroll"><div className="page-container">
    <PageHeading title="Document library" description="Add files, check indexing progress, and choose evidence for your next question."
      icon={Files} action={<Button variant="outline" onClick={onBackToChat}><ArrowLeft size={16} />Back to chat</Button>} />
    {chatId ? <UploadDocument chatId={chatId} maxUploadSizeMb={maxUploadSizeMb} onUploadSettled={refresh} /> :
      isLoading ? <Loading>Loading conversation…</Loading> : <EmptyState icon={Files} title="Choose a conversation to upload"
        action={<Button onClick={onNewChat} disabled={creating}>New conversation</Button>}>
        Uploads stay attached to their conversation.
      </EmptyState>}
    <div className="library-toolbar">
      <div className="input-icon"><Search size={17} aria-hidden="true" />
        <input className="ui-input" type="search" value={search} onChange={event => setSearch(event.target.value)}
          placeholder="Search files" aria-label="Search files" /></div>
      <select className="ui-input" aria-label="Library range" value={range} onChange={event => setRange(event.target.value)}>
        <option value="chat">This conversation</option><option value="workspace">{workspaceId ? 'All workspace documents' : 'All personal documents'}</option>
      </select>
      <select className="ui-input" aria-label="Filter by status" value={status} onChange={event => setStatus(event.target.value)}>
        <option value="">All statuses</option><option value="READY">Ready</option><option value="PROCESSING">Processing</option>
        <option value="FAILED">Failed</option>
      </select>
      <select className="ui-input" aria-label="Filter by file type" value={format} onChange={event => setFormat(event.target.value)}>
        <option value="">All types</option><option value="pdf">PDF</option><option value="docx">DOCX</option><option value="txt">TXT</option>
      </select>
    </div>
    <DocumentList documents={result} isLoading={extended ? remote.loading : isLoading} error={extended ? remote.error : error}
      onRetry={extended ? () => setRevision(value => value + 1) : onRetry} onRetrySettled={refresh}
      onDocumentDeleted={id => { onDocumentDeleted(id); setRemote(current => ({ ...current, items: current.items.filter(item => item.id !== id) })); }}
      filtered={!!(search || status || format)} onPreview={onPreview} onSelectDocument={onSelectDocument} />
  </div></div>;
}
