import React from 'react';
import { AlertCircle, Info, X } from 'lucide-react';
import { Button } from './ui';

export default function InlineStatus({ children, error = false, onDismiss }) {
  return <div role={error ? 'alert' : 'status'} className={`inline-status ${error ? 'inline-status--error' : ''}`}>
    {error ? <AlertCircle size={17} className="shrink-0" aria-hidden="true" /> : <Info size={17} className="shrink-0" aria-hidden="true" />}
    <div className="min-w-0 flex-1">{children}</div>
    {onDismiss && <Button size="icon-sm" variant="ghost" aria-label="Dismiss notification" onClick={onDismiss}><X size={16} /></Button>}
  </div>;
}
