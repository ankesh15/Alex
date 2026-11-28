import React from 'react';
import { ArrowUpRight, BookOpen, FileText, Files, Globe2, PanelRightClose } from 'lucide-react';
import { Button, Modal } from './ui';

export function collectSources(messages) {
  const sources = new Map();
  for (const message of [...messages].reverse()) {
    for (const citation of message.citations || []) {
      const key = citation.chunk_id || `${citation.document_id || citation.url || citation.filename}:${citation.page_number || ''}`;
      if (!sources.has(key)) sources.set(key, citation);
    }
  }
  return [...sources.entries()];
}

function SourceContents({ sources, documents, onCitation, onPreview, onBrowse, scope, onSelectDocument, timeline }) {
  return <div className="sources-content">
    {timeline}
    <section aria-label="Documents in this conversation">
      <div className="sources-section-heading"><span><Files size={16} aria-hidden="true" />Documents</span><span>{documents.length}</span></div>
      {documents.length ? <ul className="source-list">
        {documents.map(item => <li key={item.id} className="panel-document">
          <button type="button" onClick={() => onPreview(item)} className="source-row">
            <span className="source-icon"><FileText size={15} aria-hidden="true" /></span>
            <span><strong>{item.filename}</strong><small>{item.status.toLowerCase()}</small></span>
          </button>
          {item.status === 'READY' && <Button variant={scope === item.id ? 'soft' : 'ghost'} size="icon-sm" title={`Research ${item.filename}`}
            aria-label={`Research ${item.filename}`} aria-pressed={scope === item.id}
            onClick={() => onSelectDocument(item.id)}><ArrowUpRight size={15} /></Button>}
        </li>)}
      </ul> : <div className="sources-empty">
        <span className="empty-icon"><Files size={18} aria-hidden="true" /></span>
        <strong>No documents yet</strong><p>Add a file to ask questions about it.</p>
      </div>}
      <Button variant="outline" size="sm" className="source-library-button" onClick={onBrowse}>Open document library<ArrowUpRight size={14} /></Button>
    </section>
    <section className="citations-section" aria-label="Cited passages">
      <div className="sources-section-heading"><span><BookOpen size={16} aria-hidden="true" />Citations</span><span>{sources.length}</span></div>
      {sources.length ? <ul className="source-list">
        {sources.map(([id, source]) => <li key={id}><button type="button" className="source-evidence" onClick={() => onCitation(source)}>
          <span className="source-evidence-title"><span className="source-icon">{source.source_type === 'web' ? <Globe2 size={15} /> : <FileText size={15} />}</span>
            <strong>{source.filename}</strong><ArrowUpRight size={14} aria-hidden="true" /></span>
          {(source.section || source.page_number) && <small>{[source.section, source.page_number && `Page ${source.page_number}`].filter(Boolean).join(' · ')}</small>}
          {source.quote && <span className="source-quote">{source.quote}</span>}
        </button></li>)}
      </ul> : <p className="sources-note">Evidence from cited answers appears here.</p>}
    </section>
  </div>;
}

export default function SourcesPanel({ inline, onClose, ...props }) {
  if (!inline) return <Modal title="Sources" onClose={onClose} closeLabel="Close sources" className="source-drawer">
    <SourceContents {...props} />
  </Modal>;
  return <aside className="sources-panel" aria-label="Sources">
    <header className="sources-heading">
      <div><h2>Sources</h2><p>Evidence for this conversation</p></div>
      <Button variant="ghost" size="icon" aria-label="Close sources" title="Collapse sources" onClick={onClose}><PanelRightClose size={18} /></Button>
    </header>
    <SourceContents {...props} />
  </aside>;
}
