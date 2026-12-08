import React, { useEffect, useState } from 'react';
import { ArrowRight, Download, Eye, FileText, Files, Layers3, NotebookPen, Plus, RefreshCw, Telescope } from 'lucide-react';
import * as api from '../services/api';
import { Button, EmptyState, Loading, Modal, PageHeading } from './ui';
import MessageContent from './MessageContent';

const emptyNote = { title: '', body: '' };
const reportPageSize = 30;
const formatDate = date => new Date(date).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });

function ReportPreview({ workspaceId, report, onClose, onOpenChat, onDownload, exportError, downloadBusy }) {
  const [content, setContent] = useState({ loading: true });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    api.downloadWorkspaceReport(workspaceId, report.id, 'md', abort.signal)
      .then(blob => blob.text())
      .then(text => { if (!abort.signal.aborted) setContent({ text }); })
      .catch(error => { if (!abort.signal.aborted) setContent({ error: error.message }); });
    return () => abort.abort();
  }, [workspaceId, report.id, attempt]);

  return <Modal title={report.title} closeLabel="Close report preview" onClose={onClose} className="report-dialog">
    <div className="report-toolbar"><Button variant="outline" size="sm" onClick={() => { onClose(); onOpenChat(report.chat_id); }}>
      Open conversation<ArrowRight size={15} /></Button>
      <Button variant="ghost" size="sm" disabled={downloadBusy} onClick={() => onDownload(report, 'md')}><Download size={15} />Markdown</Button>
      <Button variant="ghost" size="sm" disabled={downloadBusy} onClick={() => onDownload(report, 'pdf')}><Download size={15} />PDF</Button>
    </div>
    {exportError && <p role="alert" className="form-error">{exportError}</p>}
    {content.loading && <Loading>Loading report…</Loading>}
    {content.error && <div role="alert" className="form-error">{content.error}
      <Button variant="link" onClick={() => { setContent({ loading: true }); setAttempt(value => value + 1); }}>Retry preview</Button></div>}
    {content.text && <MessageContent content={content.text} />}
  </Modal>;
}

