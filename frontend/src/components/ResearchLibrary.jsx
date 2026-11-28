import React, { useEffect, useState } from 'react';
import * as api from '../services/api';

const emptyNote = { title: '', body: '' };
const inputStyle = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm';
const reportPageSize = 30;

export default function ResearchLibrary({ workspace, onWorkspaceChange, onOpenChat }) {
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
  const id = workspace?.id;

  useEffect(() => {
    if (!id) return;
    const abort = new AbortController();
    setLoading(true);
    Promise.all([
      api.listWorkspaceItems(id, 'notes', abort.signal),
      api.listWorkspaceReports(id, reportPageSize, null, abort.signal),
      api.listWorkspaceItems(id, 'documents', abort.signal),
    ])
      .then(([nextNotes, nextReports, nextDocuments]) => {
        if (!abort.signal.aborted) {
          setNotes(nextNotes); setReports(nextReports); setDocuments(nextDocuments);
          setMoreReports(nextReports.length === reportPageSize);
        }
      }).catch(err => { if (!abort.signal.aborted) setError(err.message); })
      .finally(() => { if (!abort.signal.aborted) setLoading(false); });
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
  const removeWorkspace = () => {
    if (!window.confirm('Delete this workspace and its chats, documents, notes, and reports?')) return;
    run(async () => {
      const result = await api.deleteWorkspace(id);
      onWorkspaceChange(null, id, result.cleanup_pending);
    });
  };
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
  const download = (report, format) => run(async () => {
    const blob = await api.downloadWorkspaceReport(id, report.id, format);
    const href = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = href;
    link.download = `alex-report-${report.id.slice(0, 8)}.${format}`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  });

  return <div className="overflow-y-auto min-h-0 flex-1">
    <div className="mx-auto max-w-4xl space-y-6 p-4 sm:p-6">
      <form onSubmit={saveWorkspace} className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
        <label className="block text-sm font-medium">
          {id ? 'Workspace name' : 'New workspace name'}
          <input className={inputStyle} value={title} onChange={event => setTitle(event.target.value)}
            maxLength={120} required />
        </label>
        <div className="flex flex-wrap gap-2">
          <button className="secondary-button" disabled={busy || !title.trim()}>{id ? 'Rename workspace' : 'Create workspace'}</button>
          {id && <button type="button" className="secondary-button text-red-700" disabled={busy} onClick={removeWorkspace}>
            Delete workspace
          </button>}
          {id && <button type="button" className="secondary-button" disabled={loading || busy}
            onClick={() => { setError(null); setRevision(value => value + 1); }}>Refresh workspace</button>}
        </div>
      </form>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      {loading && <p role="status" className="text-sm text-slate-600">Loading workspace…</p>}
      {!id && <p className="text-sm text-slate-600">Create a workspace to organize documents and save Deep Research reports.</p>}
      {id && <>
        <section aria-labelledby="workspace-reports" className="rounded-xl border border-slate-200 bg-white p-4">
          <h2 id="workspace-reports" className="mb-3 font-semibold">Reports</h2>
          {reports.length ? <ul className="divide-y divide-slate-100">{reports.map(report => <li key={report.id}
            className="flex flex-wrap items-center justify-between gap-2 py-2">
            <button type="button" className="text-sky-800 text-left text-sm hover:underline"
              onClick={() => onOpenChat(report.chat_id, 'chat')}>{report.title}</button>
            <div className="flex gap-2">
              <button type="button" className="secondary-button text-xs" disabled={busy} onClick={() => download(report, 'md')}>Markdown</button>
              <button type="button" className="secondary-button text-xs" disabled={busy} onClick={() => download(report, 'pdf')}>PDF</button>
            </div>
          </li>)}</ul> : !loading && <p className="text-sm text-slate-600">Completed Deep Research reports will appear here.</p>}
          {moreReports && <button type="button" disabled={loading || busy} className="secondary-button mt-3"
            onClick={loadReports}>Load more reports</button>}
        </section>
        <section aria-labelledby="workspace-notes" className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
          <h2 id="workspace-notes" className="font-semibold">Notes</h2>
          <form onSubmit={saveNote} className="space-y-2">
            <label className="block text-sm">Note title
              <input className={inputStyle} maxLength={120} value={note.title} required onChange={event => setNote({ ...note, title: event.target.value })} />
            </label>
            <label className="block text-sm">Note text
              <textarea className={inputStyle} maxLength={12000} rows={3} value={note.body} onChange={event => setNote({ ...note, body: event.target.value })} />
            </label>
            <button className="secondary-button" disabled={busy || !note.title.trim()}>{note.id ? 'Update note' : 'Save note'}</button>
            {note.id && <button type="button" className="secondary-button ml-2" onClick={() => setNote(emptyNote)}>Cancel edit</button>}
          </form>
          <ul className="divide-y divide-slate-100">
            {notes.map(item => <li key={item.id} className="py-3">
              <h3 className="font-medium text-sm">{item.title}</h3>
              <p className="whitespace-pre-wrap break-words text-sm text-slate-700">{item.body}</p>
              <button type="button" className="mt-2 text-sm text-sky-800" onClick={() => setNote(item)}>Edit note</button>
              <button type="button" className="mt-2 ml-3 text-sm text-red-700" disabled={busy} onClick={() => run(async () => {
                await api.deleteWorkspaceNote(id, item.id);
                if (note.id === item.id) setNote(emptyNote);
                setRevision(value => value + 1);
              })}>Delete note</button>
            </li>)}
          </ul>
        </section>
        <section aria-labelledby="workspace-documents" className="rounded-xl border border-slate-200 bg-white p-4">
          <h2 id="workspace-documents" className="mb-3 font-semibold">Workspace documents</h2>
          {documents.length ? <ul className="space-y-2">
            {documents.map(item => <li key={item.id} className="flex justify-between gap-2 text-sm">
              <button type="button" className="truncate text-sky-800 hover:underline" onClick={() => onOpenChat(item.chat_id, 'documents')}>{item.filename}</button>
              <span className="text-slate-500">{item.status.toLowerCase()}</span>
            </li>)}
          </ul> : !loading && <p className="text-sm text-slate-600">Documents uploaded in a workspace conversation appear here.</p>}
        </section>
      </>}
    </div>
  </div>;
}
