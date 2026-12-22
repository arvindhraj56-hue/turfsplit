import React from 'react';
import { formatMoney } from '../api';
import type { BoardPayload, BookingSummary, LayoutSpec, PitchUnit } from '../types';

export type FormatFilter = 'all' | '5v5' | '7v7' | '11v11' | 'Court';

interface TurfBlueprintProps {
  board: BoardPayload;
  selectedHour: number;
  formatFilter: FormatFilter;
  highlightedUnits?: string[];
  onSelectLayout: (layout: LayoutSpec) => void;
  onSelectBooking?: (booking: BookingSummary) => void;
}

const UNIT_RECTS: Record<string, { x: number; y: number; w: number; h: number }> = {
  A: { x: 24, y: 46, w: 220, h: 150 },
  B: { x: 244, y: 46, w: 220, h: 150 },
  C: { x: 24, y: 196, w: 220, h: 150 },
  D: { x: 244, y: 196, w: 220, h: 150 },
  K1: { x: 516, y: 46, w: 200, h: 140 },
  K2: { x: 516, y: 206, w: 200, h: 140 },
};

function getFill(unit: PitchUnit | undefined, booking: BookingSummary | undefined, isCovered: boolean): { bg: string; fg: string; sub: string } {
  if (unit?.status === 'wet') {
    return { bg: 'url(#wetHatch)', fg: '#7f1d1d', sub: 'WET / CLOSED' };
  }
  if (unit?.status === 'maintenance') {
    return { bg: 'url(#maintHatch)', fg: '#ffffff', sub: 'MAINTENANCE' };
  }
  if (booking) {
    if (booking.status === 'playing') {
      return { bg: isCovered ? '#b83b0e' : '#0e6e46', fg: '#ffffff', sub: 'PLAYING LIVE' };
    }
    if (booking.format_label === '11v11') {
      return { bg: '#111815', fg: '#dff0c8', sub: '11v11 BOOKED' };
    }
    if (booking.format_label === '7v7') {
      return { bg: '#1847b8', fg: '#ffffff', sub: '7v7 BOOKED' };
    }
    return { bg: isCovered ? '#fbeae3' : '#e5ecfc', fg: '#111815', sub: booking.status.replace('_', ' ').toUpperCase() };
  }
  return {
    bg: isCovered ? '#ffffff' : '#f0f8f3',
    fg: '#111815',
    sub: 'OPEN',
  };
}

