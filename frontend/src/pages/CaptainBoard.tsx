import React, { useMemo, useState } from 'react';
import { formatHour, formatMoney, formatSlotRange } from '../api';
import { BookingModal } from '../components/BookingModal';
import { StatusBadge } from '../components/StatusBadge';
import { TurfBlueprint, type FormatFilter } from '../components/TurfBlueprint';
import type { BoardPayload, BookingSummary, LayoutSpec } from '../types';

interface CaptainBoardProps {
  board: BoardPayload;
  selectedDate: string;
  onDateChange: (d: string) => void;
  highlightedUnits: string[];
  onRefresh: () => void;
  onNavigate: (path: string) => void;
}

export function CaptainBoard({
  board,
  selectedDate,
  onDateChange,
  highlightedUnits,
  onRefresh,
  onNavigate,
}: CaptainBoardProps) {
  const defaultHour = useMemo(() => {
    const nowHour = new Date().getHours();
    return Math.min(Math.max(nowHour, board.open_hour), board.close_hour - 1);
  }, [board.open_hour, board.close_hour]);

  const [selectedHour, setSelectedHour] = useState<number>(defaultHour);
  const [formatFilter, setFormatFilter] = useState<FormatFilter>('all');
  const [modalLayout, setModalLayout] = useState<LayoutSpec | null>(null);
  const [lookupCode, setLookupCode] = useState('');
  const [lookupErr, setLookupErr] = useState('');
  const [activeInfo, setActiveInfo] = useState<BookingSummary | null>(null);

  const hours = useMemo(() => {
    const list: number[] = [];
    for (let h = board.open_hour; h < board.close_hour; h++) list.push(h);
    return list;
  }, [board.open_hour, board.close_hour]);

  const filteredLayouts = useMemo(() => {
    if (formatFilter === 'all') return board.layouts;
    return board.layouts.filter((l) => l.format_label === formatFilter);
  }, [board.layouts, formatFilter]);

  const locksNow = board.locks_by_hour[String(selectedHour)] ?? {};
  const unitStatusMap = useMemo(() => new Map(board.units.map((u) => [u.code, u.status])), [board.units]);
  const hourOffers = board.standby_offers.filter((o) => o.slot_hour === selectedHour);

  const handleLookup = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = lookupCode.trim().toUpperCase();
    if (!cleaned) {
      setLookupErr('Enter a booking code like TS-4K92.');
      return;
    }
    setLookupErr('');
    onNavigate(`/booking/${cleaned}`);
  };

  const countOpenUnits = (h: number) => {
    const locks = board.locks_by_hour[String(h)] ?? {};
    return board.units.filter((u) => u.status === 'open' && !locks[u.code]).length;
  };

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Live Turf & Court Blueprint</h1>
          <p className="page-subtitle">
            One 11v11 turf splits into two 7v7 halves or four 5v5 pitches — plus two covered rain-safe courts.
            Claiming a split locks every overlapping pitch live.
          </p>
        </div>
        <div className="row">
          <div className="field" style={{ marginBottom: 0 }}>
            <label htmlFor="board-date">Date</label>
            <input
              id="board-date"
              type="date"
              value={selectedDate}
              onChange={(e) => onDateChange(e.target.value)}
            />
          </div>
        </div>
      </div>

      {/* Live standby release alert strip */}
      {board.standby_offers.length > 0 && (
        <div className="banner-info row-between" style={{ marginBottom: 18 }}>
          <div>
            <strong>{board.standby_offers.length} released no-show slot{board.standby_offers.length > 1 ? 's' : ''} open right now!</strong>{' '}
            First group to claim wins atomically.
          </div>
          <button type="button" className="btn btn-cobalt btn-sm" onClick={() => onNavigate('/standby')}>
            Go to Standby Claim →
          </button>
        </div>
      )}

      {/* Format Filter + Hour Strip */}
      <div className="stack" style={{ marginBottom: 18, gap: 12 }}>
        <div className="row-between">
          <div className="chip-group" role="group" aria-label="Filter pitch format">
            {([
              ['all', 'All Pitches', 'active'],
              ['5v5', '5v5 Quarter', 'active-5v5'],
              ['7v7', '7v7 Half', 'active-7v7'],
              ['11v11', 'Full 11v11', 'active-11v11'],
              ['Court', 'Covered Court', 'active-court'],
            ] as const).map(([val, label, cls]) => (
              <button
                key={val}
                type="button"
                className={`chip ${formatFilter === val ? cls : ''}`}
                onClick={() => setFormatFilter(val)}
              >
                {label}
              </button>
            ))}
          </div>
          <span className="mono muted" style={{ fontSize: '0.82rem' }}>
            Selected: <strong>{formatSlotRange(selectedHour)}</strong>
          </span>
        </div>

        <div className="slot-strip" role="group" aria-label="Select time slot">
          {hours.map((h) => {
            const open = countOpenUnits(h);
            const active = h === selectedHour;
            return (
              <button
                key={h}
                type="button"
                className={`slot-btn ${active ? 'active' : ''} ${open === 0 ? 'full' : ''}`}
                onClick={() => {
                  setSelectedHour(h);
                  setActiveInfo(null);
                }}
              >
                <strong>{formatHour(h)}</strong>
                <span>{open === 0 ? 'FULL' : `${open} open`}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="split-layout">
        <div className="stack">
          <TurfBlueprint
            board={board}
            selectedHour={selectedHour}
            formatFilter={formatFilter}
            highlightedUnits={highlightedUnits}
            onSelectLayout={(layout) => {
              setActiveInfo(null);
              setModalLayout(layout);
            }}
            onSelectBooking={(booking) => setActiveInfo(booking)}
          />

          {activeInfo && (
            <div className="panel-outline row-between">
              <div>
                <div className="row" style={{ marginBottom: 4 }}>
                  <strong>{activeInfo.team_name}</strong>
                  <StatusBadge status={activeInfo.status} />
                  <span className="mono">{activeInfo.code}</span>
                </div>
                <div className="mono muted" style={{ fontSize: '0.8rem' }}>
                  {activeInfo.format_label} · Units [{activeInfo.units.join(', ')}] · {formatSlotRange(activeInfo.slot_hour)}
                </div>
              </div>
              <button type="button" className="btn btn-sm" onClick={() => setActiveInfo(null)}>
                Dismiss
              </button>
            </div>
          )}

          {hourOffers.length > 0 && (
            <div className="section-block">
              <h2 className="section-heading">Released slots this hour</h2>
              {hourOffers.map((offer) => (
                <div key={offer.id} className="list-row">
                  <div>
                    <strong>{offer.layout_label}</strong>{' '}
                    <span className="mono muted">{offer.slot_label}</span>
                  </div>
                  <button type="button" className="btn btn-cobalt btn-sm" onClick={() => onNavigate('/standby')}>
                    Claim {formatMoney(offer.price_amount, board.currency_symbol)}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Side Action Column */}
        <aside className="stack">
          <section className="section-block">
            <h2 className="section-heading">Book {formatHour(selectedHour)} by layout</h2>
            <div className="stack" style={{ gap: 8 }}>
              {filteredLayouts.map((layout) => {
                const blockedBy = layout.units.filter((u) => locksNow[u] || unitStatusMap.get(u) !== 'open');
                const available = blockedBy.length === 0;
                const waitCount = board.standby_counts[`${selectedHour}:${layout.code}`] ?? 0;
                return (
                  <div
                    key={layout.code}
                    className={`list-row ${layout.units.some((u) => highlightedUnits.includes(u)) ? 'live-flash' : ''}`}
                    style={{ border: '1.5px solid var(--line)', padding: '10px 12px', borderBottomWidth: '1.5px' }}
                  >
                    <div>
                      <div style={{ fontWeight: 700 }}>{layout.label}</div>
                      <div className="mono muted" style={{ fontSize: '0.78rem' }}>
                        {available
                          ? `${formatMoney(layout.price_amount, board.currency_symbol)} · up to ${layout.capacity_players} players`
                          : `Blocked on ${blockedBy.join(', ')}${waitCount ? ` · ${waitCount} on standby` : ''}`}
                      </div>
                    </div>
                    {available ? (
                      <button type="button" className="btn btn-primary btn-sm" onClick={() => setModalLayout(layout)}>
                        Book
                      </button>
                    ) : (
                      <button type="button" className="btn btn-sm" onClick={() => onNavigate('/standby')}>
                        Standby
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </section>

          <section className="section-block">
            <h2 className="section-heading">Have a booking code?</h2>
            <form onSubmit={handleLookup} className="stack" style={{ gap: 8 }}>
              <div className="field" style={{ marginBottom: 0 }}>
                <label htmlFor="lookup-code">Match pass code</label>
                <input
                  id="lookup-code"
                  type="text"
                  className="mono"
                  placeholder="TS-N718"
                  value={lookupCode}
                  onChange={(e) => setLookupCode(e.target.value)}
                />
              </div>
              {lookupErr && <div className="banner-error" style={{ marginBottom: 0 }}>{lookupErr}</div>}
              <button type="submit" className="btn">
                Open My Match Pass
              </button>
            </form>
          </section>

          <section className="section-block">
            <h2 className="section-heading">Field conditions</h2>
            <div className="stack" style={{ gap: 6 }}>
              {board.units.map((u) => (
                <div key={u.code} className="row-between" style={{ fontSize: '0.86rem' }}>
                  <span>
                    <strong>{u.code}</strong> · {u.label}
                  </span>
                  <StatusBadge status={u.status} />
                </div>
              ))}
            </div>
          </section>
        </aside>
      </div>

      {modalLayout && (
        <BookingModal
          layout={modalLayout}
          allLayouts={board.layouts}
          bookingDate={selectedDate}
          slotHour={selectedHour}
          currency={board.currency_symbol}
          onClose={() => setModalLayout(null)}
          onSwitchLayout={(next) => setModalLayout(next)}
          onBooked={(created) => {
            setModalLayout(null);
            onRefresh();
            onNavigate(`/booking/${created.code}`);
          }}
        />
      )}
    </div>
  );
}
