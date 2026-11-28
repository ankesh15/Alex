import React, { useState, useCallback, useEffect, useRef } from 'react';
import InlineStatus from './components/InlineStatus';
import { isNewConversationShortcut } from './utils/workspaceLayout';
import { AuthProvider, useAuth } from './auth/AuthProvider';
import AuthScreen from './auth/AuthScreen';
import Header from './components/Header';
import Chat from './components/Chat';
import ChatInput from './components/ChatInput';
import DocumentsView from './components/DocumentsView';
import ConversationSidebar from './components/ConversationSidebar';
import ResearchLibrary from './components/ResearchLibrary';
import { useConversationWorkspace } from './state/useConversationWorkspace';
import { deleteWorkspace, listWorkspaces, listWorkspaceCleanup } from './services/api';

export default function App() {
  return <AuthProvider><ProtectedApp /></AuthProvider>;
}
function ProtectedApp() {
  const { user, loading, error, restore } = useAuth();
  if (loading) return <main className="min-h-screen flex items-center justify-center bg-slate-50" role="status">Checking your session…</main>;
  if (error) return <main className="min-h-screen flex flex-col items-center justify-center bg-slate-50 gap-3"><p role="alert">{error}</p><button onClick={restore} className="text-sky-700 underline">Try again</button></main>;
  return user ? <WorkspaceHub key={user.id} /> : <AuthScreen />;
}

function WorkspaceHub() {
  const [spaces, setSpaces] = useState([]);
  const [selected, setSelected] = useState(null);
  const [initialTab, setInitialTab] = useState('chat');
  const [error, setError] = useState(null);
  const [refresh, setRefresh] = useState(0);
  const [pendingCleanup, setPendingCleanup] = useState([]);
  const [cleaning, setCleaning] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([listWorkspaces(abort.signal), listWorkspaceCleanup(abort.signal)]).then(([items, pending]) => {
      if (!abort.signal.aborted) { setSpaces(items); setPendingCleanup(pending); }
    })
      .catch(err => { if (!abort.signal.aborted) setError(err.message); });
    return () => abort.abort();
  }, [refresh]);
  const choose = (id, tab = 'chat') => { setInitialTab(tab); setSelected(id || null); };
  const save = (item, removed, cleanupPending) => {
    setSpaces(current => item ? [item, ...current.filter(space => space.id !== item.id)]
      : current.filter(space => space.id !== removed));
    if (cleanupPending) setPendingCleanup(current => [...new Set([...current, removed])]);
    choose(item?.id, 'research');
    setRefresh(value => value + 1);
  };
  const retryCleanup = async () => {
    setCleaning(true);
    setError(null);
    try {
      for (const id of pendingCleanup) {
        const result = await deleteWorkspace(id);
        if (!result.cleanup_pending) setPendingCleanup(current => current.filter(item => item !== id));
      }
    } catch (err) { setError(err.message); }
    finally { setCleaning(false); setRefresh(value => value + 1); }
  };
  const workspace = spaces.find(space => space.id === selected);
  return <Workspace key={selected || 'personal'} workspace={workspace} spaces={spaces} onChoose={choose}
    onWorkspaceChange={save} initialTab={initialTab} workspaceError={error}
    pendingWorkspaceCleanup={pendingCleanup.length} cleaningWorkspaces={cleaning} onRetryWorkspaceCleanup={retryCleanup}
    onRetryWorkspaces={() => { setError(null); setRefresh(value => value + 1); }} />;
}

