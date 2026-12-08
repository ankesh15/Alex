import React, { lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Layers3, Telescope } from 'lucide-react';
import { useAuth } from '../auth/AuthProvider';
import Header from '../components/Header';
import Chat, { PromptSuggestions } from '../components/Chat';
import ChatInput from '../components/ChatInput';
import ConversationSidebar from '../components/ConversationSidebar';
import InlineStatus from '../components/InlineStatus';
import ResearchTimeline from '../components/ResearchTimeline';
import SourcesPanel, { collectSources } from '../components/SourcesPanel';
import { Button, EmptyState, Loading, PageHeading } from '../components/ui';
import { useConversationWorkspace } from '../state/useConversationWorkspace';
import { readFeedback, saveFeedback } from '../state/preferences';
import { workspaceRoutes } from '../state/routes';
import { isNewConversationShortcut } from '../utils/workspaceLayout';
import { deleteWorkspace, listWorkspaces, listWorkspaceCleanup } from '../services/api';

import Deferred from '../components/Deferred';

const DocumentsView = lazy(() => import('../components/DocumentsView'));
const ResearchLibrary = lazy(() => import('../components/ResearchLibrary'));
const Settings = lazy(() => import('./Settings'));
const DocumentPreview = lazy(() => import('../components/DocumentPreview'));
const CitationViewer = lazy(() => import('../components/CitationViewer'));