export function TurfBlueprint({
  board,
  selectedHour,
  formatFilter,
  highlightedUnits = [],
  onSelectLayout,
  onSelectBooking,
}: TurfBlueprintProps) {
  const unitMap = new Map(board.units.map((u) => [u.code, u]));
  const locks = board.locks_by_hour[String(selectedHour)] ?? {};
  const bookingByCode = new Map(
    board.bookings.filter((b) => b.slot_hour === selectedHour).map((b) => [b.code, b])
  );
  const floodByCode = new Map(board.floodlights.map((f) => [f.code, f]));
  const layoutByCode = new Map(board.layouts.map((l) => [l.code, l]));

  const northLight = floodByCode.get('north');
  const southLight = floodByCode.get('south');
  const coveredLight = floodByCode.get('covered');

  const handleZoneKey = (e: React.KeyboardEvent, fn: () => void) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      fn();
    }
  };

  const renderAtomicUnit = (code: string) => {
    const rect = UNIT_RECTS[code];
    const unit = unitMap.get(code);
    const bookingCode = locks[code];
    const booking = bookingCode ? bookingByCode.get(bookingCode) : undefined;
    const layout = layoutByCode.get(code);
    const isCovered = code.startsWith('K');
    const style = getFill(unit, booking, isCovered);
    const highlighted = highlightedUnits.includes(code);
    const dim =
      (formatFilter === '5v5' && isCovered) ||
      (formatFilter === 'Court' && !isCovered) ||
      formatFilter === '7v7' ||
      formatFilter === '11v11';

    const onActivate = () => {
      if (booking && onSelectBooking) {
        onSelectBooking(booking);
      } else if (layout) {
        onSelectLayout(layout);
      }
    };

    const label = booking
      ? `${unit?.label ?? code}, booked by ${booking.team_name}, ${booking.format_label}, ${booking.status}`
      : `${unit?.label ?? code}, ${unit?.status ?? 'open'}, ${layout ? formatMoney(layout.price_amount, board.currency_symbol) : ''}`;

    return (
      <g
        key={code}
        className="blueprint-zone"
        role="button"
        tabIndex={dim ? -1 : 0}
        aria-label={label}
        opacity={dim ? 0.35 : 1}
        onClick={dim ? undefined : onActivate}
        onKeyDown={dim ? undefined : (e) => handleZoneKey(e, onActivate)}
      >
        <rect
          className="zone-bg"
          x={rect.x}
          y={rect.y}
          width={rect.w}
          height={rect.h}
          fill={style.bg}
          stroke={highlighted ? '#d97706' : '#111815'}
          strokeWidth={highlighted ? 5 : 2}
        />
        {/* Crisp interior chalk box markings */}
        {!isCovered && (
          <rect
            x={rect.x + 12}
            y={rect.y + 12}
            width={rect.w - 24}
            height={rect.h - 24}
            fill="none"
            stroke={style.fg}
            strokeOpacity={0.22}
            strokeWidth={1.5}
          />
        )}
        {isCovered && (
          <rect
            x={rect.x + 12}
            y={rect.y + 12}
            width={rect.w - 24}
            height={rect.h - 24}
            fill="none"
            stroke={style.fg}
            strokeOpacity={0.2}
            strokeWidth={1.5}
            strokeDasharray="6 4"
            pointerEvents="none"
          />
        )}
        <text
          x={rect.x + 16}
          y={rect.y + 34}
          fill={style.fg}
          fontFamily="Space Grotesk, sans-serif"
          fontSize="18"
          fontWeight="700"
        >
          {isCovered ? `Court ${code.slice(1)}` : `Pitch ${code}`}
        </text>
        <text
          x={rect.x + 16}
          y={rect.y + 56}
          fill={style.fg}
          fontFamily="IBM Plex Mono, monospace"
          fontSize="12"
          fontWeight="600"
          opacity={0.9}
        >
          {unit && !unit.net_reset_done && unit.status === 'open' ? `${style.sub} · NET RESET` : style.sub}
        </text>

        {booking ? (
          <>
            <text
              x={rect.x + 16}
              y={rect.y + 92}
              fill={style.fg}
              fontFamily="Space Grotesk, sans-serif"
              fontSize="15"
              fontWeight="700"
            >
              {booking.team_name.length > 20 ? `${booking.team_name.slice(0, 19)}…` : booking.team_name}
            </text>
            <text
              x={rect.x + 16}
              y={rect.y + 112}
              fill={style.fg}
              fontFamily="IBM Plex Mono, monospace"
              fontSize="11"
            >
              {booking.code} · {booking.format_label}
            </text>
          </>
        ) : (
          layout && (
            <text
              x={rect.x + 16}
              y={rect.y + rect.h - 22}
              fill={style.fg}
              fontFamily="IBM Plex Mono, monospace"
              fontSize="13"
              fontWeight="600"
            >
              {unit?.status === 'open'
                ? `${formatMoney(layout.price_amount, board.currency_symbol)} · Tap to book`
                : 'Unavailable'}
            </text>
          )
        )}
      </g>
    );
  };

  const renderOverlayLayout = (code: string, x: number, y: number, w: number, h: number) => {
    const layout = layoutByCode.get(code);
    if (!layout) return null;
    const blockingUnits = layout.units.filter((u) => locks[u] || unitMap.get(u)?.status !== 'open');
    const isBlocked = blockingUnits.length > 0;
    const fill = isBlocked ? 'rgba(185, 28, 28, 0.14)' : 'rgba(24, 71, 184, 0.16)';
    const stroke = isBlocked ? '#b91c1c' : code === 'F11' ? '#111815' : '#1847b8';

    return (
      <g
        key={code}
        className="blueprint-zone"
        role="button"
        tabIndex={0}
        aria-label={`${layout.label}, ${isBlocked ? `blocked on ${blockingUnits.join(', ')}` : 'open'}, ${formatMoney(layout.price_amount, board.currency_symbol)}`}
        onClick={() => onSelectLayout(layout)}
        onKeyDown={(e) => handleZoneKey(e, () => onSelectLayout(layout))}
      >
        <rect
          className="zone-bg"
          x={x + 3}
          y={y + 3}
          width={w - 6}
          height={h - 6}
          fill={fill}
          stroke={stroke}
          strokeWidth={4}
          strokeDasharray={isBlocked ? '10 6' : undefined}
        />
        <rect x={x + w / 2 - 120} y={y + h / 2 - 30} width={240} height={60} fill="#ffffff" stroke={stroke} strokeWidth={2.5} />
        <text
          x={x + w / 2}
          y={y + h / 2 - 5}
          textAnchor="middle"
          fill="#111815"
          fontFamily="Space Grotesk, sans-serif"
          fontSize="16"
          fontWeight="700"
        >
          {layout.short_label}
        </text>
        <text
          x={x + w / 2}
          y={y + h / 2 + 16}
          textAnchor="middle"
          fill={isBlocked ? '#b91c1c' : '#0e6e46'}
          fontFamily="IBM Plex Mono, monospace"
          fontSize="11"
          fontWeight="600"
        >
          {isBlocked
            ? `BLOCKED (${blockingUnits.join(', ')})`
            : `${formatMoney(layout.price_amount, board.currency_symbol)} · OPEN`}
        </text>
      </g>
    );
  };

  return (
    <div className="blueprint-wrap">
      <svg
        className="blueprint-svg"
        viewBox="0 0 740 388"
        role="img"
        aria-label="Interactive turf and covered courts layout map"
      >
        <defs>
          <pattern id="wetHatch" width="12" height="12" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="12" height="12" fill="#fee2e2" />
            <line x1="0" y1="0" x2="0" y2="12" stroke="#b91c1c" strokeWidth="2.5" strokeOpacity="0.28" />
          </pattern>
          <pattern id="maintHatch" width="12" height="12" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
            <rect width="12" height="12" fill="#1f2937" />
            <line x1="0" y1="0" x2="0" y2="12" stroke="#f59e0b" strokeWidth="3" strokeOpacity="0.55" />
          </pattern>
        </defs>

        {/* Top header labels + floodlights */}
        <text x="24" y="24" fill="#111815" fontFamily="IBM Plex Mono, monospace" fontSize="11" fontWeight="600">
          OUTDOOR GRASS TURF (A–D)
        </text>
        <rect
          x="308"
          y="10"
          width="156"
          height="22"
          fill={northLight?.is_on ? '#fef3c7' : '#f4f6f4'}
          stroke={northLight?.is_on ? '#92400e' : '#cfd8d2'}
          strokeWidth="1.5"
        />
        <text x="386" y="25" textAnchor="middle" fill={northLight?.is_on ? '#92400e' : '#42524a'} fontFamily="IBM Plex Mono, monospace" fontSize="10" fontWeight="600">
          NORTH LIGHTS · {northLight?.is_on ? 'ON' : 'OFF'}
        </text>

        <text x="516" y="24" fill="#b83b0e" fontFamily="IBM Plex Mono, monospace" fontSize="11" fontWeight="600">
          COVERED (RAIN-SAFE)
        </text>

        {/* Atomic Units */}
        {['A', 'B', 'C', 'D', 'K1', 'K2'].map(renderAtomicUnit)}

        {/* Center circle & divider-net chalk lines */}
        <circle cx="244" cy="196" r="32" fill="none" stroke="#111815" strokeWidth="1.5" strokeOpacity="0.3" pointerEvents="none" />
        <line x1="244" y1="46" x2="244" y2="346" stroke="#111815" strokeWidth="2" strokeDasharray="6 5" pointerEvents="none" />
        <line x1="24" y1="196" x2="464" y2="196" stroke="#111815" strokeWidth="2" strokeDasharray="6 5" pointerEvents="none" />

        {/* Merged format overlays */}
        {formatFilter === '7v7' && (
          <>
            {renderOverlayLayout('N7', 24, 46, 440, 150)}
            {renderOverlayLayout('S7', 24, 196, 440, 150)}
          </>
        )}
        {formatFilter === '11v11' && renderOverlayLayout('F11', 24, 46, 440, 300)}

        {/* Bottom floodlight labels */}
        <rect
          x="24"
          y="356"
          width="156"
          height="22"
          fill={southLight?.is_on ? '#fef3c7' : '#f4f6f4'}
          stroke={southLight?.is_on ? '#92400e' : '#cfd8d2'}
          strokeWidth="1.5"
        />
        <text x="102" y="371" textAnchor="middle" fill={southLight?.is_on ? '#92400e' : '#42524a'} fontFamily="IBM Plex Mono, monospace" fontSize="10" fontWeight="600">
          SOUTH LIGHTS · {southLight?.is_on ? 'ON' : 'OFF'}
        </text>
        <text x="244" y="371" fill="#42524a" fontFamily="IBM Plex Mono, monospace" fontSize="11">
          A–D: pull-out divider nets
        </text>
        <rect
          x="516"
          y="356"
          width="200"
          height="22"
          fill={coveredLight?.is_on ? '#fef3c7' : '#f4f6f4'}
          stroke={coveredLight?.is_on ? '#92400e' : '#cfd8d2'}
          strokeWidth="1.5"
        />
        <text x="616" y="371" textAnchor="middle" fill={coveredLight?.is_on ? '#92400e' : '#42524a'} fontFamily="IBM Plex Mono, monospace" fontSize="10" fontWeight="600">
          COURT LIGHTS · {coveredLight?.is_on ? 'ON' : 'OFF'}
        </text>
      </svg>

      <div className="legend">
        <span className="legend-item"><span className="swatch" style={{ background: '#f0f8f3' }} />Open</span>
        <span className="legend-item"><span className="swatch" style={{ background: '#e5ecfc' }} />5v5 Booked</span>
        <span className="legend-item"><span className="swatch" style={{ background: '#1847b8' }} />7v7 Half</span>
        <span className="legend-item"><span className="swatch" style={{ background: '#111815' }} />Full 11v11</span>
        <span className="legend-item"><span className="swatch" style={{ background: '#0e6e46' }} />Playing Live</span>
        <span className="legend-item"><span className="swatch" style={{ background: '#fee2e2', borderColor: '#b91c1c' }} />Wet / Closed</span>
      </div>
    </div>
  );
}