export default function ResearchLibrary({ workspace, spaces, onChoose, onWorkspaceChange, onOpenChat, onNewResearch }) {
  const [title, setTitle] = useState(workspace?.title || '');
  const [note, setNote] = useState(emptyNote);
  const [notes, setNotes] = useState([]);
  const [reports, setReports] = useState([]);
  const [moreReports, setMoreReports] = useState(false);
  const [documents, setDocuments] = useState([]);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(Boolean(workspace));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [confirm, setConfirm] = useState(false);
  const [report, setReport] = useState(null);
  const [exportError, setExportError] = useState(null);
  const id = workspace?.id;

  useEffect(() => {
    if (!id) return;
    const abort = new AbortController();
    setLoading(true);
    Promise.allSettled([
      api.listWorkspaceItems(id, 'notes', abort.signal),
      api.listWorkspaceReports(id, reportPageSize, null, abort.signal),
      api.listWorkspaceItems(id, 'documents', abort.signal),
    ]).then(([nextNotes, nextReports, nextDocuments]) => {
      if (abort.signal.aborted) return;
      if (nextNotes.status === 'fulfilled') setNotes(nextNotes.value);
      if (nextReports.status === 'fulfilled') {
        setReports(nextReports.value);
        setMoreReports(nextReports.value.length === reportPageSize);
      }
      if (nextDocuments.status === 'fulfilled') setDocuments(nextDocuments.value);
      const failed = [nextNotes, nextReports, nextDocuments].filter(result => result.status === 'rejected');
      if (failed.length) setError(failed[0].reason.message);
      setLoading(false);
    });
    return () => abort.abort();
  }, [id, revision]);

  const run = async action => {
    setBusy(true);
    setError(null);
    try { await action(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };
  const saveWorkspace = event => {
    event.preventDefault();
    run(async () => onWorkspaceChange(await (id ? api.renameWorkspace(id, title.trim()) : api.createWorkspace(title.trim()))));
  };
  const removeWorkspace = () => run(async () => {
    const result = await api.deleteWorkspace(id);
    onWorkspaceChange(null, id, result.cleanup_pending);
  });
  const loadReports = () => run(async () => {
    const next = await api.listWorkspaceReports(id, reportPageSize, reports.at(-1).id);
    setReports(current => [...current, ...next]);
    setMoreReports(next.length === reportPageSize);
  });
  const saveNote = event => {
    event.preventDefault();
    run(async () => {
      await api.saveWorkspaceNote(id, { title: note.title.trim(), body: note.body }, note.id);
      setNote(emptyNote);
      setRevision(value => value + 1);
    });
  };
  const download = async (item, format) => {
    if (busy) return;
    setBusy(true);
    setExportError(null);
    try {
      const blob = await api.downloadWorkspaceReport(id, item.id, format);
      const href = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = href;
      link.download = `alex-report-${item.id.slice(0, 8)}.${format}`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(href), 1000);
    } catch (error) { setExportError(error.message); }
    finally { setBusy(false); }
  };
  const reload = () => { setError(null); setRevision(value => value + 1); };

  return <div className="page-scroll"><div className="page-container workspace-library">
    <PageHeading title={workspace?.title || 'Workspaces'} icon={Layers3}
      description={id ? 'Manage the documents, notes, and reports for this workspace.' : 'Keep independent research projects organized in their own workspaces.'}
      action={id && <div className="flex shrink-0 flex-wrap gap-2">
        <Button variant="outline" onClick={() => onChoose(null, 'workspaces')}><Plus size={16} />New workspace</Button>
        <Button onClick={onNewResearch}><Telescope size={16} />Deep Research</Button>
      </div>} />
    {error && !confirm && <div role="alert" className="form-error">{error}
      {id && <Button variant="link" onClick={reload}>Refresh workspace</Button>}</div>}
    {!id && <>
      <section className="surface-card settings-section">
        <h2>Create a workspace</h2>
        <form onSubmit={saveWorkspace} className="workspace-form">
          <label>New workspace name<input className="ui-input" value={title} onChange={event => setTitle(event.target.value)}
            placeholder="e.g. Literature review" maxLength={120} required /></label>
          <Button type="submit" disabled={busy || !title.trim()}><Plus size={16} />Create workspace</Button>
        </form>
      </section>
      {spaces.length > 0 && <section aria-label="Your workspaces" className="workspace-grid">
        {spaces.map(space => <button type="button" key={space.id} className="workspace-card" onClick={() => onChoose(space.id, 'workspaces')}>
          <span className="page-mark"><Layers3 size={18} aria-hidden="true" /></span><strong>{space.title}</strong><ArrowRight size={16} aria-hidden="true" />
        </button>)}
      </section>}
    </>}
    {id && <>
      {loading && <Loading>Loading workspace…</Loading>}
      {!loading && <div className="workspace-stats">
        {[[Files, 'Documents', documents.length], [NotebookPen, 'Notes', notes.length],
          [FileText, moreReports ? 'Reports loaded' : 'Reports', reports.length]].map(([Icon, label, count]) =>
          <div className="surface-card workspace-stat" key={label}><Icon size={19} aria-hidden="true" /><span>{label}</span><strong>{count}</strong></div>)}
      </div>}
      <section aria-labelledby="workspace-reports" className="surface-card library-section">
        <div className="library-section-heading"><div><FileText size={18} aria-hidden="true" /><h2 id="workspace-reports">Reports</h2></div>
          <Button variant="ghost" size="sm" onClick={reload} disabled={loading || busy}><RefreshCw size={15} />Refresh</Button></div>
        {exportError && !report && <p role="alert" className="form-error">{exportError}</p>}
        {reports.length ? <ul className="library-list">{reports.map(item => <li key={item.id}>
          <button type="button" className="report-title" onClick={() => { setExportError(null); setReport(item); }}>
            <span className="source-icon"><FileText size={16} aria-hidden="true" /></span>
            <span><strong>{item.title}</strong><small>{formatDate(item.created_at)}</small></span>
          </button>
          <div className="library-row-actions">
            <Button variant="ghost" size="icon-sm" aria-label={`Preview ${item.title}`} title="Preview report" onClick={() => { setExportError(null); setReport(item); }}><Eye size={17} /></Button>
            <Button variant="outline" size="sm" disabled={busy} onClick={() => download(item, 'md')}>Markdown</Button>
            <Button variant="outline" size="sm" disabled={busy} onClick={() => download(item, 'pdf')}>PDF</Button>
          </div>
        </li>)}</ul> : !loading && <EmptyState icon={FileText} title="No reports yet">Completed Deep Research reports appear here.</EmptyState>}
        {moreReports && <Button variant="link" disabled={loading || busy} onClick={loadReports}>Load more reports</Button>}
      </section>
      <div className="workspace-columns">
        <section aria-labelledby="workspace-notes" className="surface-card library-section">
          <div className="library-section-heading"><div><NotebookPen size={18} aria-hidden="true" /><h2 id="workspace-notes">Notes</h2></div></div>
          <form onSubmit={saveNote} className="dialog-form">
            <label>Note title<input className="ui-input" maxLength={120} value={note.title} required onChange={event => setNote({ ...note, title: event.target.value })} /></label>
            <label>Note text<textarea className="ui-input" maxLength={12000} rows={3} value={note.body} onChange={event => setNote({ ...note, body: event.target.value })} /></label>
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={busy || !note.title.trim()}>{note.id ? 'Update note' : 'Save note'}</Button>
              {note.id && <Button variant="ghost" size="sm" onClick={() => setNote(emptyNote)}>Cancel edit</Button>}
            </div>
          </form>
          {!!notes.length && <ul className="notes-list">{notes.map(item => <li key={item.id}>
            <strong>{item.title}</strong><p>{item.body}</p>
            <Button variant="ghost" size="sm" onClick={() => setNote(item)}>Edit note</Button>
            <Button variant="ghost" size="sm" className="danger-action" disabled={busy} onClick={() => run(async () => {
              await api.deleteWorkspaceNote(id, item.id);
              if (note.id === item.id) setNote(emptyNote);
              setRevision(value => value + 1);
            })}>Delete note</Button>
          </li>)}</ul>}
        </section>
        <section aria-labelledby="workspace-documents" className="surface-card library-section">
          <div className="library-section-heading"><div><Files size={18} aria-hidden="true" /><h2 id="workspace-documents">Workspace documents</h2></div></div>
          {documents.length ? <ul className="library-list workspace-document-list">{documents.map(item => <li key={item.id}>
            <button type="button" className="report-title" onClick={() => onOpenChat(item.chat_id, 'documents')}>
              <span className="source-icon"><FileText size={15} /></span><strong>{item.filename}</strong><ArrowRight size={14} />
            </button>
          </li>)}</ul> : !loading && <p className="muted">Documents uploaded in this workspace appear here.</p>}
        </section>
      </div>
      <section aria-labelledby="manage-workspace" className="surface-card settings-section">
        <h2 id="manage-workspace">Manage workspace</h2>
        <form onSubmit={saveWorkspace} className="workspace-form">
          <label>Workspace name<input className="ui-input" value={title} onChange={event => setTitle(event.target.value)} maxLength={120} required /></label>
          <Button type="submit" variant="outline" disabled={busy || !title.trim() || title.trim() === workspace.title}>Rename workspace</Button>
          <Button variant="ghost" className="danger-action" disabled={busy} onClick={() => setConfirm(true)}>Delete workspace</Button>
        </form>
      </section>
    </>}
  </div>
    {confirm && <Modal title="Delete workspace?" className="compact-dialog" onClose={() => { if (!busy) setConfirm(false); }}>
      <p className="modal-description">Delete “{workspace.title}” and its chats, documents, notes, and reports? This cannot be undone.</p>
      {error && <p role="alert" className="form-error">{error}</p>}
      <div className="dialog-actions"><Button variant="outline" disabled={busy} onClick={() => setConfirm(false)}>Cancel</Button>
        <Button variant="destructive" disabled={busy} onClick={removeWorkspace}>{busy ? 'Deleting…' : 'Delete workspace'}</Button></div>
    </Modal>}
    {report && <ReportPreview workspaceId={id} report={report} onOpenChat={onOpenChat} onClose={() => setReport(null)}
      onDownload={download} downloadBusy={busy} exportError={exportError} />}
  </div>;
}
