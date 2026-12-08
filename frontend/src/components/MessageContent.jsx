import React, { lazy, Suspense } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import CopyButton from './CopyButton';

const MathMarkdown = lazy(() => import('./MathMarkdown').catch(() => ({ default: ReactMarkdown })));
const CodeTokens = lazy(() => import('./CodeTokens').catch(() => ({ default: ({ text }) => text })));

function CodeBlock({ node, children }) {
  const code = node?.children.find(child => child.tagName === 'code');
  if (!code) return <pre>{children}</pre>;
  const text = code.children.map(child => child.value || '').join('').replace(/\n$/, '');
  const language = code.properties.className?.find(name => name.startsWith('language-'))?.slice(9);
  return <div className="code-block">
    <div className="code-block-header">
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
  a: ({ children, href, node: _node, ...props }) => href
    ? <a {...props} href={href} target={href.startsWith('#') ? undefined : '_blank'} rel="noopener noreferrer">{children}</a>
    : <span>{children}</span>,
  img: ({ alt }) => alt || null,
  table: ({ children }) => <div className="overflow-x-auto rounded-lg" role="region" aria-label="Response table" tabIndex={0}>
    <table>{children}</table>
  </div>,
};

function remarkSourceLinks({ labels }) {
  const visit = node => {
    if (!node.children || ['link', 'linkReference', 'code', 'inlineCode'].includes(node.type)) return;
    node.children = node.children.flatMap(child => {
      if (child.type !== 'text') { visit(child); return [child]; }
      return child.value.split(/(\[S\d+\])/g).filter(Boolean).map(part => {
        const label = part.slice(1, -1);
        return /^\[S\d+\]$/.test(part) && labels.has(label)
          ? { type: 'link', url: `#alex-source-${label}`, children: [{ type: 'text', value: label }] }
          : { type: 'text', value: part };
      });
    });
  };
  return visit;
}

export default React.memo(function MessageContent({ content, citations = [], onCitation }) {
  const sources = new Map((citations || []).filter(citation => citation.label).map(citation => [citation.label, citation]));
  const plugins = sources.size ? [remarkGfm, [remarkSourceLinks, { labels: new Set(sources.keys()) }]] : [remarkGfm];
  const renderer = { ...components, a: props => {
    const label = props.href?.match(/^#alex-source-(S\d+)$/)?.[1];
    if (sources.has(label)) return <button type="button" aria-label={`Open source ${label}`}
      className="inline-citation"
      onClick={() => onCitation?.(sources.get(label))}>{label}</button>;
    return <components.a {...props} />;
  } };
  const props = { remarkPlugins: plugins, components: renderer, urlTransform: safeUrl, children: content };
  const hasMath = content?.includes('$$') || content?.includes('```math') || /\$(?![\s$])[^$\n]*\S\$/.test(content || '');
  const markdown = <ReactMarkdown {...props} />;
  return <div className="message-content">
    {hasMath ? <Suspense fallback={markdown}><MathMarkdown {...props} /></Suspense> : markdown}
  </div>;
});
