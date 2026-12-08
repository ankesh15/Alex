import React, { useState } from 'react';
import { ArrowLeft, ArrowRight, Eye, EyeOff, Loader2 } from 'lucide-react';
import { useAuth } from './AuthProvider';
import { Button } from '../components/ui';
import { EntranceHeader, ResearchArtwork, RouteLink } from '../pages/Entrance';

export default function AuthScreen({ mode, navigate }) {
  const { authenticate } = useAuth();
  const signup = mode === 'signup';
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const submit = async event => {
    event.preventDefault();
    if (busy) return;
    if (signup && password !== confirm) { setError('Passwords do not match.'); return; }
    setBusy(true);
    setError(null);
    try { await authenticate(mode, email, password); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };

  return <div className="entrance auth-entrance">
    <EntranceHeader navigate={navigate} action={<Button asChild variant="ghost"><RouteLink to="/" navigate={navigate}><ArrowLeft size={16} />Home</RouteLink></Button>} />
    <main className="auth-layout" id="main-content">
      <section className="auth-form-panel" aria-labelledby="auth-title">
        <h1 id="auth-title">{signup ? 'Create your account' : 'Sign in to ALEX'}</h1>
        <p>{signup ? 'Start a workspace for your questions and research.' : 'Return to your conversations and research workspaces.'}</p>
        <form onSubmit={submit} className="auth-form">
          <label htmlFor="auth-email">Email</label>
          <input className="ui-input" id="auth-email" type="email" required autoComplete="email" maxLength={254}
            placeholder="you@example.com" value={email} onChange={event => setEmail(event.target.value)} disabled={busy} />
          <div className="password-label"><label htmlFor="auth-password">Password</label>
            {signup && <span id="password-help">At least 12 characters</span>}</div>
          <div className="password-field">
            <input className="ui-input" id="auth-password" type={showPassword ? 'text' : 'password'} required
              minLength={signup ? 12 : 1} maxLength={128} autoComplete={signup ? 'new-password' : 'current-password'}
              value={password} onChange={event => setPassword(event.target.value)} disabled={busy}
              aria-describedby={signup ? 'password-help' : undefined} />
            <Button variant="ghost" size="icon" aria-label={showPassword ? 'Hide password' : 'Show password'}
              onClick={() => setShowPassword(value => !value)}>{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</Button>
          </div>
          {signup && <>
            <label htmlFor="auth-confirm">Confirm password</label>
            <input className="ui-input" id="auth-confirm" type={showPassword ? 'text' : 'password'} required maxLength={128}
              autoComplete="new-password" value={confirm} onChange={event => setConfirm(event.target.value)} disabled={busy} />
          </>}
          {error && <p role="alert" className="form-error">{error}</p>}
          <Button type="submit" size="lg" className="w-full" disabled={busy}>
            {busy ? <Loader2 size={17} className="animate-spin" /> : null}
            {busy ? 'Please wait…' : signup ? 'Create account' : 'Sign in'}
            {!busy && <ArrowRight size={17} aria-hidden="true" />}
          </Button>
        </form>
        <p className="auth-switch">{signup ? 'Already registered?' : 'New to ALEX?'}{' '}
          <RouteLink to={signup ? '/login' : '/register'} navigate={navigate}>{signup ? 'Sign in' : 'Create an account'}</RouteLink>
        </p>
      </section>
      <aside className="auth-artwork"><ResearchArtwork /></aside>
    </main>
  </div>;
}
