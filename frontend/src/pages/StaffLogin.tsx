import React, { useState } from 'react';
import { ApiError, apiFetch } from '../api';
import type { StaffUser } from '../types';

interface StaffLoginProps {
  demoMode: boolean;
  onLoggedIn: (user: StaffUser) => void;
}

export function StaffLogin({ demoMode, onLoggedIn }: StaffLoginProps) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setErrorMsg('');
    try {
      const res = await apiFetch<{ user: StaffUser }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      });
      onLoggedIn(res.user);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Sign-in failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="page" style={{ maxWidth: 460 }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">Staff Sign In</h1>
          <p className="page-subtitle">
            For the Turf Manager (Desk Control & Summary) and Groundsman (Pitches & Floodlights).
          </p>
        </div>
      </div>

      {errorMsg && <div className="banner-error" role="alert">{errorMsg}</div>}

      <form onSubmit={handleSubmit} className="panel-outline">
        <div className="field">
          <label htmlFor="login-email">Email</label>
          <input
            id="login-email"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="login-password">Password</label>
          <input
            id="login-password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        <button type="submit" className="btn btn-primary" style={{ width: '100%' }} disabled={submitting}>
          {submitting ? 'Signing in…' : 'Sign in'}
        </button>
      </form>

      {demoMode && (
        <div className="panel-surface" style={{ marginTop: 16 }}>
          <div className="mono" style={{ fontSize: '0.75rem', fontWeight: 700, marginBottom: 8 }}>
            LOCAL DEMO ACCOUNTS (DEMO_MODE=true)
          </div>
          <div className="stack" style={{ gap: 8 }}>
            <div className="row-between">
              <span className="mono" style={{ fontSize: '0.8rem' }}>manager@turfsplit.local</span>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  setEmail('manager@turfsplit.local');
                  setPassword('turf-manager-demo');
                }}
              >
                Fill Manager
              </button>
            </div>
            <div className="row-between">
              <span className="mono" style={{ fontSize: '0.8rem' }}>grounds@turfsplit.local</span>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  setEmail('grounds@turfsplit.local');
                  setPassword('turf-grounds-demo');
                }}
              >
                Fill Groundsman
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
