export const API_BASE = (import.meta.env.VITE_API_URL ?? '').trim().replace(/\/+$/, '');

export function apiUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) return path;
  return `${API_BASE}${path}`;
}

export interface ApiConflictSuggestion {
  code: string;
  label: string;
  format_label: string;
  price_amount: number;
}

export class ApiError extends Error {
  status: number;
  reason?: string;
  suggestions?: ApiConflictSuggestion[];

  constructor(status: number, message: string, reason?: string, suggestions?: ApiConflictSuggestion[]) {
    super(message);
    this.status = status;
    this.reason = reason;
    this.suggestions = suggestions;
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(apiUrl(path), {
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }

  if (!res.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    if (typeof detail === 'string') {
      throw new ApiError(res.status, detail);
    }
    if (detail && typeof detail === 'object') {
      const d = detail as { message?: string; reason?: string; suggestions?: ApiConflictSuggestion[] };
      throw new ApiError(res.status, d.message ?? `Request failed (${res.status})`, d.reason, d.suggestions);
    }
    throw new ApiError(res.status, `Request failed (${res.status})`);
  }

  return data as T;
}

export function todayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function formatMoney(amount: number, symbol = '₹'): string {
  return `${symbol}${amount.toLocaleString('en-IN')}`;
}

export function formatHour(hour: number): string {
  return `${String(hour).padStart(2, '0')}:00`;
}

export function formatSlotRange(hour: number): string {
  return `${String(hour).padStart(2, '0')}:00–${String(hour).padStart(2, '0')}:50`;
}
