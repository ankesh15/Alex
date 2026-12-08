function requestUuid() {
  if (globalThis.crypto.randomUUID) return globalThis.crypto.randomUUID();
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

// A client view of the API, never a second persistent message store.
export function createConversationWorkspace({ api, userId, storage = null, workspaceId = null }) {
  const storageKey = `alex.activeConversation.${userId}${workspaceId ? `.${workspaceId}` : ''}`;
  let epoch = 0;
  let listEpoch = 0;
  let documentsEpoch = 0;
  let alive = true;
  const listeners = new Set();
  const busy = new Map();
  const deleted = new Set();
  let state = {
    conversations: [], nextCursor: null, listLoading: false, listError: null,
    active: null, messages: [], documents: [], attachedFiles: [], scope: 'general',
    selectionVersion: 0, historyLoading: false, historyError: null, beforeTurn: null,
    throughTurn: null, olderLoading: false, isSending: false, isUploading: false,
    creating: false, mutationId: null, documentsLoading: false, documentsError: null, notice: null,
    busyIds: [], cleanupRetryId: null,
    generationIssue: null, researchProgress: null, researchSteps: [], pendingScopeDocumentId: null, maxUploadSizeMb: null,
  };
  const patch = values => {
    if (!alive) return;
    state = { ...state, ...values };
    listeners.forEach(listener => listener(state));
  };
  const current = token => alive && token === epoch;
  const remember = id => {
    try { if (id) storage?.setItem(storageKey, id); else storage?.removeItem(storageKey); } catch { /* Private mode may disable storage. */ }
  };
  const reset = values => patch({ active: null, messages: [], documents: [], attachedFiles: [], scope: 'general',
    historyError: null, beforeTurn: null, throughTurn: null, olderLoading: false, documentsError: null,
    isSending: false, isUploading: false, documentsLoading: false, generationIssue: null,
    pendingScopeDocumentId: null, researchProgress: null, researchSteps: [], ...values });
  const unique = items => [...new Map(items.map(item => [item.id, item])).values()];

  async function runGeneration(operation, onAccepted) {
    const { payload, originalAssistant, attachments } = operation;
    const { chat_id: id, request_id: requestId } = payload;
    const token = epoch;
    const abort = new AbortController();
    busy.set(id, abort);
    const assistantId = originalAssistant?.id ?? `pending-${requestId}:assistant`;
    const assistant = { id: assistantId, role: 'assistant', content: '', streaming: true, optimistic: !originalAssistant };
    const base = state.messages.filter(message => !message.optimistic);
    const messages = originalAssistant
      ? base.map(message => message.id === assistantId ? assistant : message)
      : [...base, { id: `pending-${requestId}:user`, role: 'user', content: payload.question, attachments, optimistic: true }, assistant];
    onAccepted?.();
    patch({ messages, isSending: true, generationIssue: null, researchProgress: null, researchSteps: [], busyIds: [...busy.keys()], notice: null });

    let answer = '';
    let scheduled = null;
    let reload = false;
    const publishDelta = () => {
      scheduled = null;
      if (current(token)) patch({ messages: state.messages.map(message => message.id === assistantId
        ? { ...assistant, content: answer } : message) });
    };
    const onDelta = text => {
      answer += text;
      if (current(token) && scheduled === null) {
        scheduled = typeof requestAnimationFrame === 'function' ? requestAnimationFrame(publishDelta) : setTimeout(publishDelta, 16);
      }
    };
    const cancelPublish = () => {
      if (scheduled === null) return;
      if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(scheduled);
      else clearTimeout(scheduled);
      scheduled = null;
    };

    try {
      const result = await api.streamChat(payload, onDelta, abort.signal, progress => {
        if (!current(token)) return;
        const steps = state.researchSteps;
        const previous = steps.at(-1);
        const timeline = previous?.stage === progress.stage ? [...steps.slice(0, -1), progress] : [...steps, progress];
        patch({ researchProgress: progress, researchSteps: timeline.slice(-20) });
      });
      cancelPublish();
      if (current(token)) {
        const received = new Set(result.messages.map(message => message.id));
        patch({ messages: [...state.messages.filter(message => !message.optimistic && !received.has(message.id)),
          ...result.messages.map(message => message.role === 'user' && attachments?.length ? { ...message, attachments } : message)],
          active: { ...state.active, revision: result.revision } });
        if (result.revision > payload.expected_revision + 1) {
          reload = true;
        } else {
          try {
            const conversation = await api.fetchConversation(id);
            if (current(token) && conversation.revision === result.revision) patch({ active: conversation });
            else if (current(token) && conversation.revision > result.revision) reload = true;
          } catch { /* The committed revision is already in the stream receipt. */ }
        }
      }
    } catch (error) {
      if (current(token)) {
        const stopped = abort.signal.aborted;
        const message = stopped ? 'Generation stopped. Retry to generate an answer or recover one already saved.' : error.message;
        patch({ messages: state.messages.map(item => item.id === assistantId
          ? originalAssistant || { ...assistant, content: answer, streaming: false, interrupted: true }
          : item), generationIssue: { operation, message, canRetry: error.status !== 409 && error.retryable !== false, stopped } });
      }
    } finally {
      cancelPublish();
      busy.delete(id);
      patch({ busyIds: [...busy.keys()] });
      if (alive && state.active?.id === id && !deleted.has(id)) {
        if (reload || !current(token)) await controller.open(id);
        else patch({ isSending: false });
      }
      if (alive) controller.refreshList();
    }
  }

  const controller = {
    getState: () => state,
    subscribe(listener) { listeners.add(listener); listener(state); return () => listeners.delete(listener); },
    deactivate() { alive = false; epoch += 1; listEpoch += 1; for (const run of busy.values()) run.abort(); },
    async initialize() {
      alive = true;
      const token = ++epoch;
      const page = await controller.refreshList();
      if (!current(token)) return;
      let preferred = null;
      try { preferred = storage?.getItem(storageKey); } catch { /* Preferences are optional. */ }
      if (preferred) {
        const preferredEpoch = epoch + 1;
        const opened = await controller.open(preferred);
        if (opened || state.historyError || !alive || epoch !== preferredEpoch) return;
        // A deleted preference falls back to the first owned conversation.
      }
      if (page?.conversations.length && !state.active) await controller.open(page.conversations[0].id);
    },
    async refreshList() {
      const token = ++listEpoch;
      patch({ listLoading: true, listError: null });
      try {
        const page = await api.listConversations();
        if (alive && token === listEpoch) patch({ conversations: page.conversations.filter(c => !deleted.has(c.id)), nextCursor: page.next_cursor });
        return page;
      } catch (error) {
        if (alive && token === listEpoch) patch({ listError: error.message });
        return null;
      } finally { if (alive && token === listEpoch) patch({ listLoading: false }); }
    },
    async loadMore() {
      if (!state.nextCursor || state.listLoading) return;
      const token = ++listEpoch;
      const cursor = state.nextCursor;
      patch({ listLoading: true, listError: null });
      try {
        const page = await api.listConversations(cursor);
        if (alive && token === listEpoch) patch({ conversations: unique([...state.conversations, ...page.conversations]).filter(c => !deleted.has(c.id)), nextCursor: page.next_cursor });
      } catch (error) { if (alive && token === listEpoch) patch({ listError: error.message }); }
      finally { if (alive && token === listEpoch) patch({ listLoading: false }); }
    },
    async open(id) {
      if (deleted.has(id)) return false;
      const token = ++epoch;
      const documentsToken = ++documentsEpoch;
      reset({ selectionVersion: token, active: state.conversations.find(c => c.id === id) || { id, title: 'Conversation' },
        historyLoading: true, isSending: busy.has(id), creating: false });
      try {
        const [conversation, history, documentsResult] = await Promise.all([
          api.fetchConversation(id), api.fetchMessages(id),
          api.fetchDocuments(id).then(page => ({ page }), error => ({ error })),
        ]);
        if (!current(token)) return false;
        const { page: docs, error: documentsError } = documentsResult;
        const useInitialDocuments = documentsToken === documentsEpoch;
        let scope = history.messages.at(-1)?.scope || conversation.last_scope || 'general';
        if (scope === 'deep:web') scope = 'deep';
        let notice = null;
        if (scope.startsWith('document:')) {
          scope = scope.slice('document:'.length);
          if (useInitialDocuments && docs && !docs.documents.some(d => d.id === scope && d.status === 'READY')) {
            scope = 'all'; notice = 'The previous document is unavailable. Using all remaining conversation documents.';
          }
        }
        patch({ active: { ...conversation, revision: history.through_turn }, messages: history.messages,
          ...(useInitialDocuments ? { documents: docs?.documents || [], documentsError: documentsError?.message || null,
            maxUploadSizeMb: docs?.max_upload_size_mb ?? state.maxUploadSizeMb } : {}),
          beforeTurn: history.next_before_turn, throughTurn: history.through_turn, scope, notice });
        remember(id);
        return true;
      } catch (error) {
        if (!current(token)) return false;
        if (error.status === 404) { reset({ active: null, historyLoading: false, notice: 'That conversation is no longer available.' }); remember(null); }
        else patch({ historyError: error.message });
        return false;
      } finally { if (current(token)) patch({ historyLoading: false }); }
    },
    async create() {
      if (state.creating) return null;
      const token = ++epoch;
      reset({ selectionVersion: token, creating: true, historyLoading: true, notice: null });
      try {
        const conversation = await api.createConversation();
        if (alive) controller.refreshList();
        if (!current(token)) return null;
        const openToken = epoch + 1;
        const opened = await controller.open(conversation.id);
        if (opened && current(openToken)) patch({ notice: 'Conversation created.' });
        return opened ? conversation : null;
      } catch (error) { if (current(token)) patch({ historyError: error.message }); return null; }
      finally { if (current(token)) patch({ creating: false, historyLoading: false }); }
    },
    async loadOlder() {
      if (!state.active || state.beforeTurn === null || state.olderLoading || state.historyLoading) return;
      const token = epoch;
      const id = state.active.id;
      patch({ olderLoading: true, historyError: null });
      try {
        const page = await api.fetchMessages(id, { beforeTurn: state.beforeTurn, throughTurn: state.throughTurn });
        if (current(token)) patch({ messages: unique([...page.messages, ...state.messages]), beforeTurn: page.next_before_turn });
      } catch (error) { if (current(token)) patch({ historyError: error.message }); }
      finally { if (current(token)) patch({ olderLoading: false }); }
    },
    async rename(id, title) {
      if (busy.has(id) || state.mutationId) return;
      patch({ mutationId: id });
      try {
        const conversation = await api.renameConversation(id, title);
        if (!alive) return;
        patch({ conversations: state.conversations.map(c => c.id === id ? conversation : c),
          active: state.active?.id === id ? { ...state.active, ...conversation } : state.active,
          notice: 'Conversation renamed.' });
        await controller.refreshList();
      } finally { patch({ mutationId: null }); }
    },
    async delete(id) {
      if (state.mutationId) return;
      patch({ mutationId: id });
      try {
        const result = await api.deleteConversation(id);
        if (!alive) return;
        busy.get(id)?.abort();
        deleted.add(id);
        listEpoch += 1;
        if (state.active?.id === id) { epoch += 1; reset({ selectionVersion: epoch, historyLoading: false }); remember(null); }
        patch({ conversations: state.conversations.filter(c => c.id !== id),
          notice: result.cleanup_pending ? null : 'Conversation deleted.',
          cleanupRetryId: result.cleanup_pending ? id : null });
        await controller.refreshList();
      } finally { patch({ mutationId: null }); }
    },
    dismissNotice() { patch({ notice: null }); },
    setScope(scope) { patch({ scope, pendingScopeDocumentId: null }); },
    removeAttachment(id) { patch({ attachedFiles: state.attachedFiles.filter(d => d.id !== id),
      pendingScopeDocumentId: state.pendingScopeDocumentId === id ? null : state.pendingScopeDocumentId,
      scope: state.scope === id ? 'all' : state.scope }); },
    documentDeleted(id, token = epoch) {
      if (!current(token)) return;
      documentsEpoch += 1;
      patch({ documents: state.documents.filter(d => d.id !== id), documentsLoading: false,
        attachedFiles: state.attachedFiles.filter(d => d.id !== id),
        pendingScopeDocumentId: state.pendingScopeDocumentId === id ? null : state.pendingScopeDocumentId,
        scope: state.scope === id ? 'all' : state.scope });
    },
    async refreshDocuments(token = epoch, background = false) {
      if (!state.active || !current(token)) return;
      const id = state.active.id;
      const documentsToken = ++documentsEpoch;
      const currentRead = () => current(token) && documentsToken === documentsEpoch;
      if (!background) patch({ documentsLoading: true, documentsError: null });
      try {
        const page = await api.fetchDocuments(id);
        if (currentRead()) {
          const byId = new Map(page.documents.map(document => [document.id, document]));
          const awaited = byId.get(state.pendingScopeDocumentId);
          patch({ documents: page.documents, maxUploadSizeMb: page.max_upload_size_mb ?? state.maxUploadSizeMb,
            attachedFiles: state.attachedFiles.map(document => byId.get(document.id)).filter(Boolean),
            ...(awaited?.status === 'READY' ? { scope: state.scope === 'deep' ? 'deep' : awaited.id, pendingScopeDocumentId: null,
              notice: `${awaited.filename} is ready to use.` } : {}) });
        }
      } catch (error) { if (!background && currentRead()) patch({ documentsError: error.message }); }
      finally { if (currentRead()) patch({ documentsLoading: false }); }
    },
    async upload(file) {
      if (state.isUploading || state.historyLoading) return;
      const keepDeepResearch = state.scope === 'deep';
      if (!state.active && !await controller.create()) return;
      const token = epoch;
      const id = state.active.id;
      patch({ isUploading: true, documentsError: null, ...(keepDeepResearch ? { scope: 'deep' } : {}) });
      try {
        const document = await api.uploadDocument(file, id);
        if (current(token)) {
          documentsEpoch += 1;
          const documents = unique([...state.documents, document]);
          patch({ documentsLoading: false });
          if (document.status === 'READY') patch({ documents, attachedFiles: unique([...state.attachedFiles, document]),
            scope: state.scope === 'deep' ? 'deep' : document.id,
            notice: `${document.filename || 'Document'} is ready to use.` });
          else if (document.status === 'FAILED') patch({ documents, documentsError: 'This file could not be indexed. Retry it in Documents.' });
          else patch({ documents, attachedFiles: unique([...state.attachedFiles, document]),
            pendingScopeDocumentId: document.id, notice: document.duplicate ? 'This file is already queued or processing.' : 'Document queued for indexing.' });
        }
        if (alive) controller.refreshList();
      } catch (error) { if (current(token)) patch({ documentsError: error.message }); }
      finally {
        if (current(token)) patch({ isUploading: false });
        else if (alive && state.active?.id === id) await controller.refreshDocuments(epoch);
      }
    },
    async send(text, overrideScope = null, onAccepted, filters = null, includeWeb = false) {
      if (!text.trim() || state.historyLoading || state.isUploading || state.mutationId || busy.has(state.active?.id)) return;
      const scope = overrideScope || state.scope;
      if (!state.active && !await controller.create()) return;
      const documentId = ['general', 'all', 'deep'].includes(scope) ? null : scope;
      const attachments = state.attachedFiles.filter(document => document.status === 'READY' && scope !== 'general'
        && (scope === 'all' || scope === 'deep' || document.id === documentId));
      patch({ attachedFiles: state.attachedFiles.filter(document => !attachments.includes(document)), scope });
      await runGeneration({ attachments, payload: { chat_id: state.active.id, request_id: requestUuid(),
        expected_revision: state.active.revision ?? 0, question: text.trim(), scope: documentId ? 'document' : scope,
        ...(documentId ? { document_id: documentId } : {}),
        ...(scope === 'deep' && includeWeb ? { include_web: true } : {}),
        ...(scope !== 'general' && filters ? { retrieval_filters: filters } : {}) } }, onAccepted);
    },
    stopGeneration() { busy.get(state.active?.id)?.abort(); },
    async retryGeneration() {
      const issue = state.generationIssue;
      if (!issue?.canRetry || state.mutationId || busy.has(state.active?.id)) return;
      await runGeneration(issue.operation);
    },
    async regenerate() {
      const last = state.messages.at(-1);
      if (!state.active || !last?.turn_id || last.role !== 'assistant' || state.generationIssue || state.mutationId
          || state.historyLoading || busy.has(state.active.id)) return;
      await runGeneration({ originalAssistant: last, attachments: state.messages.at(-2)?.attachments,
        payload: { chat_id: state.active.id, request_id: requestUuid(),
        expected_revision: state.active.revision, regenerate_turn_id: last.turn_id } });
    },
  };
  return controller;
}
