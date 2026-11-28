import React, { lazy, Suspense } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import CopyButton from './CopyButton';

const CodeTokens = lazy(() => import('./CodeTokens').catch(() => ({ default: ({ text }) => text })));

function CodeBlock({ node, children }) {
  const code = node?.children.find(child => child.tagName === 'code');
  if (!code) return <pre>{children}</pre>;
  const text = code.children.map(child => child.value || '').join('').replace(/\n$/, '');
  const language = code.properties.className?.find(name => name.startsWith('language-'))?.slice(9);
  return <div className="code-block">
    <div className="flex items-center justify-between gap-3 px-4 py-1.5 border-b border-slate-200 text-xs text-slate-500">
      <span className="truncate font-mono">{language || 'Code'}</span>
      <CopyButton text={text} label="Copy code" />
    </div>
    <pre tabIndex={0} aria-label={language ? `${language} code` : 'Code'}><code>
      {language && text.length <= 40000 ? <Suspense fallback={text}><CodeTokens language={language} text={text} /></Suspense> : text}
    </code></pre>
  </div>;
}

function safeUrl(url) {
  if (/^#[a-z0-9_-]+$/i.test(url)) return url;
  try {
    const link = new URL(url);
    if (['https:', 'http:', 'mailto:'].includes(link.protocol)) return link.href;
  } catch { /* An incomplete or relative URL has no safe destination. */ }
  return '';
}

const components = {
  h1: ({ children }) => <h2>{children}</h2>,
  pre: CodeBlock,
  a: ({ children, href, node, ...props }) => href
    ? <a {...props} href={href} target={href.startsWith('#') ? undefined : '_blank'} rel="noopener noreferrer">{children}</a>
    : <span>{children}</span>,
  img: ({ alt }) => alt || null,
  table: ({ children }) => <div className="overflow-x-auto rounded-lg" role="region" aria-label="Response table" tabIndex={0}>
    <table>{children}</table>
  </div>,
};

export default React.memo(function MessageContent({ content }) {
  return <div className="message-content">
    <ReactMarkdown remarkPlugins={[remarkGfm]} components={components} urlTransform={safeUrl}>{content}</ReactMarkdown>
  </div>;
});
