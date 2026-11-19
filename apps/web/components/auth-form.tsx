'use client';
import ObsidianBrand from './obsidian-brand';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { Brand } from './public-nav';
import { Button } from './ui/button';
import PublicAtmosphere from './public-atmosphere';
import '@/app/titangate.css';
import '@/app/access-terminal.css';

export default function AuthForm({
  mode,
}: {
  mode: 'login' | 'register' | 'reset-password' | 'forgot-password';
}) {
  const [message, setMessage] = useState('');
  const [isSuccess, setIsSuccess] = useState(false);
  const [busy, setBusy] = useState(false);

  const title = {
    login: 'Welcome back.',
    register: 'Your workspace awaits.',
    'reset-password': 'Set a new password.',
    'forgot-password': 'Recover your access.',
  }[mode];

  useEffect(() => {
    const qs = new URLSearchParams(location.search);
    if (mode === 'login' && qs.get('registered') === '1') {
      setIsSuccess(true);
      setMessage('Account created! Sign in with your email and password below.');
    }
  }, [mode]);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage('');
    setIsSuccess(false);

    const data = new FormData(event.currentTarget);
    const rawToken = new URLSearchParams(location.search).get('token') || '';
    const token = rawToken.trim().replace(/^<+|>+$/g, '');

    const body =
      mode === 'register'
        ? { email: data.get('email'), password: data.get('password'), token }
        : mode === 'reset-password'
          ? { password: data.get('password'), token }
          : mode === 'forgot-password'
            ? { email: data.get('email') }
            : { email: data.get('email'), password: data.get('password'), otp: data.get('otp') || null };

    try {
      const endpoint = {
        login: 'login',
        register: 'register',
        'reset-password': 'reset',
        'forgot-password': 'reset-request',
      }[mode];

      const result = await fetch('/api/auth/' + endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const response = await result.json();
      if (!result.ok) {
        throw new Error(typeof response.detail === 'string' ? response.detail : 'Please check your inputs.');
      }

      if (mode === 'login') {
        location.href = '/dashboard';
        return;
      }

      setIsSuccess(true);
      if (mode === 'register') {
        setMessage('Account created! Redirecting to Sign In…');
        setTimeout(() => {
          location.href = '/login?registered=1';
        }, 900);
        return;
      }

      setMessage(response.message);
    } catch (error) {
      setIsSuccess(false);
      const msg = error instanceof Error ? error.message : 'Connection failed';
      if (msg.includes('Invalid or expired token')) {
        setMessage('Invalid or expired invitation token. Ensure the link has no angle brackets (< >) around the token, or generate a fresh owner invite via the Railway console.');
      } else {
        setMessage(msg);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className={mode === 'login' ? 'auth-page matrix-access' : 'auth-page'}>
      {mode === 'login' && <><PublicAtmosphere src="/media/access-motion.mp4" priority /><header className="mx-access-header"><ObsidianBrand /><Link className="mx-access-back" href="/">Back to home ↗</Link></header></>}
      <div className="auth-story">
        <Brand />
        <div>
          <div className="eyebrow">YOUR EDGE IS DISCIPLINE.</div>
          <h1>
            Build a process
            <br />
            you can trust.
          </h1>
          <p>
            Explicit rules. Defined boundaries.
            <br />A record of every decision.
          </p>
        </div>
        <small>OBSIDIAN EQUITY / HYBRID TERMINAL</small>
      </div>

      <div className="auth-panel">
        <Link href="/" className="text-link">
          ← Back to Obsidian Equity
        </Link>
        <form onSubmit={submit}>
          <div className="eyebrow">PRIVATE WORKSPACE</div>
          {mode === 'login' ? <h1>Access Terminal</h1> : <h2>{title}</h2>}
          <p>
            {mode === 'register'
              ? 'An invitation is required. Use the email it was issued to.'
              : mode === 'login' ? 'Your workspace awaits.' : 'Precision. Discipline. Automated Execution.'}
          </p>

          {mode !== 'reset-password' && (
            <label>
              Email address
              <input name="email" type="email" autoComplete="email" required />
            </label>
          )}

          {mode !== 'forgot-password' && (
            <label>
              Password
              <input
                name="password"
                type="password"
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                minLength={12}
                maxLength={128}
                required
              />
              {mode !== 'login' && <small>At least 12 characters.</small>}
            </label>
          )}

          {mode === 'login' && (
            <details className="mx-mfa"><summary>Use an authenticator or recovery code</summary><label>
              Authenticator / recovery code
              <input
                name="otp"
                autoComplete="one-time-code"
                maxLength={64}
                placeholder="Enter code if MFA is enabled"
              />
            </label></details>
          )}

          <Button disabled={busy} type="submit">
            {busy
              ? 'Please wait…'
              : mode === 'login'
                ? 'Sign in →'
                : mode === 'register'
                  ? 'Create account →'
                  : 'Continue →'}
          </Button>

          {message && (
            <div className={isSuccess ? 'notice' : 'error'} role="status">
              {message}{' '}
              {mode === 'register' && isSuccess && (
                <Link href="/login" style={{ textDecoration: 'underline', fontWeight: 700 }}>
                  Go to Sign In →
                </Link>
              )}
            </div>
          )}

          {mode === 'login' && <Link href="/forgot-password">Forgot password?</Link>}
          <div className="notice auth-mode-note">
            {mode === 'login' ? 'Private access. Use your existing account or invitation to get started.' : 'Hybrid Workspace: Real market data in Paper Testing mode; connect Zerodha Kite for live execution.'}
          </div>
        </form>
      </div>
      {mode === 'login' && <footer className="mx-access-footer"><span>© {new Date().getFullYear()} Obsidian Equity</span><nav aria-label="Legal"><Link href="/privacy">Privacy</Link><Link href="/terms">Terms</Link></nav></footer>}
    </main>
  );
}
