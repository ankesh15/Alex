import React, { useEffect, useId, useRef, useState } from 'react';
import { ChevronsUpDown, Ellipsis, Layers3, LogOut, MessageSquare, PanelLeftClose, PanelLeftOpen, Pencil,
  Plus, Search, Settings, Trash2, X } from 'lucide-react';
import WorkspaceNavigation from './WorkspaceNavigation';
import { Brand, Button, Loading, Modal } from './ui';
import { listConversations } from '../services/api';

const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' });

function ProfileMenu({ email, onSettings, onLogout, loggingOut }) {
  const profile = useRef(null);
  const userName = email?.split('@')[0] || 'Account';
  useEffect(() => {
    const dismiss = event => {
      if (profile.current?.open && !profile.current.contains(event.target)) profile.current.open = false;
    };
    document.addEventListener('pointerdown', dismiss);
    return () => document.removeEventListener('pointerdown', dismiss);
  }, []);
  return <details ref={profile} className="profile-menu" onKeyDown={event => {
    if (event.key === 'Escape' && profile.current.open) {
      event.stopPropagation();
      profile.current.open = false;
      profile.current.querySelector('summary').focus();
    }
  }}>
    <summary aria-label="Account menu">
      <span className="profile-avatar" aria-hidden="true">{userName.slice(0, 1).toUpperCase()}</span>
      <span className="truncate">{userName}</span><ChevronsUpDown size={15} aria-hidden="true" />
    </summary>
    <div className="profile-popup">
      <span className="profile-email truncate" title={email}>{email}</span>
      <Button variant="ghost" size="sm" onClick={() => { profile.current.open = false; onSettings(); }}><Settings size={15} />Settings</Button>
      <Button variant="ghost" size="sm" disabled={loggingOut} onClick={onLogout}><LogOut size={15} />{loggingOut ? 'Signing out…' : 'Sign out'}</Button>
    </div>
  </details>;
}

function useHistorySearch(query, workspaceId, conversations, revision) {
  const term = query.trim().toLowerCase();
  const [remote, setRemote] = useState(null);
  useEffect(() => {
    if (!term) return;
    const abort = new AbortController();
    const timer = setTimeout(async () => {
      try {
        let cursor = null;
        const matches = [];
        do {
          const page = await listConversations(cursor, 100, workspaceId, abort.signal);
          matches.push(...page.conversations.filter(item => item.title.toLowerCase().includes(term)));
          cursor = page.next_cursor;
        } while (cursor && matches.length < 50 && !abort.signal.aborted);
        if (!abort.signal.aborted) setRemote({ term, revision, conversations, matches: matches.slice(0, 50), limited: Boolean(cursor) || matches.length > 50 });
      } catch (error) {
        if (!abort.signal.aborted) setRemote({ term, revision, conversations, error: error.message });
      }
    }, 280);
    return () => { clearTimeout(timer); abort.abort(); };
  }, [term, workspaceId, conversations, revision]);
  if (!term) return { items: conversations, pending: false };
  const result = remote?.term === term && remote?.revision === revision && remote?.conversations === conversations ? remote : null;
  return { items: result?.matches || conversations.filter(item => item.title.toLowerCase().includes(term)),
    pending: !result, error: result?.error, limited: result?.limited };
}

