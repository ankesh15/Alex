export async function readChatEvents(body, onDelta, onProgress) {
  if (!body) throw new Error('The server did not return a response stream.');
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let event = '';
  let data = [];
  try {
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) break;
      buffer += decoder.decode(chunk.value, { stream: true });
      let newline;
      while ((newline = buffer.indexOf('\n')) !== -1) {
        const line = buffer.slice(0, newline).replace(/\r$/, '');
        buffer = buffer.slice(newline + 1);
        if (line.startsWith('event:')) event = line.slice(6).trim();
        else if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''));
        else if (!line) {
          if (data.length && ['delta', 'done', 'error', 'progress'].includes(event)) {
            const payload = JSON.parse(data.join('\n'));
            if (event === 'delta' && typeof payload.text === 'string') onDelta(payload.text);
            if (event === 'progress' && typeof payload.message === 'string') onProgress?.(payload);
            if (event === 'done' && Array.isArray(payload.messages) && Number.isInteger(payload.revision)) return payload;
            if (event === 'error') throw Object.assign(new Error(payload.message), { retryable: payload.retryable });
          }
          event = '';
          data = [];
        }
      }
    }
    throw new Error('The connection ended before Alex confirmed the answer. Retry to recover it.');
  } catch (error) {
    if (error instanceof SyntaxError) throw new Error('The response stream was interrupted. Retry to recover the answer.');
    if (error instanceof TypeError) throw new Error('The connection was interrupted. Retry to recover the answer.');
    throw error;
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
