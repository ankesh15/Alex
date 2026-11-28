import { afterEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { readChatEvents } from '../src/services/eventStream.js';
import { clearAuthSession, signIn, streamChat } from '../src/services/api.js';

const originalFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = originalFetch; clearAuthSession(); });

function fragments(text) {
  const bytes = new TextEncoder().encode(text);
  return new ReadableStream({
    start(controller) {
      for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    },
  });
}

test('SSE parses split UTF-8, CRLF, multiline data and heartbeat comments', async () => {
  const wire = ': keep-alive\r\n\r\nevent: delta\r\ndata: {"text":\r\ndata: "Hello 🌱"}\r\n\r\n'
    + 'event: done\ndata: {"revision":1,"messages":[]}\n\n';
  const deltas = [];
  const receipt = await readChatEvents(fragments(wire), text => deltas.push(text));
  assert.deepEqual(deltas, ['Hello 🌱']);
  assert.equal(receipt.revision, 1);
});

test('interruption without a receipt surfaces retry and preserves received text', async () => {
  const deltas = [];
  await assert.rejects(readChatEvents(fragments('event: delta\ndata: {"text":"Partial"}\n\n'),
    text => deltas.push(text)), /before Alex confirmed/);
  assert.deepEqual(deltas, ['Partial']);
});

test('chat posts a credentialed CSRF-bound request and forwards cancellation', async () => {
  const abort = new AbortController();
  globalThis.fetch = async (url, options) => {
    if (url.endsWith('/auth/login')) return { ok: true, json: async () => ({ csrf_token: 'session-csrf' }) };
    assert.equal(url, '/api/v1/chat/stream');
    assert.equal(options.method, 'POST');
    assert.equal(options.credentials, 'include');
    assert.equal(options.headers['X-CSRF-Token'], 'session-csrf');
    assert.equal(options.headers.Accept, 'text/event-stream');
    assert.equal(options.signal, abort.signal);
    assert.equal(JSON.parse(options.body).chat_id, 'chat-a');
    return new Response(fragments('event: done\ndata: {"revision":1,"messages":[]}\n\n'),
      { headers: { 'Content-Type': 'text/event-stream; charset=utf-8' } });
  };
  await signIn('test@example.test', 'dummy');
  assert.equal((await streamChat({ chat_id: 'chat-a' }, () => {}, abort.signal)).revision, 1);
});

test('research progress events remain separate from answer deltas and the committed receipt', async () => {
  const progress = [];
  const deltas = [];
  const source = 'event: progress\ndata: {"stage":"verification","message":"Reviewing evidence","sources":2}\n\n'
    + 'event: delta\ndata: {"text":"Report"}\n\n'
    + 'event: done\ndata: {"revision":2,"messages":[]}\n\n';
  const receipt = await readChatEvents(fragments(source), text => deltas.push(text), status => progress.push(status));
  assert.deepEqual(deltas, ['Report']);
  assert.deepEqual(progress, [{ stage: 'verification', message: 'Reviewing evidence', sources: 2 }]);
  assert.equal(receipt.revision, 2);
});