export default function WorkspaceHub({ tab, navigate, appearance, setAppearance }) {
  const { user } = useAuth();
  const workspaceKey = `alex.workspace.${user.id}`;
  const [selected, setSelected] = useState(() => {
    try { return localStorage.getItem(workspaceKey); } catch { return null; }
  });
  const [spaces, setSpaces] = useState([]);
  const [lookupError, setLookupError] = useState(null);
  const [workspaceCleanupError, setWorkspaceCleanupError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const [pendingCleanup, setPendingCleanup] = useState([]);
  const [cleaning, setCleaning] = useState(false);

  useEffect(() => {
    const abort = new AbortController();
    listWorkspaces(abort.signal).then(items => {
      if (!abort.signal.aborted) { setSpaces(items); setLookupError(null); }
    }).catch(err => { if (!abort.signal.aborted) setLookupError(err.message); })
      .finally(() => { if (!abort.signal.aborted) setLoading(false); });
    listWorkspaceCleanup(abort.signal).then(pending => {
      if (!abort.signal.aborted) { setPendingCleanup(pending); setWorkspaceCleanupError(null); }
    }).catch(err => {
      if (!abort.signal.aborted) setWorkspaceCleanupError(`Could not check workspace file cleanup. ${err.message}`);
    });
    return () => abort.abort();
  }, [refresh]);

  const choose = (id, destination = 'chat') => {
    setSelected(id || null);
    try {
      if (id) localStorage.setItem(workspaceKey, id);
      else localStorage.removeItem(workspaceKey);
    } catch { /* The workspace still works when storage is unavailable. */ }
    navigate(workspaceRoutes[destination]);
  };
  const save = (item, removed, cleanupPending) => {
    setSpaces(current => item ? [item, ...current.filter(space => space.id !== item.id)] : current.filter(space => space.id !== removed));
    if (cleanupPending) setPendingCleanup(current => [...new Set([...current, removed])]);
    choose(item?.id, 'workspaces');
    setRefresh(value => value + 1);
  };
  const retryCleanup = async () => {
    setCleaning(true);
    setWorkspaceCleanupError(null);
    try {
      for (const id of pendingCleanup) {
        const result = await deleteWorkspace(id);
        if (!result.cleanup_pending) setPendingCleanup(current => current.filter(item => item !== id));
      }
    } catch (err) { setWorkspaceCleanupError(err.message); }
    finally { setCleaning(false); setRefresh(value => value + 1); }
  };
  const workspace = spaces.find(space => space.id === selected);
  const retryWorkspaceList = () => {
    if (selected && !workspace) setLoading(true);
    setRefresh(value => value + 1);
  };
  if (loading && selected) return <main className="route-state"><Loading>Loading workspace…</Loading></main>;
  if (lookupError && selected && !workspace) return <main className="route-state">
    <p role="alert">Could not restore the selected workspace. {lookupError}</p>
    <Button onClick={retryWorkspaceList}>Retry workspace</Button>
    <Button variant="outline" onClick={() => choose(null)}>Open personal workspace</Button>
  </main>;
  return <Workspace key={workspace?.id || 'personal'} workspace={workspace} spaces={spaces} onChoose={choose}
    onWorkspaceChange={save} tab={tab} navigateTo={navigate} workspaceError={lookupError || workspaceCleanupError}
    appearance={appearance} setAppearance={setAppearance}
    pendingWorkspaceCleanup={pendingCleanup.length} cleaningWorkspaces={cleaning} onRetryWorkspaceCleanup={retryCleanup}
    onRetryWorkspaces={retryWorkspaceList} />;
}

const desktopQuery = '(min-width: 1024px)';
const wideQuery = '(min-width: 1220px)';
const pageTitles = { documents: 'Documents', research: 'Deep Research', workspaces: 'Workspaces', settings: 'Settings' };

function Workspace({ workspace, spaces, onChoose, onWorkspaceChange, tab, navigateTo, workspaceError, appearance, setAppearance,
  pendingWorkspaceCleanup, cleaningWorkspaces, onRetryWorkspaceCleanup, onRetryWorkspaces }) {
  const { user, logout } = useAuth();
  const [logoutError, setLogoutError] = useState(null);
  const [attachmentError, setAttachmentError] = useState(null);
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const [draft, setDraft] = useState('');
  const [cleanupError, setCleanupError] = useState(null);
  const [desktop, setDesktop] = useState(() => window.matchMedia(desktopQuery).matches);
  const [wide, setWide] = useState(() => window.matchMedia(wideQuery).matches);
  const [historyOpen, setHistoryOpen] = useState(desktop);
  const [sourcesOpen, setSourcesOpen] = useState(wide);
  const [searchRequested, setSearchRequested] = useState(false);
  const [preview, setPreview] = useState(null);
  const [citation, setCitation] = useState(null);
  const [feedback, setFeedback] = useState(() => readFeedback(user.id, workspace?.id));
  const [feedbackError, setFeedbackError] = useState(null);
  const shellRef = useRef(null);
  const sidebarToggleRef = useRef(null);
  const searchRef = useRef(null);
  const composerRef = useRef(null);
  const closeHistory = useCallback(() => setHistoryOpen(false), []);
  const [state, controller] = useConversationWorkspace(user.id, workspace?.id);

  const currentId = state.active?.id;
  const selection = state.selectionVersion;
  const readyDocuments = state.documents.filter(item => item.status === 'READY');
  const citedSources = useMemo(() => collectSources(state.messages), [state.messages]);
  const processingDocuments = state.documents.some(item => ['PENDING', 'PROCESSING'].includes(item.status)
    || ['PENDING', 'PROCESSING'].includes(item.reindex_status));
  const isChatView = tab === 'chat' || (tab === 'research' && !!workspace);
  const research = tab === 'research';
  const chatScope = state.scope === 'deep' ? 'general' : state.scope;
  const composerScope = research ? 'deep' : chatScope;
  const welcome = !state.messages.length && !state.historyLoading && !state.historyError;
  const hideMain = !desktop && historyOpen;

  const setTab = useCallback(destination => navigateTo(workspaceRoutes[destination]), [navigateTo]);
  const navigate = destination => {
    setTab(destination);
    if (!desktop) setHistoryOpen(false);
    if (!wide) setSourcesOpen(false);
  };
  const newChat = useCallback(async () => {
    if (controller.getState().creating) return;
    setTab('chat');
    setDraft('');
    await controller.create();
  }, [controller, setTab]);

  useEffect(() => {
    const large = window.matchMedia(desktopQuery);
    const extraLarge = window.matchMedia(wideQuery);
    const resizeSidebar = event => { setDesktop(event.matches); setHistoryOpen(event.matches); };
    const resizeSources = event => { setWide(event.matches); setSourcesOpen(event.matches); };
    large.addEventListener('change', resizeSidebar);
    extraLarge.addEventListener('change', resizeSources);
    return () => {
      large.removeEventListener('change', resizeSidebar);
      extraLarge.removeEventListener('change', resizeSources);
    };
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
      if (document.querySelector('dialog[open]')) return;
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setHistoryOpen(true);
        setSearchRequested(true);
      } else if (isNewConversationShortcut(event)) {
        event.preventDefault();
        if (!desktop) setHistoryOpen(false);
        newChat();
      }
    };
    document.addEventListener('keydown', shortcut);
    return () => document.removeEventListener('keydown', shortcut);
  }, [newChat, desktop]);

  useEffect(() => {
    if (searchRequested && historyOpen) {
      searchRef.current?.focus();
      setSearchRequested(false);
    }
  }, [searchRequested, historyOpen]);

  useEffect(() => {
    if (!isChatView || state.historyLoading || state.scope === composerScope) return;
    controller.setScope(composerScope);
  }, [composerScope, controller, isChatView, state.historyLoading, state.scope]);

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

  const handleLogout = async () => {
    setIsLoggingOut(true);
    setLogoutError(null);
    try { await logout(); navigateTo('/', true); }
    catch (err) { setLogoutError(err.message); }
    finally { setIsLoggingOut(false); }
  };
  const selectChat = (id, destination = 'chat') => {
    navigate(destination);
    setDraft('');
    setPreview(null);
    setCitation(null);
    return controller.open(id);
  };
  const chooseScope = scope => {
    controller.setScope(scope);
    if (scope === 'deep' && workspace) setTab('research');
    else if (research) setTab('chat');
  };
  const chooseSuggestion = (text, scope) => {
    chooseScope(scope);
    setDraft(text);
    requestAnimationFrame(() => composerRef.current?.focus());
  };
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
  const rateAnswer = (turnId, value) => {
    const updated = new Map(feedback);
    updated.delete(turnId);
    if (feedback.get(turnId) !== value) updated.set(turnId, value);
    if (!saveFeedback(user.id, workspace?.id, updated)) {
      setFeedbackError('This browser could not save response feedback.');
      return;
    }
    setFeedback(updated);
  };

  const timeline = <ResearchTimeline steps={state.researchSteps} running={state.isSending} />;
  return <div ref={shellRef} className="app-shell">
    <a className="skip-link" href="#main-content">Skip to main content</a>
    <ConversationSidebar desktop={desktop} open={historyOpen} onClose={closeHistory} onExpand={() => setHistoryOpen(true)}
      toggleRef={sidebarToggleRef} searchRef={searchRef} activeTab={tab} onNavigate={navigate}
      documentCount={readyDocuments.length} state={state} controller={controller} onSelect={selectChat} onNew={newChat}
      workspace={workspace} spaces={spaces} onChoose={onChoose} email={user.email} onLogout={handleLogout} loggingOut={isLoggingOut} />
    <div className="workspace-frame">
      <Header toggleRef={sidebarToggleRef} drawerOpen={hideMain} onNewChat={newChat}
        onToggleHistory={() => setHistoryOpen(value => !value)} historyOpen={historyOpen} isCreating={state.creating}
        workspaceName={workspace?.title} title={pageTitles[tab] || state.active?.title || 'Ask Alex'}
        onToggleSources={isChatView ? () => setSourcesOpen(value => !value) : undefined} sourcesOpen={sourcesOpen} />
      <div className="workspace-body" inert={hideMain ? '' : undefined}>
        <main id="main-content" tabIndex={-1} className="workspace-main">
          {logoutError && <InlineStatus error onDismiss={() => setLogoutError(null)}>{logoutError}</InlineStatus>}
          {workspaceError && <InlineStatus error>{workspaceError}<Button variant="link" size="sm" onClick={onRetryWorkspaces}>Retry</Button></InlineStatus>}
          {pendingWorkspaceCleanup > 0 && <InlineStatus>Some files from deleted workspaces still need cleanup.
            <Button variant="link" size="sm" disabled={cleaningWorkspaces} onClick={onRetryWorkspaceCleanup}>Retry workspace file cleanup</Button>
          </InlineStatus>}
          {state.notice && <InlineStatus onDismiss={() => controller.dismissNotice()}>{state.notice}</InlineStatus>}
          {state.cleanupRetryId && <InlineStatus error={!!cleanupError}>{cleanupError || 'Some files from a deleted conversation still need cleanup.'}
            <Button variant="link" size="sm" disabled={!!state.mutationId} onClick={retryCleanup}>Retry file cleanup</Button></InlineStatus>}
          {state.documentsError && isChatView && <InlineStatus error>{state.documentsError}
            {currentId && <Button variant="link" size="sm" disabled={state.documentsLoading} onClick={() => controller.refreshDocuments(selection)}>Refresh documents</Button>}
          </InlineStatus>}
          {attachmentError && <InlineStatus error onDismiss={() => setAttachmentError(null)}>{attachmentError}</InlineStatus>}
          {feedbackError && <InlineStatus error onDismiss={() => setFeedbackError(null)}>{feedbackError}</InlineStatus>}
          {tab === 'workspaces' ? <Deferred key="workspaces" label="Loading workspaces…">
            <ResearchLibrary workspace={workspace} spaces={spaces} onChoose={onChoose}
              onWorkspaceChange={onWorkspaceChange} onOpenChat={selectChat} onNewResearch={() => navigate('research')} />
          </Deferred> : tab === 'settings' ? <Deferred key="settings" label="Loading settings…">
            <Settings appearance={appearance} setAppearance={setAppearance} email={user.email} onLogout={handleLogout} busy={isLoggingOut} />
          </Deferred> : isChatView ? (
            <div className={`chat-surface ${welcome ? 'is-welcome' : ''}`}>
              {research && <header className="research-toolbar">
                <div><Telescope size={18} aria-hidden="true" /><strong>Deep Research</strong></div>
                <Button variant="outline" size="sm" onClick={() => navigate('workspaces')}>Workspace reports</Button>
              </header>}
              {state.researchSteps.length > 0 && !(wide && sourcesOpen) &&
                <details className="compact-timeline" open={state.isSending || undefined}><summary>Research progress</summary>{timeline}</details>}
              <Chat key={`${currentId || 'empty'}:${selection}`} messages={state.messages} isLoading={state.isSending}
                research={research} historyLoading={state.historyLoading} historyError={state.historyError}
                onRetryHistory={() => currentId ? controller.open(currentId) : controller.create()}
                hasOlder={state.beforeTurn !== null} olderLoading={state.olderLoading} onLoadOlder={() => controller.loadOlder()}
                onRecover={() => currentId && controller.open(currentId)} generationIssue={state.generationIssue}
                onRetryGeneration={() => controller.retryGeneration()} onRegenerate={() => controller.regenerate()}
                onCitation={setCitation} feedback={feedback} onFeedback={rateAnswer} />
              <div className="composer-dock">
                <ChatInput key={`${currentId || 'empty'}:${selection}`} inputRef={composerRef} text={draft} onTextChange={setDraft}
                  onSendMessage={(text, filters, includeWeb) => controller.send(text, composerScope,
                    () => setDraft(current => current.trim() === text ? '' : current), filters, includeWeb)}
                  sendDisabled={!!state.mutationId} deepAvailable={!!workspace}
                  isLoading={state.isSending || state.historyLoading || state.creating || (!!state.historyError && !state.messages.length)}
                  onStopGeneration={state.isSending ? () => controller.stopGeneration() : undefined}
                  documents={state.documents} selectedScope={composerScope} onScopeChange={chooseScope}
                  onAttachFile={attachFile} attachedFiles={state.attachedFiles} onRemoveAttachment={id => controller.removeAttachment(id)}
                  isUploadingAttachment={state.isUploading} />
              </div>
              {welcome && <PromptSuggestions research={research} hasReadyDocuments={readyDocuments.length > 0}
                onSelect={chooseSuggestion} onBrowse={() => navigate('documents')} />}
            </div>
          ) : tab === 'research' ? <div className="page-scroll"><div className="page-container">
            <PageHeading title="Deep Research" description="Build a research plan, check sources, and save the findings as a cited report." icon={Telescope} />
            <EmptyState icon={Layers3} title="Choose a research workspace" action={<Button onClick={() => navigate('workspaces')}>Manage workspaces</Button>}>
              Deep Research reports are saved in a workspace.
            </EmptyState>
            {spaces.length > 0 && <div className="workspace-grid">{spaces.map(space =>
              <Button variant="outline" key={space.id} onClick={() => onChoose(space.id, 'research')}>{space.title}</Button>)}</div>}
          </div></div> : <Deferred key="documents" label="Loading documents…">
            <DocumentsView key={`${currentId || 'empty'}:${selection}`} documents={state.documents} chatId={currentId} workspaceId={workspace?.id}
              isLoading={state.documentsLoading || state.historyLoading} error={state.documentsError} onRetry={() => controller.refreshDocuments(selection)}
              maxUploadSizeMb={state.maxUploadSizeMb} onUploadSettled={() => controller.refreshDocuments(selection)}
              onDocumentDeleted={id => controller.documentDeleted(id, selection)} onBackToChat={() => navigate('chat')}
              onNewChat={newChat} creating={state.creating} onPreview={setPreview} onSelectDocument={async item => {
                if (item.chat_id !== currentId) {
                  if (!await selectChat(item.chat_id)) return;
                } else {
                  navigate('chat');
                }
                chooseScope(item.id);
                requestAnimationFrame(() => composerRef.current?.focus());
              }} />
          </Deferred>}
        </main>
        {isChatView && sourcesOpen && !hideMain && <SourcesPanel inline={wide} onClose={() => setSourcesOpen(false)}
          sources={citedSources} documents={state.documents} onCitation={setCitation} onPreview={setPreview}
          onBrowse={() => navigate('documents')} scope={composerScope}
          onSelectDocument={id => { chooseScope(id); if (!wide) setSourcesOpen(false); }} timeline={timeline} />}
      </div>
      {preview && <Deferred key={preview.id} label="Loading document preview…">
        <DocumentPreview document={state.documents.find(item => item.id === preview.id) || preview} onClose={() => setPreview(null)} />
      </Deferred>}
      {citation && <Deferred key={citation.chunk_id || citation.label} label="Loading source…"><CitationViewer citation={citation} onClose={() => setCitation(null)} /></Deferred>}
    </div>
  </div>;
}
