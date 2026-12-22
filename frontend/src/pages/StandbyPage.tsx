import React, { useCallback, useEffect, useState } from 'react';
import { ApiError, apiFetch, formatMoney } from '../api';
import type { BoardPayload, BookingSummary, StandbyEntryPublic, StandbyOffer } from '../types';

interface StandbyPageProps {
  board: BoardPayload;
  selectedDate: string;
  liveTick: number;
  onNavigate: (path: string) => void;
}

interface StandbyResponse {
  date: string;
  offers: StandbyOffer[];
  waiting: StandbyEntryPublic[];
}

export function StandbyPage({ board, selectedDate, liveTick, onNavigate }: StandbyPageProps) {
  const [data, setData] = useState<StandbyResponse>({ date: selectedDate, offers: [], waiting: [] });
  const [loading, setLoading] = useState(true);
  const [teamName, setTeamName] = useState('');
  const [captainName, setCaptainName] = useState('');
  const [captainPhone, setCaptainPhone] = useState('');
  const [slotHour, setSlotHour] = useState<number>(Math.min(Math.max(new Date().getHours(), board.open_hour), board.close_hour - 1));
  const [layoutCode, setLayoutCode] = useState<string>('C');
  const [savedToken, setSavedToken] = useState<string>(() => localStorage.getItem('turfsplit_standby_token') ?? '');
  const [errorMsg, setErrorMsg] = useState('');
  const [okMsg, setOkMsg] = useState('');
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await apiFetch<StandbyResponse>(`/api/standby?date=${encodeURIComponent(selectedDate)}`);
      setData(res);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to load standby queue.');
    } finally {
      setLoading(false);
    }
  }, [selectedDate]);

  useEffect(() => {
    load();
  }, [load, liveTick]);

  const handleJoin = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg('');
    setOkMsg('');
    try {
      const res = await apiFetch<{ claim_token: string; position: number; team_name: string }>('/api/standby', {
        method: 'POST',
        body: JSON.stringify({
          booking_date: selectedDate,
          slot_hour: slotHour,
          layout_code: layoutCode,
          team_name: teamName,
          captain_name: captainName,
          captain_phone: captainPhone,
        }),
      });
      localStorage.setItem('turfsplit_standby_token', res.claim_token);
      setSavedToken(res.claim_token);
      setOkMsg(`${res.team_name} is #${res.position} on the standby list. Your pass is saved on this device!`);
      setTeamName('');
      setCaptainName('');
      setCaptainPhone('');
      await load();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Could not join standby.');
    }
  };

  const handleClaim = async (offer: StandbyOffer) => {
    setErrorMsg('');
    setOkMsg('');
    setBusyId(offer.id);
    try {
      const payload = savedToken
        ? { claim_token: savedToken }
        : {
            team_name: teamName.trim() || 'Walk-In Squad',
            captain_name: captainName.trim() || 'Gate Captain',
            captain_phone: captainPhone.trim(),
          };
      const booking = await apiFetch<BookingSummary>(`/api/standby/offers/${offer.id}/claim`, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      localStorage.removeItem('turfsplit_standby_token');
      setSavedToken('');
      onNavigate(`/booking/${booking.code}`);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Could not claim this slot.');
      await load();
    } finally {
      setBusyId(null);
    }
  };

  const hours: number[] = [];
  for (let h = board.open_hour; h < board.close_hour; h++) hours.push(h);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Walk-In Standby Queue</h1>
          <p className="page-subtitle">
            When a booked team misses the check-in grace window, their pitch drops here live. First tap to claim wins atomically.
          </p>
        </div>
        {savedToken && (
          <div className="badge badge-playing" style={{ padding: '6px 10px' }}>
            Standby pass ready on this phone
          </div>
        )}
      </div>

      {errorMsg && <div className="banner-error" role="alert">{errorMsg}</div>}
      {okMsg && <div className="banner-ok">{okMsg}</div>}

      <div className="split-layout">
        <div className="stack">
          <section className="section-block">
            <h2 className="section-heading">Open released slots right now</h2>
            {loading ? (
              <div className="state-box">Checking for released pitches…</div>
            ) : data.offers.length === 0 ? (
              <div className="state-box">
                No no-show releases open right now. Join the standby queue to be ready the second one drops.
              </div>
            ) : (
              <div className="stack" style={{ gap: 10 }}>
                {data.offers.map((offer) => (
                  <div key={offer.id} className="panel-outline live-flash row-between">
                    <div>
                      <div className="mono" style={{ fontSize: '0.76rem', color: 'var(--cobalt)', fontWeight: 700 }}>
                        RELEASED · LIVE CLAIM RACE
                      </div>
                      <strong style={{ fontSize: '1.15rem' }}>{offer.layout_label}</strong>
                      <div className="mono muted" style={{ fontSize: '0.84rem' }}>
                        {offer.slot_label} · {formatMoney(offer.price_amount, board.currency_symbol)}
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-cobalt"
                      disabled={busyId === offer.id}
                      onClick={() => handleClaim(offer)}
                    >
                      {busyId === offer.id ? 'Claiming…' : 'Claim Now'}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="section-block">
            <h2 className="section-heading">Waiting teams ({data.waiting.length})</h2>
            {data.waiting.length === 0 ? (
              <p className="muted">No teams currently waiting.</p>
            ) : (
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Team</th>
                      <th>Slot</th>
                      <th>Format</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.waiting.map((entry) => (
                      <tr key={entry.id}>
                        <td className="mono">{entry.position}</td>
                        <td><strong>{entry.team_name}</strong></td>
                        <td className="mono">{entry.slot_label}</td>
                        <td>{entry.layout_label}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>

        <aside className="section-block">
          <h2 className="section-heading">Join the standby list</h2>
          <form onSubmit={handleJoin}>
            <div className="field-row">
              <div className="field">
                <label htmlFor="sb-hour">Hour</label>
                <select id="sb-hour" value={slotHour} onChange={(e) => setSlotHour(Number(e.target.value))}>
                  {hours.map((h) => (
                    <option key={h} value={h}>{String(h).padStart(2, '0')}:00</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="sb-layout">Layout</label>
                <select id="sb-layout" value={layoutCode} onChange={(e) => setLayoutCode(e.target.value)}>
                  {board.layouts.map((l) => (
                    <option key={l.code} value={l.code}>{l.short_label}</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="field">
              <label htmlFor="sb-team">Team name</label>
              <input id="sb-team" required minLength={2} value={teamName} onChange={(e) => setTeamName(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="sb-captain">Captain name</label>
              <input id="sb-captain" required minLength={2} value={captainName} onChange={(e) => setCaptainName(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="sb-phone">Phone (optional)</label>
              <input id="sb-phone" value={captainPhone} onChange={(e) => setCaptainPhone(e.target.value)} />
            </div>
            <button type="submit" className="btn btn-primary" style={{ width: '100%' }}>
              Join Standby Queue
            </button>
          </form>
        </aside>
      </div>
    </div>
  );
}