function Workspace({ workspace, spaces, onChoose, onWorkspaceChange, initialTab, workspaceError, onRetryWorkspaces,
  pendingWorkspaceCleanup, cleaningWorkspaces, onRetryWorkspaceCleanup }) {
  const { user, logout } = useAuth();
  const [logoutError, setLogoutError] = useState(null);
  const [attachmentError, setAttachmentError] = useState(null);
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const handleLogout = async () => {
    setIsLoggingOut(true); setLogoutError(null);
    try { await logout(); } catch (err) { setLogoutError(err.message); }
    finally { setIsLoggingOut(false); }
  };
  const [activeTab, setActiveTab] = useState(initialTab);
  const [draft, setDraft] = useState('');
  const [cleanupError, setCleanupError] = useState(null);
  const [desktop, setDesktop] = useState(() => window.matchMedia('(min-width: 1024px)').matches);
  const [historyOpen, setHistoryOpen] = useState(desktop);
  const shellRef = useRef(null);
  const sidebarToggleRef = useRef(null);
  const closeHistory = useCallback(() => setHistoryOpen(false), []);
  const [state, controller] = useConversationWorkspace(user.id, workspace?.id);
  const readyDocuments = state.documents.filter(document => document.status === 'READY');
  const currentId = state.active?.id;
  const selection = state.selectionVersion;
  const processingDocuments = state.documents.some(document => ['PENDING', 'PROCESSING'].includes(document.status)
    || ['PENDING', 'PROCESSING'].includes(document.reindex_status));
  const newChat = useCallback(async () => {
    if (controller.getState().creating) return;
    setActiveTab('chat');
    setDraft('');
    await controller.create();
  }, [controller]);
  const navigate = tab => { setActiveTab(tab); if (!desktop) setHistoryOpen(false); };
  useEffect(() => {
    const media = window.matchMedia('(min-width: 1024px)');
    const resize = event => { setDesktop(event.matches); setHistoryOpen(event.matches); };
    media.addEventListener('change', resize);
    return () => media.removeEventListener('change', resize);
  }, []);
  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = previousOverflow; };
  }, []);
  useEffect(() => {
    const viewport = window.visualViewport;
    if (!viewport) return;
    const resize = () => {
      if (viewport.scale === 1) shellRef.current?.style.setProperty('--alex-workspace-height', `${viewport.height}px`);
    };
    resize();
    viewport.addEventListener('resize', resize);
    return () => viewport.removeEventListener('resize', resize);
  }, []);
  useEffect(() => {
    const shortcut = event => {
      if (!document.querySelector('dialog[open]') && isNewConversationShortcut(event)) {
        event.preventDefault();
        if (!desktop) setHistoryOpen(false);
        newChat();
      }
    };
    document.addEventListener('keydown', shortcut);
    return () => document.removeEventListener('keydown', shortcut);
  }, [newChat, desktop]);
  useEffect(() => {
    if (!currentId || !processingDocuments) return;
    let active = true;
    let timer;
    const poll = async () => {
      await controller.refreshDocuments(selection, true);
      if (active) timer = setTimeout(poll, 1500);
    };
    timer = setTimeout(poll, 1500);
    return () => { active = false; clearTimeout(timer); };
  }, [controller, currentId, processingDocuments, selection]);
  const selectChat = (id, tab = 'chat') => { setActiveTab(tab); setDraft(''); controller.open(id); };
  const retryCleanup = async () => {
    setCleanupError(null);
    try { await controller.delete(state.cleanupRetryId); }
    catch (error) { setCleanupError(error.message); }
  };
  const attachFile = file => {
    if (!file) return;
    setAttachmentError(null);
    const extension = file.name.split('.').pop()?.toLowerCase();
    if (!['pdf', 'docx', 'txt'].includes(extension)) { setAttachmentError('Please attach a PDF, DOCX, or TXT file.'); return; }
    if (state.maxUploadSizeMb && file.size > state.maxUploadSizeMb * 1024 * 1024) {
      setAttachmentError(`File exceeds the ${state.maxUploadSizeMb} MB size limit.`);
      return;
    }
    controller.upload(file);
  };
  return (
    <div ref={shellRef} className="app-shell flex flex-col bg-slate-50 text-slate-900 overflow-hidden">
      <Header toggleRef={sidebarToggleRef} drawerOpen={!desktop && historyOpen}
        onNewChat={newChat} userEmail={user.email} onLogout={handleLogout} isLoggingOut={isLoggingOut}
        onToggleHistory={() => setHistoryOpen(value => !value)} historyOpen={historyOpen} isCreating={state.creating} />
      {logoutError && <InlineStatus error onDismiss={() => setLogoutError(null)}>{logoutError}</InlineStatus>}
      <div className="flex-1 flex min-h-0 relative">
        <ConversationSidebar toggleRef={sidebarToggleRef} desktop={desktop} activeTab={activeTab} onNavigate={navigate} documentCount={readyDocuments.length}
          onExpand={() => setHistoryOpen(true)} open={historyOpen} onClose={closeHistory} state={state} controller={controller} onSelect={selectChat} onNew={newChat} />
        <main inert={!desktop && historyOpen ? '' : undefined} id="workspace" className="flex-1 min-w-0 flex flex-col overflow-hidden relative">
          <div className="px-4 sm:px-6 py-3 border-b border-slate-200/70 bg-white flex flex-wrap items-center gap-2 sm:gap-4">
            <select aria-label="Research workspace" value={workspace?.id || ''} onChange={event => onChoose(event.target.value)}
              className="max-w-52 rounded-lg border border-slate-200 px-2 py-1 text-sm">
              <option value="">Personal chats</option>
              {spaces.map(space => <option key={space.id} value={space.id}>{space.title}</option>)}
            </select>
            <button type="button" className="text-xs text-sky-800 underline" onClick={() => {
              if (workspace) onChoose(null, 'research');
              else navigate('research');
            }}>New workspace</button>
            <h1 className="min-w-0 flex-1 text-sm font-medium text-slate-700 truncate">
              {activeTab === 'research' ? workspace?.title || 'Research workspaces' : state.active?.title || 'Start a conversation'}
            </h1>
          </div>
          {workspaceError && <InlineStatus error>{workspaceError}<button type="button" onClick={onRetryWorkspaces} className="ml-2 text-sky-700 underline">Retry</button></InlineStatus>}
          {pendingWorkspaceCleanup > 0 && <InlineStatus>Some files from deleted workspaces still need cleanup.
            <button type="button" disabled={cleaningWorkspaces} onClick={onRetryWorkspaceCleanup}
              className="ml-2 text-sky-700 underline">Retry workspace file cleanup</button>
          </InlineStatus>}
          {state.notice && <InlineStatus onDismiss={() => controller.dismissNotice()}>{state.notice}</InlineStatus>}
          {state.cleanupRetryId && <InlineStatus error={!!cleanupError}>{cleanupError || 'Some files from a deleted conversation still need cleanup.'}<button type="button" disabled={!!state.mutationId} onClick={retryCleanup} className="ml-2 text-sky-700 underline">Retry file cleanup</button></InlineStatus>}
          {state.documentsError && activeTab === 'chat' && <InlineStatus error>{state.documentsError}{currentId && <button type="button" disabled={state.documentsLoading} onClick={() => controller.refreshDocuments(selection)} className="ml-2 text-sky-700 underline">Refresh documents</button>}</InlineStatus>}
          {attachmentError && <InlineStatus error onDismiss={() => setAttachmentError(null)}>{attachmentError}</InlineStatus>}
          {activeTab === 'research' ? <ResearchLibrary workspace={workspace}
            onWorkspaceChange={onWorkspaceChange} onOpenChat={selectChat} /> : activeTab === 'chat' ? (
            <>
              {state.researchProgress && (state.isSending || state.researchProgress.warnings?.length > 0)
                && <div role="status" aria-live="polite" className="border-b bg-sky-50 px-4 py-2 text-xs text-slate-700">
                  {state.isSending && <span>{state.researchProgress.message} · {state.researchProgress.sources} passages</span>}
                  {state.researchProgress.warnings?.map(warning => <p key={warning}>{warning}</p>)}
                </div>}
              <Chat key={`${currentId || 'empty'}:${selection}`} messages={state.messages} isLoading={state.isSending} hasReadyDocuments={readyDocuments.length > 0}
                onSelectSuggestion={(text, scope) => controller.send(text, scope)} historyLoading={state.historyLoading}
                historyError={state.historyError} onRetryHistory={() => currentId ? controller.open(currentId) : controller.create()}
                hasOlder={state.beforeTurn !== null} olderLoading={state.olderLoading} onLoadOlder={() => controller.loadOlder()} onRecover={() => currentId && controller.open(currentId)}
                generationIssue={state.generationIssue} onRetryGeneration={() => controller.retryGeneration()}
                onRegenerate={() => controller.regenerate()} />
              <div className="composer-dock">
                <ChatInput key={`${currentId || 'empty'}:${selection}`} text={draft} onTextChange={setDraft}
                onSendMessage={(text, filters, includeWeb) => controller.send(text, null, () => setDraft(''), filters, includeWeb)} sendDisabled={!!state.mutationId}
                deepAvailable={!!workspace}
                isLoading={state.isSending || state.historyLoading || state.creating || (!!state.historyError && !state.messages.length)}
                onStopGeneration={state.isSending ? () => controller.stopGeneration() : undefined}
                documents={state.documents} selectedScope={state.scope} onScopeChange={scope => controller.setScope(scope)}
                onAttachFile={attachFile} attachedFiles={state.attachedFiles} onRemoveAttachment={id => controller.removeAttachment(id)}
                isUploadingAttachment={state.isUploading} />
              </div>
            </>
          ) : currentId && !state.historyLoading ? (
            <DocumentsView key={`${currentId}:${selection}`} documents={state.documents} chatId={currentId}
              isLoading={state.documentsLoading} error={state.documentsError} onRetry={() => controller.refreshDocuments(selection)}
              maxUploadSizeMb={state.maxUploadSizeMb} onUploadSettled={() => controller.refreshDocuments(selection)}
              onDocumentDeleted={id => controller.documentDeleted(id, selection)}
              onBackToChat={() => setActiveTab('chat')} />
          ) : <div className="p-6 text-center text-sm text-slate-500">{state.historyLoading ? 'Loading conversation…' : 'Create or select a conversation to upload documents.'}<button type="button" onClick={newChat} disabled={state.creating} className="block mx-auto mt-3 text-sky-700 underline">New conversation</button></div>}
        </main>
      </div>
    </div>
  );
}
