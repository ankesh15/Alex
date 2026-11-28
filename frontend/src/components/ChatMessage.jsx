import React, { useState } from 'react';
import { Sparkles, RotateCcw } from 'lucide-react';
import Citations from './Citations';
import CitationViewer from './CitationViewer';
import MessageContent from './MessageContent';
import CopyButton from './CopyButton';

export default function ChatMessage({ message, onRegenerate }) {
  const { role, content, citations, attachments, streaming, interrupted, tokenUsage } = message;
  const [source, setSource] = useState(null);

  const formatFileSize = (bytes) => {
    if (!bytes) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return `${(bytes / Math.pow(k, i)).toFixed(1)} ${sizes[i]}`;
  };

  if (role === 'user') {
    return (
      <div className="flex flex-col items-end mb-6">
        {/* Attachment Card if user sent attachments with this prompt */}
        {attachments && attachments.length > 0 && (
          <div className="flex flex-wrap justify-end gap-2 mb-2.5 max-w-[85%] sm:max-w-[75%]">
            {attachments.map((file, idx) => (
              <div
                key={file.id || idx}
                className="inline-flex items-center space-x-2 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 text-left"
              >
                <div className="w-6 h-6 rounded bg-slate-200 text-slate-700 flex items-center justify-center font-bold text-[9px] uppercase shrink-0">
                  {file.file_type || 'FILE'}
                </div>
                <div className="min-w-0 max-w-[200px]">
                  <div className="text-xs font-medium text-slate-800 truncate" title={file.filename}>
                    {file.filename}
                  </div>
                  <div className="text-[10px] text-slate-500">
                    {file.file_type?.toUpperCase() || 'DOC'} • {formatFileSize(file.file_size)}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* User Message Bubble */}
        <div className="bg-slate-100 border border-slate-200/60 text-slate-900 rounded-2xl rounded-tr-sm px-4 py-2.5 max-w-[85%] sm:max-w-[75%] text-[15px] leading-7 whitespace-pre-wrap break-words text-left">
          {content}
        </div>
        {content && <div className="mt-2"><CopyButton text={content} label="Copy message" /></div>}
      </div>
    );
  }

  // Assistant message or error
  return (
    <div className="flex items-start space-x-3 mb-8 text-left">
      <div className="w-8 h-8 rounded-lg bg-slate-900 flex items-center justify-center text-white shrink-0 mt-0.5 shadow-sm">
        <Sparkles className="w-4 h-4 text-sky-400" />
      </div>

      <div className="flex-1 min-w-0">
        <div className="flex items-center justify-between mb-2">
          <span className="text-sm font-semibold text-slate-900">Alex</span>
          {tokenUsage && tokenUsage.total_tokens > 0 && (
            <span className="text-xs text-slate-500 font-mono">
              {tokenUsage.total_tokens} tokens
            </span>
          )}
        </div>

        {streaming || interrupted ? (
          <p className="whitespace-pre-wrap break-words leading-7" aria-busy={streaming || undefined}>{content}</p>
        ) : <MessageContent content={content} citations={citations} onCitation={setSource} />}

        {citations && citations.length > 0 && (
          <Citations citations={citations} onSelect={setSource} />
        )}
        {source && <CitationViewer key={source.chunk_id} citation={source} onClose={() => setSource(null)} />}
        {!streaming && (content || onRegenerate) && <div className="mt-3 flex flex-wrap gap-2">
          {content && <CopyButton text={content} />}
          {onRegenerate && <button type="button" onClick={onRegenerate} className="message-action">
            <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />Regenerate answer
          </button>}
        </div>}
      </div>
    </div>
  );
}