export default function ConversationSidebar({ open, onClose, onExpand, toggleRef, searchRef, desktop, activeTab,
  onNavigate, documentCount, state, controller, onSelect, onNew, workspace, spaces = [], onChoose, email,
  onLogout, loggingOut }) {
  const asideRef = useRef(null);
  const selectId = useId();
  const [action, setAction] = useState(null);
  const [expandedActions, setExpandedActions] = useState(null);
  const [query, setQuery] = useState('');
  const [revision, setRevision] = useState(0);
  const [title, setTitle] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const search = useHistorySearch(open ? query : '', workspace?.id, state.conversations, revision);

  useEffect(() => {
    if (!open || desktop) return;
    const previous = toggleRef?.current || document.activeElement;
    asideRef.current?.querySelector('button')?.focus();
    const handleKey = event => {
      if (event.defaultPrevented || document.querySelector('dialog[open]')) return;
      if (event.key === 'Escape') { event.preventDefault(); onClose(); }
      if (event.key === 'Tab') {
        const nodes = [...asideRef.current.querySelectorAll('button:not(:disabled), input, select, summary')]
          .filter(node => node.getClientRects().length);
        if (event.shiftKey && document.activeElement === nodes[0]) { event.preventDefault(); nodes.at(-1)?.focus(); }
        else if (!event.shiftKey && document.activeElement === nodes.at(-1)) { event.preventDefault(); nodes[0]?.focus(); }
      }
    };
    document.addEventListener('keydown', handleKey);
    return () => { document.removeEventListener('keydown', handleKey); if (previous?.isConnected) previous.focus(); };
  }, [open, onClose, desktop, toggleRef]);

  if (!open) return <aside id="conversation-history" aria-label="Collapsed workspace sidebar" className="sidebar-rail">
    <Brand name={false} />
    <Button variant="ghost" size="icon" onClick={onExpand} aria-label="Expand sidebar" title="Expand sidebar"><PanelLeftOpen size={19} /></Button>
    <WorkspaceNavigation activeTab={activeTab} onNavigate={onNavigate} documentCount={documentCount} collapsed />
    <Button variant="ghost" size="icon" className="mt-auto" onClick={() => onNavigate('settings')} aria-label="Settings" title="Settings"><Settings size={18} /></Button>
  </aside>;

  const begin = (type, conversation) => { setAction({ type, conversation }); setTitle(conversation.title); setError(null); };
  const closeAction = () => { if (!busy) setAction(null); };
  const submit = async event => {
    event.preventDefault();
    if (busy) return;
    setBusy(true); setError(null);
    try {
      if (action.type === 'delete') await controller.delete(action.conversation.id);
      else await controller.rename(action.conversation.id, title);
      setAction(null); setExpandedActions(null);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };
  const choose = id => {
    onSelect(id);
    if (!desktop) onClose();
  };
  return <>
    <div aria-hidden="true" onClick={onClose} className="history-backdrop" />
    <aside id="conversation-history" ref={asideRef} aria-label="Workspace sidebar" role={desktop ? undefined : 'dialog'}
      aria-modal={desktop ? undefined : true} className="history-panel">
      <div className="sidebar-brand"><Brand /><Button variant="ghost" size="icon" onClick={onClose}
        aria-label={desktop ? 'Collapse sidebar' : 'Close sidebar'} title={desktop ? 'Collapse sidebar' : 'Close sidebar'}><PanelLeftClose size={18} /></Button></div>
      <div className="sidebar-tools">
        <Button variant="outline" className="new-conversation" onClick={() => { onNew(); if (!desktop) onClose(); }} disabled={state.creating}>
          <Plus size={17} aria-hidden="true" /><span>New conversation</span><kbd>N</kbd>
        </Button>
        <div className="sidebar-search">
          <Search size={16} aria-hidden="true" /><input ref={searchRef} value={query} onChange={event => setQuery(event.target.value)}
            aria-label="Search conversations" placeholder="Find a conversation" type="search" maxLength={120} />
          {query && <Button variant="ghost" size="icon-sm" title="Clear search" aria-label="Clear search" onClick={() => { setQuery(''); searchRef?.current?.focus(); }}><X size={15} /></Button>}
        </div>
      </div>
      <div className="workspace-picker">
        <label htmlFor={selectId}><Layers3 size={16} aria-hidden="true" /><span className="sr-only">Research workspace</span></label>
        <select id={selectId} value={workspace?.id || ''} onChange={event => onChoose?.(event.target.value)}>
          <option value="">Personal workspace</option>
          {spaces.map(space => <option key={space.id} value={space.id}>{space.title}</option>)}
        </select>
      </div>
      <WorkspaceNavigation activeTab={activeTab} onNavigate={onNavigate} documentCount={documentCount} />
      <div className="history-label"><h2>Conversations</h2></div>
      <div className="history-list">
        {!search.items.length && !search.pending && !state.listLoading && !state.listError && !search.error &&
          <p className="history-empty">{query.trim() ? 'No matching conversations.' : 'Your conversations will appear here.'}</p>}
        {search.items.map(conversation => <div key={conversation.id} className={`history-entry ${state.active?.id === conversation.id ? 'is-active' : ''}`}>
          <button type="button" onClick={() => choose(conversation.id)}
            aria-current={state.active?.id === conversation.id ? 'page' : undefined} className="history-link">
            <MessageSquare size={15} aria-hidden="true" /><span className="truncate" title={conversation.title}>{conversation.title}</span>
            {conversation.updated_at && <time dateTime={conversation.updated_at}>{dateFormat.format(new Date(conversation.updated_at))}</time>}
          </button>
          <Button variant="ghost" size="icon-sm" onClick={() => setExpandedActions(id => id === conversation.id ? null : conversation.id)}
            aria-label={`Actions for ${conversation.title}`} aria-expanded={expandedActions === conversation.id} className="history-more"><Ellipsis size={16} /></Button>
          {expandedActions === conversation.id && <div className="history-item-actions">
            <Button variant="ghost" size="sm" disabled={!!state.mutationId || state.busyIds?.includes(conversation.id)}
              aria-label={`Rename ${conversation.title}`} onClick={() => begin('rename', conversation)}><Pencil size={14} />Rename</Button>
            <Button variant="ghost" size="sm" disabled={!!state.mutationId} aria-label={`Delete ${conversation.title}`}
              onClick={() => begin('delete', conversation)}><Trash2 size={14} />Delete</Button>
          </div>}
        </div>)}
        {(search.pending || (!query.trim() && state.listLoading)) && <Loading>{search.pending ? 'Searching history…' : 'Loading conversations…'}</Loading>}
        {(search.error || (!query.trim() && state.listError)) && <div className="history-empty" role="alert">{search.error || state.listError}
          <Button variant="link" size="sm" onClick={() => query.trim() ? setRevision(value => value + 1) : controller.refreshList()}>Retry history</Button></div>}
        {search.limited && <p className="history-empty">Refine your search to see more specific results.</p>}
        {!query.trim() && state.nextCursor && <Button variant="link" size="sm" disabled={state.listLoading} onClick={() => controller.loadMore()}>Load more conversations</Button>}
      </div>
      <div className="profile-area"><ProfileMenu email={email} onSettings={() => onNavigate('settings')} onLogout={onLogout} loggingOut={loggingOut} /></div>
    </aside>
    {action && <Modal title={action.type === 'delete' ? 'Delete conversation?' : 'Rename conversation'} onClose={closeAction} className="compact-dialog">
      <form onSubmit={submit} className="dialog-form">
        {action.type === 'delete' ? <p>Delete “{action.conversation.title}” and its messages, documents, and embeddings? This cannot be undone.</p> :
          <label>Title<input className="ui-input" autoFocus required maxLength={120} value={title} onChange={event => setTitle(event.target.value)} disabled={busy} /></label>}
        {error && <p role="alert" className="form-error">{error}</p>}
        <div className="dialog-actions">
          <Button variant="outline" disabled={busy} onClick={closeAction}>Cancel</Button>
          <Button type="submit" variant={action.type === 'delete' ? 'destructive' : 'default'}
            disabled={busy || (action.type === 'rename' && !title.trim())}>{busy ? 'Please wait…' : action.type === 'delete' ? 'Delete conversation' : 'Save title'}</Button>
        </div>
      </form>
    </Modal>}
  </>;
}
