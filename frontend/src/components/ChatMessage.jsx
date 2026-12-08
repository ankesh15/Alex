import React from 'react';
import { RotateCcw, ThumbsDown, ThumbsUp } from 'lucide-react';
import Citations from './Citations';
import MessageContent from './MessageContent';
import CopyButton from './CopyButton';
import { Brand } from './ui';

function ChatMessage({ message, onRegenerate, onCitation, feedback, onFeedback }) {
  const { role, content, citations, attachments, streaming, interrupted, tokenUsage, turn_id: turnId,
    answer_version: version } = message;
  const feedbackId = version ? `${turnId}:${version}` : turnId;
  const responseFeedback = feedback?.get(feedbackId);

  if (role === 'user') return <article className="chat-message-user" aria-label="Your message">
    {attachments?.length > 0 && <ul className="message-attachments">
      {attachments.map(file => <li key={file.id || file.filename}>
        <span className="file-tag">{file.file_type}</span><span title={file.filename}>{file.filename}</span>
      </li>)}
    </ul>}
    <div className="user-bubble">{content}</div>
    {content && <CopyButton text={content} label="Copy message" />}
  </article>;

  return <article className="chat-message-assistant" aria-label="Alex's response">
    <Brand name={false} size="sm" />
    <div className="assistant-content">
      <div className="assistant-heading"><strong>Alex</strong>
        {tokenUsage?.total_tokens > 0 && <span title="Provider-reported usage">{tokenUsage.total_tokens} tokens</span>}
        {streaming && <span className="writing-indicator" role="status">Writing</span>}
      </div>
      {streaming || interrupted ? (
        <p className="streaming-text" aria-busy={streaming || undefined}>{content}</p>
      ) : <MessageContent content={content} citations={citations} onCitation={onCitation} />}
      {!!citations?.length && <Citations citations={citations} onSelect={onCitation} />}
      {!streaming && (content || onRegenerate) && <div className="message-actions">
        {content && <CopyButton text={content} />}
        {onRegenerate && <button type="button" onClick={onRegenerate} className="message-action">
          <RotateCcw size={14} aria-hidden="true" />Regenerate answer
        </button>}
        {turnId && onFeedback && <div className="message-feedback" role="group" aria-label="Response feedback saved on this device">
          {[[ThumbsUp, 'helpful', 'Helpful'], [ThumbsDown, 'unhelpful', 'Not helpful']].map(([Icon, value, label]) =>
            <button type="button" key={value} onClick={() => onFeedback(feedbackId, value)} aria-pressed={responseFeedback === value}
              aria-label={label} title={`${label} · saved on this device`} className="message-action">
              <Icon size={15} aria-hidden="true" />
            </button>)}
          {responseFeedback && <small role="status">Saved on this device</small>}
        </div>}
      </div>}
    </div>
  </article>;
}

export default React.memo(ChatMessage);
