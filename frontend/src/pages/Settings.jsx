import React from 'react';
import { CircleUserRound, Laptop2, Moon, Settings2, Sun } from 'lucide-react';
import { Button, PageHeading } from '../components/ui';

export default function Settings({ appearance, setAppearance, email, onLogout, busy }) {
  return <div className="page-scroll"><div className="page-container">
    <PageHeading title="Settings" description="Manage your account and how ALEX looks on this device." icon={Settings2} />
    <section className="surface-card settings-section" aria-labelledby="appearance-title">
      <h2 id="appearance-title">Appearance</h2>
      <p>Choose a theme or follow your system preference.</p>
      <div className="theme-options" role="group" aria-label="Color theme">
        {[[Laptop2, 'system', 'System'], [Sun, 'light', 'Light'], [Moon, 'dark', 'Dark']].map(([Icon, value, title]) =>
          <button type="button" key={value} className="theme-option" aria-pressed={value === appearance}
            onClick={() => setAppearance(value)}><Icon size={19} aria-hidden="true" />{title}</button>)}
      </div>
    </section>
    <section className="surface-card settings-section" aria-labelledby="account-title">
      <h2 id="account-title">Account</h2>
      <div className="settings-account"><CircleUserRound size={22} aria-hidden="true" />
        <span className="min-w-0 break-words">{email}</span><Button variant="outline" disabled={busy} onClick={onLogout}>Sign out</Button>
      </div>
    </section>
    <section className="surface-card settings-section" aria-labelledby="generation-title">
      <h2 id="generation-title">Model and research</h2>
      <p>Your deployment sets the model. Choose General Chat, Document Research, or Deep Research from the composer.</p>
    </section>
    <section className="surface-card settings-section" aria-labelledby="shortcuts-title">
      <h2 id="shortcuts-title">Keyboard shortcuts</h2>
      <dl className="shortcut-list">
        <div><dt>New conversation</dt><dd><kbd>N</kbd></dd></div>
        <div><dt>Search conversations</dt><dd><kbd>Ctrl</kbd> / <kbd>⌘</kbd> + <kbd>K</kbd></dd></div>
        <div><dt>Send a message</dt><dd><kbd>Enter</kbd></dd></div>
        <div><dt>Start a new line</dt><dd><kbd>Shift</kbd> + <kbd>Enter</kbd></dd></div>
      </dl>
    </section>
  </div></div>;
}
