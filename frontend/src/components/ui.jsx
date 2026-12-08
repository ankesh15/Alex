import React, { forwardRef, useEffect, useId, useRef } from 'react';
import { Slot } from '@radix-ui/react-slot';
import { Aperture, Loader2, X } from 'lucide-react';

// Adapted from the shadcn/ui Button pattern for ALEX's Tailwind 3 theme tokens.
export const Button = forwardRef(function Button({
  asChild = false, variant = 'default', size = 'default', className = '', type = 'button', ...props
}, ref) {
  const Component = asChild ? Slot : 'button';
  return <Component ref={ref} {...(asChild ? {} : { type })}
    className={`ui-button ui-button--${variant} ui-button--${size} ${className}`} {...props} />;
});

export function Brand({ name = true, size = 'default' }) {
  return <span className={`brand brand--${size}`}>
    <span className="brand-mark"><Aperture aria-hidden="true" /></span>
    {name && <span>ALEX<span className="brand-period">.</span></span>}
  </span>;
}

export function PageHeading({ title, description, action, icon: Icon }) {
  return <header className="page-heading">
    <div>
      {Icon && <div className="page-mark"><Icon size={20} aria-hidden="true" /></div>}
      <h1>{title}</h1>
      {description && <p>{description}</p>}
    </div>
    {action}
  </header>;
}

export function EmptyState({ icon: Icon, title, children, action }) {
  return <div className="empty-state">
    {Icon && <span className="empty-icon"><Icon size={20} aria-hidden="true" /></span>}
    <h2>{title}</h2>
    {children && <p>{children}</p>}
    {action}
  </div>;
}

export function Loading({ children = 'Loading…' }) {
  return <p className="loading-state" role="status"><Loader2 size={16} className="animate-spin" aria-hidden="true" />{children}</p>;
}

export function Modal({ title, closeLabel = 'Close dialog', onClose, children, className = '' }) {
  const ref = useRef(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement;
    dialog.showModal();
    return () => {
      dialog.close();
      if (previous?.isConnected) previous.focus();
    };
  }, []);
  return <dialog ref={ref} className={`ui-dialog ${className}`} aria-labelledby={titleId}
    onCancel={event => { event.preventDefault(); onClose(); }}>
    <header className="ui-dialog-header">
      <h2 id={titleId}>{title}</h2>
      <Button variant="ghost" size="icon" onClick={onClose} title={closeLabel} aria-label={closeLabel}><X size={18} /></Button>
    </header>
    <div className="ui-dialog-body">{children}</div>
  </dialog>;
}
