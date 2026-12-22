import React, { useCallback, useEffect, useState } from 'react';
import { ApiError, apiFetch, todayIso } from './api';
import { CaptainBoard } from './pages/CaptainBoard';
import { GroundsBoard } from './pages/GroundsBoard';
import { ManagerDesk } from './pages/ManagerDesk';
import { MatchPass } from './pages/MatchPass';
import { StaffLogin } from './pages/StaffLogin';
import { StandbyPage } from './pages/StandbyPage';
import { SummaryPage } from './pages/SummaryPage';
import type { BoardPayload, StaffUser } from './types';
import { useLiveSocket } from './useLiveSocket';

export function App() {
  const [path, setPath] = useState<string>(() => window.location.pathname || '/');
  const [selectedDate, setSelectedDate] = useState<string>(() => todayIso());
  const [board, setBoard] = useState<BoardPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState('');
  const [user, setUser] = useState<StaffUser | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [liveTick, setLiveTick] = useState(0);
  const [highlightedUnits, setHighlightedUnits] = useState<string[]>([]);

  const navigate = useCallback((next: string) => {
    window.history.pushState({}, '', next);
    setPath(next);
    window.scrollTo({ top: 0 });
  }, []);

  useEffect(() => {
    const onPop = () => setPath(window.location.pathname || '/');
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  const loadBoard = useCallback(async () => {
    try {
      const data = await apiFetch<BoardPayload>(`/api/board?date=${encodeURIComponent(selectedDate)}`);
      setBoard(data);
      setErrorMsg('');
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Cannot reach TurfSplit server.');
    } finally {
      setLoading(false);
    }
  }, [selectedDate]);

  useEffect(() => {
    loadBoard();
  }, [loadBoard]);

  useEffect(() => {
    apiFetch<{ user: StaffUser }>('/api/auth/me')
      .then((res) => setUser(res.user))
      .catch(() => setUser(null))
      .finally(() => setAuthChecked(true));
  }, []);

  const connState = useLiveSocket(selectedDate, (msg) => {
    setLiveTick((t) => t + 1);
    loadBoard();
    const units = Array.isArray(msg.payload?.units)
      ? (msg.payload.units as string[])
      : typeof msg.payload?.unit_code === 'string'
        ? [msg.payload.unit_code]
        : [];
    if (units.length > 0) {
      setHighlightedUnits(units);
      window.setTimeout(() => setHighlightedUnits([]), 1600);
    }
  });

  const handleLogout = async () => {
    await apiFetch('/api/auth/logout', { method: 'POST' });
    setUser(null);
    navigate('/');
  };

  const bookingMatch = path.match(/^\/booking\/([A-Za-z0-9-]+)$/);

  return (
    <>
      <a href="#main" className="skip-link">Skip to main content</a>
      <header className="topbar">
        <div className="topbar-inner">
          <a
            href="/"
            className="brand"
            onClick={(e) => {
              e.preventDefault();
              navigate('/');
            }}
          >
            <span className="brand-mark" aria-hidden="true">
              <span /><span /><span /><span />
            </span>
            <span>TurfSplit</span>
          </a>

          <nav className="nav-links" aria-label="Main navigation">
            <a href="/" className={`nav-link ${path === '/' ? 'active' : ''}`} onClick={(e) => { e.preventDefault(); navigate('/'); }}>
              Pitch Map
            </a>
            <a href="/standby" className={`nav-link ${path === '/standby' ? 'active' : ''}`} onClick={(e) => { e.preventDefault(); navigate('/standby'); }}>
              Standby
              {board && board.standby_offers.length > 0 ? ` (${board.standby_offers.length})` : ''}
            </a>
            {user?.role === 'manager' && (
              <>
                <a href="/staff" className={`nav-link ${path === '/staff' ? 'active' : ''}`} onClick={(e) => { e.preventDefault(); navigate('/staff'); }}>
                  Desk
                </a>
                <a href="/summary" className={`nav-link ${path === '/summary' ? 'active' : ''}`} onClick={(e) => { e.preventDefault(); navigate('/summary'); }}>
                  Summary
                </a>
              </>
            )}
            {user && (
              <a href="/grounds" className={`nav-link ${path === '/grounds' ? 'active' : ''}`} onClick={(e) => { e.preventDefault(); navigate('/grounds'); }}>
                Grounds
              </a>
            )}
            {user ? (
              <button type="button" className="btn btn-sm" onClick={handleLogout}>
                Sign out ({user.role})
              </button>
            ) : (
              <a href="/login" className={`nav-link ${path === '/login' ? 'active' : ''}`} onClick={(e) => { e.preventDefault(); navigate('/login'); }}>
                Staff Sign In
              </a>
            )}
            <span className={`live-pill ${connState}`} aria-live="polite">
              <span className="live-dot" />
              {connState === 'live' ? 'Live' : connState === 'offline' ? 'Offline' : 'Syncing'}
            </span>
          </nav>
        </div>
      </header>

      {connState === 'offline' && (
        <div className="banner banner-offline" role="alert">
          You appear to be offline — pitch availability will refresh automatically when you reconnect.
        </div>
      )}

      {board?.outdoor_closed && (
        <div className="banner banner-rain" role="alert">
          RAIN MODE ACTIVE — Outdoor grass pitches (A–D) are temporarily closed. Covered Courts 1 &amp; 2 remain open.
        </div>
      )}

      <main id="main">
        {loading && !board ? (
          <div className="page">
            <div className="state-box">Loading live turf blueprint…</div>
          </div>
        ) : errorMsg && !board ? (
          <div className="page">
            <div className="banner-error">{errorMsg}</div>
            <button type="button" className="btn" onClick={loadBoard}>Retry</button>
          </div>
        ) : bookingMatch && board ? (
          <MatchPass
            code={bookingMatch[1].toUpperCase()}
            currency={board.currency_symbol}
            liveTick={liveTick}
            onNavigate={navigate}
          />
        ) : path === '/standby' && board ? (
          <StandbyPage
            board={board}
            selectedDate={selectedDate}
            liveTick={liveTick}
            onNavigate={navigate}
          />
        ) : path === '/login' ? (
          <StaffLogin
            demoMode={board?.demo_mode ?? true}
            onLoggedIn={(loggedUser) => {
              setUser(loggedUser);
              navigate(loggedUser.role === 'manager' ? '/staff' : '/grounds');
            }}
          />
        ) : path === '/staff' ? (
          !authChecked ? (
            <div className="page"><div className="state-box">Checking staff session…</div></div>
          ) : user?.role === 'manager' ? (
            <ManagerDesk
              user={user}
              selectedDate={selectedDate}
              onDateChange={setSelectedDate}
              liveTick={liveTick}
              highlightedUnits={highlightedUnits}
              onNavigate={navigate}
              onGlobalRefresh={loadBoard}
            />
          ) : (
            <StaffLogin
              demoMode={board?.demo_mode ?? true}
              onLoggedIn={(loggedUser) => {
                setUser(loggedUser);
                navigate(loggedUser.role === 'manager' ? '/staff' : '/grounds');
              }}
            />
          )
        ) : path === '/grounds' ? (
          !authChecked ? (
            <div className="page"><div className="state-box">Checking staff session…</div></div>
          ) : user ? (
            <GroundsBoard
              user={user}
              selectedDate={selectedDate}
              liveTick={liveTick}
              onGlobalRefresh={loadBoard}
            />
          ) : (
            <StaffLogin
              demoMode={board?.demo_mode ?? true}
              onLoggedIn={(loggedUser) => {
                setUser(loggedUser);
                navigate(loggedUser.role === 'manager' ? '/staff' : '/grounds');
              }}
            />
          )
        ) : path === '/summary' ? (
          !authChecked ? (
            <div className="page"><div className="state-box">Checking staff session…</div></div>
          ) : user?.role === 'manager' ? (
            <SummaryPage
              selectedDate={selectedDate}
              onDateChange={setSelectedDate}
              liveTick={liveTick}
            />
          ) : (
            <StaffLogin
              demoMode={board?.demo_mode ?? true}
              onLoggedIn={(loggedUser) => {
                setUser(loggedUser);
                navigate(loggedUser.role === 'manager' ? '/staff' : '/grounds');
              }}
            />
          )
        ) : board ? (
          <CaptainBoard
            board={board}
            selectedDate={selectedDate}
            onDateChange={setSelectedDate}
            highlightedUnits={highlightedUnits}
            onRefresh={loadBoard}
            onNavigate={navigate}
          />
        ) : null}
      </main>
    </>
  );
}

export default App;
