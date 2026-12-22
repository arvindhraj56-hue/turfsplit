import React, { useCallback, useEffect, useState } from 'react';
import { ApiError, apiFetch } from '../api';
import { StatusBadge } from '../components/StatusBadge';
import type { BoardPayload, StaffUser, UnitStatus } from '../types';

interface GroundsBoardProps {
  user: StaffUser;
  selectedDate: string;
  liveTick: number;
  onGlobalRefresh: () => void;
}

export function GroundsBoard({ user, selectedDate, liveTick, onGlobalRefresh }: GroundsBoardProps) {
  const [board, setBoard] = useState<BoardPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState('');
  const [notice, setNotice] = useState('');
  const [noteDrafts, setNoteDrafts] = useState<Record<string, string>>({});

  // Incident form
  const [incUnit, setIncUnit] = useState<string>('');
  const [incCategory, setIncCategory] = useState<string>('surface');
  const [incNote, setIncNote] = useState('');

  const load = useCallback(async () => {
    try {
      const data = await apiFetch<BoardPayload>(`/api/staff/board?date=${encodeURIComponent(selectedDate)}`);
      setBoard(data);
      const drafts: Record<string, string> = {};
      data.units.forEach((u) => {
        drafts[u.code] = u.status_note;
      });
      setNoteDrafts((prev) => (Object.keys(prev).length === 0 ? drafts : prev));
      setErrorMsg('');
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Could not load grounds board.');
    } finally {
      setLoading(false);
    }
  }, [selectedDate]);

  useEffect(() => {
    load();
  }, [load, liveTick]);

  const updateUnit = async (unitCode: string, body: { status?: UnitStatus; status_note?: string; net_reset_done?: boolean }) => {
    setErrorMsg('');
    setNotice('');
    try {
      await apiFetch(`/api/staff/units/${unitCode}`, {
        method: 'PATCH',
        body: JSON.stringify(body),
      });
      setNotice(`Updated Pitch/Court ${unitCode}. Every captain's map updated live.`);
      await load();
      onGlobalRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to update unit.');
    }
  };

  const toggleLight = async (bankCode: string, isOn: boolean) => {
    setErrorMsg('');
    try {
      await apiFetch(`/api/staff/floodlights/${bankCode}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_on: isOn }),
      });
      setNotice(`Floodlight bank '${bankCode}' turned ${isOn ? 'ON' : 'OFF'}.`);
      await load();
      onGlobalRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to toggle lights.');
    }
  };

  const handleLogIncident = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg('');
    try {
      await apiFetch('/api/staff/incidents', {
        method: 'POST',
        body: JSON.stringify({ unit_code: incUnit || null, category: incCategory, note: incNote }),
      });
      setIncNote('');
      setNotice('Incident logged.');
      await load();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to log incident.');
    }
  };

  const handleResolveIncident = async (id: number, resolved: boolean) => {
    await apiFetch(`/api/staff/incidents/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ resolved }),
    });
    await load();
  };

  if (loading || !board) {
    return (
      <div className="page">
        {errorMsg ? <div className="banner-error">{errorMsg}</div> : <div className="state-box">Loading grounds & lights…</div>}
      </div>
    );
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <div className="mono muted" style={{ fontSize: '0.78rem' }}>GROUNDS OPS · {user.name.toUpperCase()}</div>
          <h1 className="page-title">Pitches, Nets & Floodlights</h1>
          <p className="page-subtitle">
            Marking a quadrant Wet or Maintenance immediately blocks overlapping 7v7 and 11v11 bookings on captains’ phones.
          </p>
        </div>
      </div>

      {errorMsg && <div className="banner-error" role="alert">{errorMsg}</div>}
      {notice && <div className="banner-ok">{notice}</div>}

      {/* Floodlight Banks */}
      <section className="section-block" style={{ marginBottom: 24 }}>
        <h2 className="section-heading">Floodlight banks</h2>
        <div className="grounds-grid">
          {board.floodlights.map((bank) => (
            <div
              key={bank.code}
              className="panel-outline row-between"
              style={{ background: bank.is_on ? 'var(--amber-bg)' : 'var(--bg)' }}
            >
              <div>
                <strong>{bank.label}</strong>
                <div className="mono muted" style={{ fontSize: '0.78rem' }}>
                  {bank.total_minutes_today} min logged today
                </div>
              </div>
              <button
                type="button"
                className={`btn btn-sm ${bank.is_on ? 'btn-amber' : 'btn-primary'}`}
                onClick={() => toggleLight(bank.code, !bank.is_on)}
              >
                {bank.is_on ? 'Turn OFF' : 'Turn ON'}
              </button>
            </div>
          ))}
        </div>
      </section>

      {/* Pitch Units */}
      <section className="section-block" style={{ marginBottom: 24 }}>
        <h2 className="section-heading">Field quadrants & covered courts</h2>
        <div className="grounds-grid">
          {board.units.map((unit) => (
            <div key={unit.code} className="panel-outline stack" style={{ gap: 10 }}>
              <div className="row-between">
                <strong>{unit.label}</strong>
                <StatusBadge status={unit.status} />
              </div>

              <div className="row">
                {(['open', 'wet', 'maintenance'] as UnitStatus[]).map((st) => (
                  <button
                    key={st}
                    type="button"
                    className={`btn btn-sm ${unit.status === st ? (st === 'open' ? 'btn-primary' : 'btn-danger') : ''}`}
                    onClick={() => updateUnit(unit.code, { status: st, status_note: noteDrafts[unit.code] ?? '' })}
                  >
                    {st}
                  </button>
                ))}
              </div>

              <div className="field" style={{ marginBottom: 0 }}>
                <label htmlFor={`note-${unit.code}`}>Field note</label>
                <div className="row" style={{ flexWrap: 'nowrap' }}>
                  <input
                    id={`note-${unit.code}`}
                    type="text"
                    style={{ width: '100%' }}
                    value={noteDrafts[unit.code] ?? ''}
                    onChange={(e) => setNoteDrafts((d) => ({ ...d, [unit.code]: e.target.value }))}
                    placeholder="Standing water, net hook..."
                  />
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => updateUnit(unit.code, { status_note: noteDrafts[unit.code] ?? '' })}
                  >
                    Save
                  </button>
                </div>
              </div>

              <div className="row-between" style={{ borderTop: '1px solid var(--line)', paddingTop: 8 }}>
                <span className="mono" style={{ fontSize: '0.78rem' }}>
                  Net reset: <strong>{unit.net_reset_done ? 'DONE' : 'NEEDED'}</strong>
                </span>
                <button
                  type="button"
                  className={`btn btn-sm ${unit.net_reset_done ? '' : 'btn-cobalt'}`}
                  onClick={() => updateUnit(unit.code, { net_reset_done: !unit.net_reset_done })}
                >
                  {unit.net_reset_done ? 'Flag Needed' : 'Mark Reset Done'}
                </button>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Incidents */}
      <div className="split-layout">
        <section className="section-block">
          <h2 className="section-heading">Incidents log</h2>
          {(board.incidents ?? []).length === 0 ? (
            <div className="state-box">No incidents logged.</div>
          ) : (
            (board.incidents ?? []).map((inc) => (
              <div key={inc.id} className="list-row">
                <div>
                  <span className={`badge ${inc.resolved ? 'badge-completed' : 'badge-wet'}`}>{inc.category}</span>{' '}
                  <strong>{inc.unit_code ?? 'Venue'}</strong>
                  <div style={{ fontSize: '0.88rem', marginTop: 4 }}>{inc.note}</div>
                </div>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => handleResolveIncident(inc.id, !inc.resolved)}
                >
                  {inc.resolved ? 'Reopen' : 'Resolve'}
                </button>
              </div>
            ))
          )}
        </section>

        <aside className="section-block">
          <h2 className="section-heading">Log field incident</h2>
          <form onSubmit={handleLogIncident}>
            <div className="field-row">
              <div className="field">
                <label htmlFor="inc-unit">Pitch / Court</label>
                <select id="inc-unit" value={incUnit} onChange={(e) => setIncUnit(e.target.value)}>
                  <option value="">Whole venue</option>
                  {board.units.map((u) => (
                    <option key={u.code} value={u.code}>{u.code} — {u.label}</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="inc-cat">Category</label>
                <select id="inc-cat" value={incCategory} onChange={(e) => setIncCategory(e.target.value)}>
                  <option value="rain">Rain / Drainage</option>
                  <option value="net">Divider Net</option>
                  <option value="light">Floodlight</option>
                  <option value="surface">Turf Surface</option>
                  <option value="gear">Gear / Bibs</option>
                  <option value="other">Other</option>
                </select>
              </div>
            </div>
            <div className="field">
              <label htmlFor="inc-note">Details</label>
              <textarea id="inc-note" rows={3} required minLength={3} value={incNote} onChange={(e) => setIncNote(e.target.value)} />
            </div>
            <button type="submit" className="btn btn-primary" style={{ width: '100%' }}>
              Log Incident
            </button>
          </form>
        </aside>
      </div>
    </div>
  );
}
