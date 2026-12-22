import React, { useEffect, useState } from 'react';
import { ApiError, apiFetch, apiUrl, formatMoney } from '../api';
import type { SummaryPayload } from '../types';

interface SummaryPageProps {
  selectedDate: string;
  onDateChange: (d: string) => void;
  liveTick: number;
}

export function SummaryPage({ selectedDate, onDateChange, liveTick }: SummaryPageProps) {
  const [summary, setSummary] = useState<SummaryPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState('');

  useEffect(() => {
    let active = true;
    setLoading(true);
    apiFetch<SummaryPayload>(`/api/staff/summary?date=${encodeURIComponent(selectedDate)}`)
      .then((res) => {
        if (active) {
          setSummary(res);
          setErrorMsg('');
        }
      })
      .catch((err) => {
        if (active) setErrorMsg(err instanceof ApiError ? err.message : 'Failed to load summary.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedDate, liveTick]);

  if (loading) {
    return <div className="page"><div className="state-box">Crunching matchday summary…</div></div>;
  }

  if (errorMsg || !summary) {
    return <div className="page"><div className="banner-error">{errorMsg || 'No summary available.'}</div></div>;
  }

  const maxUsage = Math.max(...summary.hourly_usage.map((h) => h.units_booked), 1);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <div className="mono muted" style={{ fontSize: '0.78rem' }}>POST-DAY REPORT</div>
          <h1 className="page-title">TurfSplit Day Summary</h1>
          <p className="page-subtitle">
            Compare revenue per quadrant-hour across 5v5, 7v7, and 11v11 splits, plus no-show recovery and floodlight usage.
          </p>
        </div>
        <div className="row">
          <input type="date" value={selectedDate} onChange={(e) => onDateChange(e.target.value)} aria-label="Summary date" />
          <a className="btn btn-cobalt" href={apiUrl(`/api/staff/summary.csv?date=${encodeURIComponent(selectedDate)}`)}>
            Export CSV
          </a>
        </div>
      </div>

      <div className="metrics-strip">
        <div className="metric-cell">
          <div className="metric-label">Gross Revenue</div>
          <div className="metric-value">{formatMoney(summary.revenue_total, summary.currency_symbol)}</div>
          <div className="metric-sub">{summary.active_or_completed} billable bookings</div>
        </div>
        <div className="metric-cell">
          <div className="metric-label">Utilization</div>
          <div className="metric-value">{summary.utilization_pct}%</div>
          <div className="metric-sub">{summary.unit_hours_booked} / {summary.unit_hours_available} pitch-hours</div>
        </div>
        <div className="metric-cell">
          <div className="metric-label">Best Turf Split</div>
          <div className="metric-value">{summary.best_split_format ?? '—'}</div>
          <div className="metric-sub">Highest revenue / quadrant-hour</div>
        </div>
        <div className="metric-cell">
          <div className="metric-label">Floodlights Used</div>
          <div className="metric-value">{summary.floodlight_hours}h</div>
          <div className="metric-sub">{summary.open_incidents} open incident{summary.open_incidents === 1 ? '' : 's'}</div>
        </div>
      </div>

      <div className="split-layout">
        <section className="section-block">
          <h2 className="section-heading">Hourly pitch demand ({summary.peak_hour ? `Peak: ${summary.peak_hour.label}` : 'Quiet'})</h2>
          <div className="bar-chart" role="img" aria-label="Bar chart of booked units per hour">
            {summary.hourly_usage.map((item) => {
              const heightPct = item.units_booked > 0 ? Math.round((item.units_booked / maxUsage) * 100) : 0;
              const isPeak = summary.peak_hour && item.slot_hour === summary.peak_hour.slot_hour;
              return (
                <div key={item.slot_hour} className="bar-col" title={`${item.label}: ${item.units_booked}/${item.capacity} units`}>
                  <div className="bar-count">{item.units_booked > 0 ? item.units_booked : ''}</div>
                  <div className="bar-track">
                    <div
                      className={`bar-fill ${isPeak ? 'peak' : ''}`}
                      style={{ height: item.units_booked > 0 ? `${Math.max(heightPct, 8)}%` : '2px' }}
                    />
                  </div>
                  <div className="bar-label">{String(item.slot_hour).padStart(2, '0')}</div>
                </div>
              );
            })}
          </div>
        </section>

        <section className="section-block">
          <h2 className="section-heading">Standby & no-show recovery</h2>
          <div className="panel-surface stack" style={{ gap: 8 }}>
            <div className="row-between">
              <span>No-show / released</span>
              <strong className="mono">{summary.status_counts.no_show + summary.status_counts.released}</strong>
            </div>
            <div className="row-between">
              <span>Offers opened to standby</span>
              <strong className="mono">{summary.standby_offers_total}</strong>
            </div>
            <div className="row-between">
              <span>Recovered by walk-ins</span>
              <strong className="mono">{summary.standby_offers_claimed} ({summary.standby_recovery_pct}%)</strong>
            </div>
            <div className="row-between">
              <span>Closed units right now</span>
              <strong className="mono">{summary.closed_units_now.length ? summary.closed_units_now.join(', ') : 'None'}</strong>
            </div>
          </div>
        </section>
      </div>

      <section className="section-block" style={{ marginTop: 24 }}>
        <h2 className="section-heading">Revenue efficiency by pitch format</h2>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Format</th>
                <th>Bookings</th>
                <th>Quadrant-Hours</th>
                <th>Revenue</th>
                <th>Rev / Quadrant-Hr</th>
              </tr>
            </thead>
            <tbody>
              {summary.by_format.map((row) => (
                <tr key={row.format_label}>
                  <td><strong>{row.format_label}</strong></td>
                  <td className="mono">{row.bookings}</td>
                  <td className="mono">{row.unit_hours}</td>
                  <td className="mono">{formatMoney(row.revenue, summary.currency_symbol)}</td>
                  <td className="mono">
                    <strong>{formatMoney(row.revenue_per_unit_hour, summary.currency_symbol)}</strong>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
