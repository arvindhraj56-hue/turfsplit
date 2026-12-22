import React, { useState } from 'react';
import { ApiError, apiFetch, formatMoney, formatSlotRange, type ApiConflictSuggestion } from '../api';
import type { BookingSummary, LayoutSpec } from '../types';

interface BookingModalProps {
  layout: LayoutSpec;
  allLayouts: LayoutSpec[];
  bookingDate: string;
  slotHour: number;
  currency: string;
  isWalkIn?: boolean;
  onClose: () => void;
  onBooked: (booking: BookingSummary) => void;
  onSwitchLayout: (layout: LayoutSpec) => void;
}

export function BookingModal({
  layout,
  allLayouts,
  bookingDate,
  slotHour,
  currency,
  isWalkIn = false,
  onClose,
  onBooked,
  onSwitchLayout,
}: BookingModalProps) {
  const [teamName, setTeamName] = useState('');
  const [captainName, setCaptainName] = useState('');
  const [captainPhone, setCaptainPhone] = useState('');
  const [notes, setNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [suggestions, setSuggestions] = useState<ApiConflictSuggestion[]>([]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg('');
    setSuggestions([]);
    setSubmitting(true);
    try {
      const endpoint = isWalkIn ? '/api/staff/bookings' : '/api/bookings';
      const created = await apiFetch<BookingSummary>(endpoint, {
        method: 'POST',
        body: JSON.stringify({
          booking_date: bookingDate,
          slot_hour: slotHour,
          layout_code: layout.code,
          team_name: teamName,
          captain_name: captainName,
          captain_phone: captainPhone,
          notes,
        }),
      });
      onBooked(created);
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMsg(err.message);
        if (err.suggestions?.length) {
          setSuggestions(err.suggestions);
        }
      } else {
        setErrorMsg('Could not reach the server. Please check your connection.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="booking-modal-title">
      <div className="modal-box">
        <div className="row-between" style={{ marginBottom: 12 }}>
          <h2 id="booking-modal-title" style={{ margin: 0, fontSize: '1.25rem' }}>
            {isWalkIn ? 'Walk-In Desk Booking' : 'Claim Pitch Slot'}
          </h2>
          <button type="button" className="btn btn-sm" onClick={onClose} aria-label="Close modal">
            Close
          </button>
        </div>

        <div className="panel-surface" style={{ marginBottom: 14 }}>
          <div className="row-between">
            <strong>{layout.label}</strong>
            <span className="mono" style={{ fontWeight: 700 }}>{formatMoney(layout.price_amount, currency)}</span>
          </div>
          <div className="mono muted" style={{ fontSize: '0.82rem', marginTop: 4 }}>
            {bookingDate} · {formatSlotRange(slotHour)} · Locks units [{layout.units.join(', ')}]
          </div>
        </div>

        {errorMsg && (
          <div className="banner-error" role="alert">
            <strong>{errorMsg}</strong>
            {suggestions.length > 0 && (
              <div style={{ marginTop: 8 }}>
                <div className="mono" style={{ fontSize: '0.76rem', marginBottom: 6 }}>Open right now for this hour:</div>
                <div className="row">
                  {suggestions.map((s) => (
                    <button
                      key={s.code}
                      type="button"
                      className="btn btn-sm"
                      onClick={() => {
                        const target = allLayouts.find((l) => l.code === s.code);
                        if (target) {
                          setErrorMsg('');
                          setSuggestions([]);
                          onSwitchLayout(target);
                        }
                      }}
                    >
                      {s.label} ({formatMoney(s.price_amount, currency)})
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="bk-team">Team name</label>
            <input
              id="bk-team"
              type="text"
              required
              minLength={2}
              maxLength={80}
              value={teamName}
              onChange={(e) => setTeamName(e.target.value)}
              placeholder="e.g. Canal Street FC"
            />
          </div>
          <div className="field-row">
            <div className="field">
              <label htmlFor="bk-captain">Captain name</label>
              <input
                id="bk-captain"
                type="text"
                required
                minLength={2}
                maxLength={80}
                value={captainName}
                onChange={(e) => setCaptainName(e.target.value)}
                placeholder="e.g. Arjun V"
              />
            </div>
            <div className="field">
              <label htmlFor="bk-phone">Phone (optional)</label>
              <input
                id="bk-phone"
                type="tel"
                maxLength={30}
                value={captainPhone}
                onChange={(e) => setCaptainPhone(e.target.value)}
                placeholder="Desk contact only"
              />
            </div>
          </div>
          <div className="field">
            <label htmlFor="bk-notes">Notes (optional)</label>
            <input
              id="bk-notes"
              type="text"
              maxLength={280}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Bibs, divider net, late arrival..."
            />
          </div>
          <div className="row" style={{ justifyContent: 'flex-end', marginTop: 12 }}>
            <button type="button" className="btn" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? 'Locking pitch…' : `Confirm ${layout.short_label}`}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
