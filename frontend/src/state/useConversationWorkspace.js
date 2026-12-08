import { useEffect, useMemo, useState } from 'react';
import * as api from '../services/api';
import { createConversationWorkspace } from './conversationWorkspace';

export function useConversationWorkspace(userId, workspaceId) {
  const controller = useMemo(() => {
    let storage = null;
    try { storage = window.localStorage; } catch { /* Preferences are optional. */ }
    const workspaceApi = workspaceId ? { ...api,
      listConversations: (cursor, limit) => api.listConversations(cursor, limit, workspaceId),
      createConversation: () => api.createConversation(null, workspaceId),
    } : api;
    return createConversationWorkspace({ api: workspaceApi, userId, storage, workspaceId });
  }, [userId, workspaceId]);
  const [state, setState] = useState(controller.getState);
  useEffect(() => {
    const unsubscribe = controller.subscribe(setState);
    controller.initialize();
    return () => { unsubscribe(); controller.deactivate(); };
  }, [controller]);
  return [state, controller];
}
