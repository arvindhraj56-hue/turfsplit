import React, { useCallback, useEffect, useState } from 'react';
import { ApiError, apiFetch, formatMoney } from '../api';
import { StatusBadge } from '../components/StatusBadge';
import type { BookingSummary } from '../types';

interface MatchPassProps {
  code: string;
  currency: string;
  liveTick: number;
  onNavigate: (path: string) => void;
}

export function MatchPass({ code, currency, liveTick, onNavigate }: MatchPassProps) {
  const [booking, setBooking] = useState<BookingSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState('');
  const [actionMsg, setActionMsg] = useState('');
  const [extReason, setExtReason] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const data = await apiFetch<BookingSummary>(`/api/bookings/${encodeURIComponent(code)}`);
      setBooking(data);
      setErrorMsg('');
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Could not load booking pass.');
      setBooking(null);
    } finally {
      setLoading(false);
    }
  }, [code]);

  useEffect(() => {
    load();
  }, [load, liveTick]);

  const runAction = async (path: string, body?: object, successText?: string) => {
    setBusy(true);
    setActionMsg('');
    setErrorMsg('');
    try {
      await apiFetch(path, {
        method: 'POST',
        body: body ? JSON.stringify(body) : undefined,
      });
      setActionMsg(successText ?? 'Updated.');
      await load();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Action failed.');
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="page">
        <div className="state-box">Loading match pass <span className="mono">{code}</span>…</div>
      </div>
    );
  }

  if (!booking) {
    return (
      <div className="page">
        <div className="banner-error">{errorMsg || 'Booking not found.'}</div>
        <button type="button" className="btn" onClick={() => onNavigate('/')}>
          ← Back to Live Blueprint
        </button>
      </div>
    );
  }

  return (
    <div className="page" style={{ maxWidth: 680 }}>
      <div className="page-header">
        <div>
          <div className="mono muted" style={{ fontSize: '0.82rem' }}>MATCH PASS</div>
          <h1 className="page-title mono">{booking.code}</h1>
          <p className="page-subtitle">
            {booking.team_name} · Captain {booking.captain_name}
          </p>
        </div>
        <StatusBadge status={booking.status} />
      </div>

      {booking.unit_issues && booking.unit_issues.length > 0 && (
        <div className="banner-error" role="alert">
          <strong>Weather / maintenance alert:</strong> Pitch{' '}
          <strong>{booking.unit_issues.join(', ')}</strong> is currently marked closed. Check with the front desk about moving to a covered court.
        </div>
      )}

      {actionMsg && <div className="banner-ok">{actionMsg}</div>}
      {errorMsg && <div className="banner-error">{errorMsg}</div>}

      <div className="panel-outline stack">
        <div className="row-between">
          <div>
            <div className="mono muted" style={{ fontSize: '0.74rem' }}>LAYOUT</div>
            <strong style={{ fontSize: '1.15rem' }}>{booking.layout_label}</strong>
          </div>
          <div style={{ textAlign: 'right' }}>
            <div className="mono muted" style={{ fontSize: '0.74rem' }}>FEE</div>
            <strong className="mono" style={{ fontSize: '1.15rem' }}>
              {formatMoney(booking.price_amount ?? 0, currency)}
            </strong>
          </div>
        </div>

        <div className="row-between" style={{ borderTop: '1px solid var(--line)', paddingTop: 12 }}>
          <div>
            <div className="mono muted" style={{ fontSize: '0.74rem' }}>DATE & TIME</div>
            <strong className="mono">{booking.booking_date} · {booking.slot_label}</strong>
          </div>
          <div>
            <div className="mono muted" style={{ fontSize: '0.74rem' }}>FLOODLIGHTS</div>
            <span className="mono">{booking.lights_on ? 'ON' : 'OFF'}</span>
          </div>
        </div>

        <div className="row" style={{ borderTop: '1px solid var(--line)', paddingTop: 12 }}>
          {booking.status === 'confirmed' && (
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy}
              onClick={() => runAction(`/api/bookings/${booking.code}/check-in`, undefined, 'Checked in! Head to your pitch.')}
            >
              Check In at Gate
            </button>
          )}
          {(booking.status === 'confirmed' || booking.status === 'checked_in') && (
            <button
              type="button"
              className="btn btn-danger"
              disabled={busy}
              onClick={() => {
                if (window.confirm('Cancel this booking and release the pitch immediately?')) {
                  runAction(`/api/bookings/${booking.code}/cancel`, undefined, 'Booking cancelled and pitch released.');
                }
              }}
            >
              Cancel Booking
            </button>
          )}
          <button type="button" className="btn" onClick={() => onNavigate('/')}>
            ← Back to Map
          </button>
        </div>
      </div>

      {booking.can_request_extension && (
        <section className="section-block" style={{ marginTop: 22 }}>
          <h2 className="section-heading">Want one more hour?</h2>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              runAction(
                `/api/bookings/${booking.code}/extension`,
                { reason: extReason },
                'Extension request sent to the front desk!'
              );
              setExtReason('');
            }}
            className="stack"
            style={{ gap: 10 }}
          >
            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor="ext-reason">Reason (optional)</label>
              <input
                id="ext-reason"
                type="text"
                maxLength={200}
                value={extReason}
                onChange={(e) => setExtReason(e.target.value)}
                placeholder="e.g. Match tied — asking to play one more hour"
              />
            </div>
            <button type="submit" className="btn btn-cobalt" disabled={busy}>
              Request Next Hour
            </button>
          </form>
        </section>
      )}

      {booking.extensions && booking.extensions.length > 0 && (
        <section className="section-block" style={{ marginTop: 22 }}>
          <h2 className="section-heading">Extension requests</h2>
          {booking.extensions.map((ext) => (
            <div key={ext.id} className="list-row">
              <div>
                <strong className="mono">{ext.requested_slot_label}</strong>
                {ext.reason && <div className="muted" style={{ fontSize: '0.85rem' }}>{ext.reason}</div>}
              </div>
              <StatusBadge status={ext.status === 'approved' ? 'playing' : ext.status === 'denied' ? 'cancelled' : 'checked_in'} />
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
