import React from 'react';
import { ChevronRight, PanelLeft, PanelRight, Plus } from 'lucide-react';
import { Button } from './ui';

export default function Header({ onNewChat, onToggleHistory, historyOpen, isCreating, toggleRef,
  drawerOpen, workspaceName, title, onToggleSources, sourcesOpen }) {
  return <header inert={drawerOpen ? '' : undefined} className="app-header">
    <div className="header-inner">
      <div className="header-path">
        <Button ref={toggleRef} variant="ghost" size="icon" onClick={onToggleHistory}
          aria-label="Toggle sidebar" aria-expanded={historyOpen} aria-controls="conversation-history" title="Toggle sidebar">
          <PanelLeft size={18} aria-hidden="true" />
        </Button>
        <span className="header-workspace">{workspaceName || 'Personal workspace'}</span>
        <ChevronRight size={14} className="header-divider" aria-hidden="true" />
        <span className="header-title" title={title}>{title || 'Ask Alex'}</span>
      </div>
      <div className="header-actions">
        <Button variant="outline" size="sm" disabled={isCreating} onClick={onNewChat}
          aria-label="Start a new conversation" aria-keyshortcuts="N" title="New chat (N outside text fields)">
          <Plus size={16} aria-hidden="true" /><span className="header-action-label">New chat</span>
        </Button>
        {onToggleSources && <Button size="sm" variant={sourcesOpen ? 'soft' : 'ghost'} aria-label="Toggle sources"
          onClick={onToggleSources} aria-expanded={sourcesOpen} title="Toggle sources and documents">
          <PanelRight size={18} aria-hidden="true" /><span className="header-action-label">Sources</span>
        </Button>}
      </div>
    </div>
  </header>;
}
