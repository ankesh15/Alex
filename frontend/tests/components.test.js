import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

// Compile JSX with the project's existing Vite toolchain; no browser or HTTP access.
let compiler;
let Header, Sidebar, ChatInput, ChatMessage, CodeTokens, DocumentList, CitationViewer, reliableBoxes;
before(async () => {
  compiler = await createServer({
    server: { middlewareMode: true, hmr: false, ws: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    appType: 'custom',
  });
  Header = (await compiler.ssrLoadModule('/src/components/Header.jsx')).default;
  Sidebar = (await compiler.ssrLoadModule('/src/components/ConversationSidebar.jsx')).default;
  ChatInput = (await compiler.ssrLoadModule('/src/components/ChatInput.jsx')).default;
  ChatMessage = (await compiler.ssrLoadModule('/src/components/ChatMessage.jsx')).default;
  CodeTokens = (await compiler.ssrLoadModule('/src/components/CodeTokens.jsx')).default;
  DocumentList = (await compiler.ssrLoadModule('/src/components/DocumentList.jsx')).default;
  ({ default: CitationViewer, reliableBoxes } = await compiler.ssrLoadModule('/src/components/CitationViewer.jsx'));
});
after(async () => { await compiler?.close(); });
const render = (Component, props = {}) => renderToStaticMarkup(React.createElement(Component, props));
const state = { conversations: [{ id: 'owned', title: 'Research notes', updated_at: '2026-10-23T00:00:00Z' }],
  active: { id: 'owned' }, busyIds: [] };

test('header keeps only branding, navigation toggle, New Chat and authentication', () => {
  const html = render(Header, { historyOpen: true, userEmail: 'fixture@example.test' });
  assert.match(html, /Toggle sidebar/);
  assert.match(html, /Start a new conversation/);
  assert.match(html, /Sign out/);
  assert.doesNotMatch(html, /Ask Alex|Documents|Research — coming soon/);
});

test('expanded sidebar contains ordered destinations, Research and owned history actions', () => {
  const html = render(Sidebar, { open: true, desktop: true, activeTab: 'documents', documentCount: 2, state });
  const ask = html.indexOf('aria-label="Ask Alex"');
  const documents = html.indexOf('aria-label="Documents"');
  const research = html.indexOf('aria-label="Research"');
  assert.ok(ask < documents && documents < research && research < html.indexOf('Conversations'));
  assert.match(html, /aria-label="Documents" aria-pressed="true"/);
  assert.match(html, /aria-label="Research" aria-pressed="false"/);
  assert.match(html, /Rename Research notes/);
  assert.match(html, /Delete Research notes/);
  assert.match(html, /<time/);
});

test('collapsed sidebar retains labelled icon navigation without rendering the history', () => {
  const html = render(Sidebar, { open: false, desktop: true, activeTab: 'chat', state });
  assert.match(html, /Expand sidebar/);
  assert.match(html, /aria-label="Ask Alex" aria-pressed="true"/);
  assert.match(html, /aria-label="Documents"/);
  assert.doesNotMatch(html, /Research notes|Rename|Delete|New conversation/);
});

test('mobile expanded sidebar has modal semantics and an explicit close action', () => {
  const html = render(Sidebar, { open: true, desktop: false, activeTab: 'chat', state });
  assert.match(html, /role="dialog" aria-modal="true"/);
  assert.match(html, /aria-label="Close sidebar"/);
});

test('composer keeps its existing picker, scope and labelled controls for long filenames', () => {
  const html = render(ChatInput, { selectedScope: 'general', documents: [], attachedFiles: [
    { id: 'doc', filename: 'a-long-research-filename.txt', file_size: 100, file_type: 'txt' },
  ] });
  assert.match(html, /type="file" accept=".pdf,.docx,.txt"/);
  assert.match(html, /aria-label="Message Alex"/);
  assert.match(html, /aria-label="Attach a document/);
  assert.match(html, /Remove attachment a-long-research-filename.txt/);
  assert.match(html, /aria-label="Send message"/);
});

test('assistant actions copy real content and preserve source metadata while escaping HTML', () => {
  const html = render(ChatMessage, { message: { role: 'assistant', content: '**Evidence**\n\n<script>alert(1)</script>\n\n```js\nconst evidence = 1;\n```',
    citations: [{ filename: 'actual-source.txt', page_number: 3, relevance_score: 0.8 }] } });
  assert.match(html, /Copy response/);
  assert.match(html, /Copy code/);
  assert.match(html, /actual-source.txt/);
  assert.match(html, /Page 3/);
  assert.match(html, /80% similarity/);
  assert.match(html, /&lt;script&gt;/);
  assert.doesNotMatch(html, /<script>/);
});

test('syntax highlighting escapes code and falls back for unsupported languages', () => {
  const sample = 'const tag = "<script>"';
  assert.match(render(CodeTokens, { language: 'js', text: sample }), /hljs-keyword/);
  assert.match(render(CodeTokens, { language: 'unknown', text: sample }), /&lt;script&gt;/);
});

test('document progress and retry controls are available to assistive technology', () => {
  const html = render(DocumentList, { documents: [
    { id: 'processing', filename: 'working.pdf', status: 'PROCESSING', processing_progress: 35 },
    { id: 'failed', filename: 'failed.pdf', status: 'FAILED', error_message: 'Could not index the document.' },
  ] });
  assert.match(html, /aria-label="Indexing progress for working.pdf"/);
  assert.match(html, /35%/);
  assert.match(html, /Retry processing/);
});

test('Markdown renders tables and nested lists without executable links or remote images', () => {
  const content = '## Report\n\n- First\n  - Second\n\n| Key | Value |\n| --- | --- |\n| a | **b** |\n\n[unsafe](javascript:alert) ![tracking](https://example.org/pixel)';
  const html = render(ChatMessage, { message: { role: 'assistant', content } });
  assert.match(html, /Response table/);
  assert.match(html, /<strong>b<\/strong>/);
  assert.match(html, /Second/);
  assert.doesNotMatch(html, /javascript:|<img/);
});

test('generation controls have accessible labels and partial answers render as text', () => {
  assert.match(render(ChatInput, { selectedScope: 'general', isLoading: true, onStopGeneration() {} }), /Stop generation/);
  const html = render(ChatMessage, { message: { role: 'assistant', content: '<marker>', streaming: true } });
  assert.match(html, /aria-busy="true"/);
  assert.match(html, /&lt;marker&gt;/);
  assert.match(render(ChatMessage, { message: { role: 'assistant', content: 'Answer' }, onRegenerate() {} }), /Regenerate answer/);
  assert.match(render(ChatMessage, { message: { role: 'user', content: 'Question' } }), /Copy message/);
});

test('inline citation controls open only sources supplied with the answer', () => {
  const html = render(ChatMessage, { message: { role: 'assistant',
    content: 'Evidence [S1]. Unknown [S99]. `[S1]` is code.',
    citations: [{ label: 'S1', filename: 'report.pdf', page_number: 4,
      document_id: 'doc', chunk_id: 'chunk', section: 'Methods', quote: 'Supporting text' }] } });
  assert.equal((html.match(/aria-label="Open source S1"/g) || []).length, 1);
  assert.doesNotMatch(html, /aria-label="Open source S99"/);
  assert.match(html, /<code>\[S1\]<\/code>/);
  assert.match(html, /S1 · report\.pdf/);
});

test('PDF source viewer starts on the cited page and accepts only normalized boxes', () => {
  const html = render(CitationViewer, { citation: { label: 'S1', filename: 'report.pdf',
    file_type: 'pdf', document_id: 'doc', page_number: 4, quote: 'Supporting text' }, onClose() {} });
  assert.match(html, /aria-label="Close source viewer"/);
  assert.match(html, /aria-label="PDF page navigation"/);
  assert.match(html, /Page 4/);
  assert.match(html, /Supporting text/);
  const valid = [0.1, 0.2, 0.5, 0.3];
  assert.deepEqual(reliableBoxes({ boxes: [valid, [0.3, 0.2, 0.1, 0.4], [0, 0, 2, 0.5], 'bad'] }), [valid]);
});
