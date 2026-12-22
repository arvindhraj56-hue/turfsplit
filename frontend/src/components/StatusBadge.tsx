import React from 'react';

const LABELS: Record<string, string> = {
  confirmed: 'Confirmed',
  checked_in: 'Checked In',
  playing: 'Playing Live',
  completed: 'Completed',
  no_show: 'No-Show',
  released: 'Released',
  cancelled: 'Cancelled',
  open: 'Open',
  wet: 'Wet / Closed',
  maintenance: 'Maintenance',
};

export function StatusBadge({ status }: { status: string }) {
  return <span className={`badge badge-${status}`}>{LABELS[status] ?? status}</span>;
}
