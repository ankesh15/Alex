import React, { lazy, useRef, useEffect, useLayoutEffect, useState } from 'react';
import { ArrowDown, ArrowUpRight, BookOpen, GitCompareArrows, Lightbulb, ListChecks, ScanSearch, Telescope } from 'lucide-react';
import Deferred from './Deferred';
import { Brand, Button, Loading } from './ui';
import { isNearLatest, scrollAdjustment } from '../utils/workspaceLayout';

const ChatMessage = lazy(() => import('./ChatMessage'));

export function PromptSuggestions({ onSelect, onBrowse, hasReadyDocuments, research }) {
  const suggestions = research ? [
    [GitCompareArrows, 'Compare perspectives', 'Find agreements and contradictions in the evidence.',
      'Compare the main perspectives on this topic. Identify where the evidence agrees, where it conflicts, and what still needs verification.'],
    [ListChecks, 'Map the evidence', 'Organize findings and identify open questions.',
      'Map the strongest evidence across the available sources, summarize key findings, and identify important gaps for follow-up.'],
  ] : [
    [BookOpen, 'Summarize a document', 'Extract key ideas from your sources.',
      'Summarize the main findings and key points across my uploaded documents.', 'all'],
    [Lightbulb, 'Explore a concept', 'Get a clear explanation with examples.',
      'Help me explore a concept. Start with the essentials, then suggest three ways to investigate it further.', 'general'],
  ];
  return <section className="prompt-suggestions" aria-label="Suggested prompts">
    <h2>Start with a prompt</h2>
    <div className="prompt-grid">
      {suggestions.map(([Icon, title, description, prompt, scope]) =>
        <button type="button" className="prompt-card" key={title}
          onClick={() => scope === 'all' && !hasReadyDocuments ? onBrowse() : onSelect(prompt, scope || 'deep')}>
          <span className="prompt-icon"><Icon size={17} aria-hidden="true" /></span>
          <span><strong>{title}</strong><small>{description}</small></span>
          <ArrowUpRight size={15} className="prompt-arrow" aria-hidden="true" />
        </button>)}
    </div>
  </section>;
}

export default function Chat({ messages = [], isLoading, research, historyLoading = false, historyError, onRetryHistory,
  hasOlder, olderLoading, onLoadOlder, onRecover, generationIssue, onRetryGeneration, onRegenerate,
  onCitation, feedback, onFeedback }) {
  const scrollRef = useRef(null);
  const contentRef = useRef(null);
  const previous = useRef(null);
  const followLatest = useRef(true);
  const [awayFromLatest, setAwayFromLatest] = useState(false);
  const [newMessages, setNewMessages] = useState(false);

  const recordScroll = () => {
    const element = scrollRef.current;
    if (!element) return;
    const near = isNearLatest(element);
    followLatest.current = near;
    setAwayFromLatest(!near);
    if (near) setNewMessages(false);
    if (previous.current) previous.current.scrollTop = element.scrollTop;
  };

  useLayoutEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    const next = { first: messages[0]?.id, last: messages.at(-1)?.id, tailLength: messages.at(-1)?.content?.length,
      scrollHeight: element.scrollHeight, scrollTop: element.scrollTop };
    const adjustment = scrollAdjustment(previous.current, next, followLatest.current);
    if (adjustment.top !== null) element.scrollTop = adjustment.top;
    if (adjustment.newMessages) setNewMessages(true);
    previous.current = { ...next, scrollTop: element.scrollTop };
    recordScroll();
  }, [messages, isLoading]);

  useEffect(() => {
    const observer = new ResizeObserver(() => {
      const element = scrollRef.current;
      if (!element) return;
      if (followLatest.current) element.scrollTop = element.scrollHeight;
      if (previous.current) previous.current.scrollHeight = element.scrollHeight;
      recordScroll();
    });
    observer.observe(scrollRef.current);
    observer.observe(contentRef.current);
    return () => observer.disconnect();
  }, []);

  const jumpToLatest = () => {
    const element = scrollRef.current;
    followLatest.current = true;
    setNewMessages(false);
    element?.scrollTo({ top: element.scrollHeight,
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  };

  return <section className="chat-region" aria-label="Chat messages">
    <div ref={scrollRef} onScroll={recordScroll} className="chat-scroll-region" tabIndex={0} role="region" aria-label="Conversation messages">
      <div ref={contentRef} className="chat-content">
        {historyLoading && <Loading>Loading conversation…</Loading>}
        {historyError && <div role="alert" className="form-error">{historyError}
          <Button variant="link" onClick={onRetryHistory}>Retry messages</Button></div>}
        {hasOlder && <div className="older-messages"><Button variant="outline" size="sm" onClick={onLoadOlder} disabled={olderLoading}>
          {olderLoading ? 'Loading older messages…' : 'Load older messages'}</Button></div>}
        {!historyLoading && !historyError && messages.length === 0 && <div className="chat-welcome">
          <span className="welcome-symbol">{research ? <Telescope size={27} aria-hidden="true" /> : <ScanSearch size={27} aria-hidden="true" />}</span>
          <h1>{research ? 'Investigate a question.' : <>What are you <em>exploring?</em></>}</h1>
          <p>{research ? 'Describe what you want to find out. ALEX checks the evidence and builds a cited report.'
            : 'Ask a question, bring your documents, or start a deeper investigation.'}</p>
        </div>}
        {messages.length > 0 && <Deferred label="Loading conversation…"><div className="chat-transcript">
          {messages.map((message, index) => <ChatMessage key={message.id} message={message} onCitation={onCitation}
            feedback={feedback} onFeedback={onFeedback}
            onRegenerate={!isLoading && !generationIssue && index === messages.length - 1 && message.turn_id && message.role === 'assistant' ? onRegenerate : undefined} />)}
          {generationIssue && <div role={generationIssue.stopped ? 'status' : 'alert'} className="generation-issue">
            <p>{generationIssue.message}</p>
            <div className="flex flex-wrap gap-2">
              {generationIssue.canRetry && <Button variant="outline" size="sm" onClick={onRetryGeneration}>Retry answer</Button>}
              <Button variant="ghost" size="sm" onClick={onRecover}>Reload conversation</Button>
            </div>
          </div>}
          {isLoading && !messages.at(-1)?.content && <div className="chat-waiting">
            <Brand name={false} size="sm" /><Loading>{research ? 'Preparing the research…' : 'Preparing an answer…'}</Loading>
          </div>}
        </div></Deferred>}
      </div>
    </div>
    {awayFromLatest && messages.length > 0 && <div className="latest-button">
      <Button variant="outline" size="sm" onClick={jumpToLatest} aria-label="Jump to latest messages">
        <ArrowDown size={15} aria-hidden="true" />{newMessages ? 'New messages · Jump to latest' : 'Jump to latest'}
      </Button>
    </div>}
  </section>;
}
