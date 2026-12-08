import React from 'react';
import { ArrowUpRight, FileText, Globe } from 'lucide-react';

export default function Citations({ citations, onSelect }) {
  if (!citations?.length) return null;
  return <section className="answer-sources" aria-label="Answer sources">
    <h3>Sources <span>{citations.length}</span></h3>
    <div>
      {citations.map((source, index) => {
        const web = source.source_type === 'web';
        const Icon = web ? Globe : FileText;
        const matchPercent = Number.isFinite(source.relevance_score)
          ? Math.round(Math.max(0, Math.min(1, source.relevance_score)) * 100) : null;
        return <button type="button" key={source.chunk_id || `${source.filename}-${index}`} onClick={() => onSelect?.(source)}
          className="answer-source-card">
          <span className="source-icon"><Icon size={15} aria-hidden="true" /></span>
          <span className="source-card-text">
            <strong title={source.filename}>{source.label && `${source.label} · `}{source.filename}</strong>
            <small>{web ? 'Public web source' : source.page_number ? `Page ${source.page_number}` : 'Document reference'}
              {matchPercent > 0 && ` · ${matchPercent}% similarity`}</small>
            {source.section && <small title={source.section}>{source.section}</small>}
          </span><ArrowUpRight size={14} aria-hidden="true" />
        </button>;
      })}
    </div>
  </section>;
}
