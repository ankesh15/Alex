import React from 'react';
import { Files, Layers3, MessageSquare, Telescope } from 'lucide-react';

export default function WorkspaceNavigation({ activeTab, onNavigate, documentCount, collapsed = false }) {
  return <nav aria-label="Workspace" className={`workspace-navigation ${collapsed ? 'is-compact' : ''}`}>
    {[
      { id: 'chat', label: 'Ask Alex', Icon: MessageSquare },
      { id: 'documents', label: 'Documents', Icon: Files },
      { id: 'research', label: 'Research', Icon: Telescope },
      { id: 'workspaces', label: 'Workspaces', Icon: Layers3 },
    ].map(({ id, label, Icon }) => <button key={id} type="button" onClick={() => onNavigate(id)}
      aria-label={label} aria-pressed={activeTab === id} title={collapsed ? label : undefined}
      className={`sidebar-nav-item ${activeTab === id ? 'sidebar-nav-item-active' : ''}`}>
      <Icon size={17} aria-hidden="true" />
      {!collapsed && <><span>{label}</span>
        {id === 'documents' && documentCount > 0 && <small>{documentCount}</small>}</>}
    </button>)}
  </nav>;
}
