import React, { useCallback, useEffect, useState } from 'react';
import { ApiError, apiFetch, formatMoney, formatSlotRange } from '../api';
import { BookingModal } from '../components/BookingModal';
import { StatusBadge } from '../components/StatusBadge';
import { TurfBlueprint, type FormatFilter } from '../components/TurfBlueprint';
import type { BoardPayload, BookingSummary, LayoutSpec, StaffUser } from '../types';

interface ManagerDeskProps {
  user: StaffUser;
  selectedDate: string;
  onDateChange: (d: string) => void;
  liveTick: number;
  highlightedUnits: string[];
  onNavigate: (path: string) => void;
  onGlobalRefresh: () => void;
}

export function ManagerDesk({
  user,
  selectedDate,
  onDateChange,
  liveTick,
  highlightedUnits,
  onNavigate,
  onGlobalRefresh,
}: ManagerDeskProps) {
  const [board, setBoard] = useState<BoardPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState('');
  const [notice, setNotice] = useState('');
  const [selectedHour, setSelectedHour] = useState<number>(18);
  const [formatFilter, setFormatFilter] = useState<FormatFilter>('all');
  const [walkInLayout, setWalkInLayout] = useState<LayoutSpec | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [busy, setBusy] = useState(false);

  // Staff creation form
  const [newName, setNewName] = useState('');
  const [newEmail, setNewEmail] = useState('');
  const [newRole, setNewRole] = useState<'groundsman' | 'manager'>('groundsman');
  const [newPassword, setNewPassword] = useState('');

  const load = useCallback(async () => {
    try {
      const data = await apiFetch<BoardPayload>(`/api/staff/board?date=${encodeURIComponent(selectedDate)}`);
      setBoard(data);
      setErrorMsg('');
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to load desk board.');
    } finally {
      setLoading(false);
    }
  }, [selectedDate]);

  useEffect(() => {
    load();
  }, [load, liveTick]);

  const runTransition = async (booking: BookingSummary, action: string) => {
    if (!booking.id) return;
    setBusy(true);
    setErrorMsg('');
    setNotice('');
    try {
      await apiFetch(`/api/staff/bookings/${booking.id}/transition`, {
        method: 'POST',
        body: JSON.stringify({ action, open_standby_offer: action === 'no_show' || action === 'release' }),
      });
      setNotice(`${booking.code} (${booking.team_name}) → ${action.replace('_', ' ')}.`);
      await load();
      onGlobalRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Transition failed.');
    } finally {
      setBusy(false);
    }
  };

  const toggleRainMode = async () => {
    if (!board) return;
    setBusy(true);
    setErrorMsg('');
    setNotice('');
    try {
      const next = !board.outdoor_closed;
      await apiFetch('/api/staff/rain-mode', {
        method: 'POST',
        body: JSON.stringify({
          booking_date: selectedDate,
          enabled: next,
          note: next
            ? 'Rain Mode ON — outdoor grass turf (A–D) paused. Covered Courts 1 & 2 stay open.'
            : '',
        }),
      });
      setNotice(next ? 'Rain Mode enabled — outdoor pitches locked.' : 'Rain Mode cleared — outdoor pitches reopened.');
      await load();
      onGlobalRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Rain Mode update failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleLoadDemo = async () => {
    setBusy(true);
    setErrorMsg('');
    setNotice('');
    try {
      const res = await apiFetch<{ bookings: number }>(`/api/staff/demo/load?date=${encodeURIComponent(selectedDate)}`, {
        method: 'POST',
      });
      setNotice(`Loaded sample matchday (${res.bookings} bookings, wet Pitch D, released standby slot, pending extension).`);
      setSelectedHour(18);
      await load();
      onGlobalRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Could not load demo data.');
    } finally {
      setBusy(false);
    }
  };

  const handleResolveExtension = async (id: number, decision: 'approve' | 'deny') => {
    setBusy(true);
    setErrorMsg('');
    setNotice('');
    try {
      await apiFetch(`/api/staff/extensions/${id}/resolve`, {
        method: 'POST',
        body: JSON.stringify({ decision }),
      });
      setNotice(`Extension request ${decision}d.`);
      await load();
      onGlobalRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Could not resolve extension.');
    } finally {
      setBusy(false);
    }
  };

  const handleCreateStaff = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg('');
    setNotice('');
    try {
      await apiFetch('/api/staff/users', {
        method: 'POST',
        body: JSON.stringify({ name: newName, email: newEmail, role: newRole, password: newPassword }),
      });
      setNotice(`Created ${newRole} account for ${newEmail}.`);
      setNewName('');
      setNewEmail('');
      setNewPassword('');
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Could not create staff user.');
    }
  };

  if (loading || !board) {
    return (
      <div className="page">
        {errorMsg ? <div className="banner-error">{errorMsg}</div> : <div className="state-box">Loading manager desk…</div>}
      </div>
    );
  }

  const pendingExtensions = (board.extension_requests ?? []).filter((r) => r.status === 'pending');
  const openIncidents = (board.incidents ?? []).filter((i) => !i.resolved);
  const filteredBookings = board.bookings.filter((b) => statusFilter === 'all' || b.status === statusFilter);
  const hours: number[] = [];
  for (let h = board.open_hour; h < board.close_hour; h++) hours.push(h);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <div className="mono muted" style={{ fontSize: '0.78rem' }}>MANAGER DESK · {user.name.toUpperCase()}</div>
          <h1 className="page-title">Live Operations Board</h1>
        </div>
        <div className="row">
          <input type="date" value={selectedDate} onChange={(e) => onDateChange(e.target.value)} aria-label="Operations date" />
          <button
            type="button"
            className={`btn ${board.outdoor_closed ? 'btn-primary' : 'btn-danger'}`}
            disabled={busy}
            onClick={toggleRainMode}
          >
            {board.outdoor_closed ? 'Clear Rain Mode' : 'Rain Mode (Close A–D)'}
          </button>
          {board.demo_mode && (
            <button type="button" className="btn btn-amber" disabled={busy} onClick={handleLoadDemo}>
              Load Demo Day
            </button>
          )}
          <button type="button" className="btn btn-cobalt" onClick={() => onNavigate('/summary')}>
            Post-Day Summary →
          </button>
        </div>
      </div>

      {errorMsg && <div className="banner-error" role="alert">{errorMsg}</div>}
      {notice && <div className="banner-ok">{notice}</div>}

      {/* Extension Alert Strip */}
      {pendingExtensions.length > 0 && (
        <section className="panel-outline" style={{ marginBottom: 18, borderColor: 'var(--cobalt)' }}>
          <h2 className="section-heading" style={{ color: 'var(--cobalt)' }}>
            Pending next-hour extensions ({pendingExtensions.length})
          </h2>
          {pendingExtensions.map((req) => (
            <div key={req.id} className="list-row">
              <div>
                <strong>{req.team_name}</strong> ({req.booking_code}) wants{' '}
                <strong className="mono">{req.requested_slot_label}</strong> on {req.layout_label}
                {req.reason && <div className="muted" style={{ fontSize: '0.84rem' }}>{req.reason}</div>}
              </div>
              <div className="row">
                <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => handleResolveExtension(req.id, 'approve')}>
                  Approve (Atomic Lock)
                </button>
                <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={() => handleResolveExtension(req.id, 'deny')}>
                  Deny
                </button>
              </div>
            </div>
          ))}
        </section>
      )}

      {/* Hour + Blueprint */}
      <div className="split-layout" style={{ marginBottom: 24 }}>
        <div className="stack">
          <div className="row-between">
            <div className="chip-group">
              {(['all', '5v5', '7v7', '11v11', 'Court'] as FormatFilter[]).map((f) => (
                <button key={f} type="button" className={`chip ${formatFilter === f ? 'active' : ''}`} onClick={() => setFormatFilter(f)}>
                  {f === 'all' ? 'All' : f}
                </button>
              ))}
            </div>
            <select
              aria-label="Inspect hour"
              value={selectedHour}
              onChange={(e) => setSelectedHour(Number(e.target.value))}
              className="mono"
              style={{ minHeight: 36, padding: '4px 8px', border: '1.5px solid var(--ink)' }}
            >
              {hours.map((h) => (
                <option key={h} value={h}>{formatSlotRange(h)}</option>
              ))}
            </select>
          </div>
          <TurfBlueprint
            board={board}
            selectedHour={selectedHour}
            formatFilter={formatFilter}
            highlightedUnits={highlightedUnits}
            onSelectLayout={(layout) => setWalkInLayout(layout)}
          />
        </div>

        <aside className="stack">
          <section className="section-block">
            <h2 className="section-heading">Open incidents ({openIncidents.length})</h2>
            {openIncidents.length === 0 ? (
              <p className="muted" style={{ margin: 0 }}>All pitches clean.</p>
            ) : (
              openIncidents.map((inc) => (
                <div key={inc.id} className="list-row" style={{ alignItems: 'flex-start' }}>
                  <div>
                    <span className="badge badge-wet">{inc.category}</span>{' '}
                    <strong>{inc.unit_code ?? 'Venue'}</strong>
                    <div style={{ fontSize: '0.85rem', marginTop: 4 }}>{inc.note}</div>
                  </div>
                </div>
              ))
            )}
            <button type="button" className="btn btn-sm" style={{ marginTop: 10 }} onClick={() => onNavigate('/grounds')}>
              Open Grounds & Lights →
            </button>
          </section>

          <section className="section-block">
            <h2 className="section-heading">Live desk activity</h2>
            <div style={{ maxHeight: 240, overflowY: 'auto' }}>
              {(board.audit_events ?? []).slice(0, 12).map((ev) => (
                <div key={ev.id} style={{ padding: '6px 0', borderBottom: '1px solid var(--line)', fontSize: '0.82rem' }}>
                  <div>{ev.summary}</div>
                  <div className="mono muted" style={{ fontSize: '0.7rem' }}>{ev.actor_role} · {ev.actor_label}</div>
                </div>
              ))}
              {(!board.audit_events || board.audit_events.length === 0) && (
                <p className="muted">No activity logged yet today. Click <strong>Load Demo Day</strong> to explore realistic traffic.</p>
              )}
            </div>
          </section>
        </aside>
      </div>

      {/* Bookings Ledger */}
      <section className="section-block">
        <div className="row-between" style={{ marginBottom: 10 }}>
          <h2 className="section-heading" style={{ margin: 0 }}>Bookings ledger ({filteredBookings.length})</h2>
          <div className="chip-group">
            {['all', 'confirmed', 'checked_in', 'playing', 'completed', 'no_show', 'released'].map((st) => (
              <button key={st} type="button" className={`chip ${statusFilter === st ? 'active' : ''}`} onClick={() => setStatusFilter(st)}>
                {st.replace('_', ' ')}
              </button>
            ))}
          </div>
        </div>

        {filteredBookings.length === 0 ? (
          <div className="state-box">No bookings match this filter for {selectedDate}.</div>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Slot</th>
                  <th>Layout</th>
                  <th>Team & Captain</th>
                  <th>Fee</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredBookings.map((b) => (
                  <tr key={b.code}>
                    <td className="mono"><strong>{b.code}</strong></td>
                    <td className="mono">{formatSlotRange(b.slot_hour)}</td>
                    <td>{b.layout_label}</td>
                    <td>
                      <strong>{b.team_name}</strong>
                      <div className="muted" style={{ fontSize: '0.8rem' }}>
                        {b.captain_name}{b.captain_phone ? ` · ${b.captain_phone}` : ''}
                      </div>
                    </td>
                    <td className="mono">{formatMoney(b.price_amount ?? 0, board.currency_symbol)}</td>
                    <td><StatusBadge status={b.status} /></td>
                    <td>
                      <div className="row" style={{ gap: 4 }}>
                        {b.status === 'confirmed' && (
                          <>
                            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => runTransition(b, 'check_in')}>Check In</button>
                            <button type="button" className="btn btn-amber btn-sm" disabled={busy} onClick={() => runTransition(b, 'no_show')}>No-Show → Standby</button>
                          </>
                        )}
                        {b.status === 'checked_in' && (
                          <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => runTransition(b, 'start')}>Start Play</button>
                        )}
                        {b.status === 'playing' && (
                          <button type="button" className="btn btn-cobalt btn-sm" disabled={busy} onClick={() => runTransition(b, 'complete')}>Complete</button>
                        )}
                        {(b.status === 'confirmed' || b.status === 'checked_in') && (
                          <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={() => runTransition(b, 'cancel')}>Cancel</button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Add Staff User */}
      <section className="section-block" style={{ marginTop: 28, maxWidth: 680 }}>
        <h2 className="section-heading">Add staff account</h2>
        <form onSubmit={handleCreateStaff} className="field-row">
          <div className="field">
            <label htmlFor="st-name">Name</label>
            <input id="st-name" required value={newName} onChange={(e) => setNewName(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="st-email">Email</label>
            <input id="st-email" type="email" required value={newEmail} onChange={(e) => setNewEmail(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="st-role">Role</label>
            <select id="st-role" value={newRole} onChange={(e) => setNewRole(e.target.value as 'groundsman' | 'manager')}>
              <option value="groundsman">Groundsman</option>
              <option value="manager">Manager</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="st-pw">Password (8+ chars)</label>
            <input id="st-pw" type="password" minLength={8} required value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
          </div>
          <div>
            <button type="submit" className="btn btn-primary">Create account</button>
          </div>
        </form>
      </section>

      {walkInLayout && (
        <BookingModal
          layout={walkInLayout}
          allLayouts={board.layouts}
          bookingDate={selectedDate}
          slotHour={selectedHour}
          currency={board.currency_symbol}
          isWalkIn
          onClose={() => setWalkInLayout(null)}
          onSwitchLayout={(next) => setWalkInLayout(next)}
          onBooked={() => {
            setWalkInLayout(null);
            load();
            onGlobalRefresh();
          }}
        />
      )}
    </div>
  );
}
