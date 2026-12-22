export type UnitStatus = 'open' | 'wet' | 'maintenance';
export type BookingStatus =
  | 'confirmed'
  | 'checked_in'
  | 'playing'
  | 'completed'
  | 'no_show'
  | 'released'
  | 'cancelled';

export interface PitchUnit {
  code: string;
  label: string;
  group_name: 'turf' | 'covered';
  floodlight_bank: string;
  status: UnitStatus;
  status_note: string;
  net_reset_done: boolean;
  updated_at: string | null;
}

export interface FloodlightBank {
  code: string;
  label: string;
  is_on: boolean;
  total_minutes_today: number;
  turned_on_at: string | null;
}

export interface LayoutSpec {
  code: string;
  label: string;
  short_label: string;
  format_label: '5v5' | '7v7' | '11v11' | 'Court';
  units: string[];
  price_amount: number;
  capacity_players: number;
  group_name: 'turf' | 'covered';
}

export interface BookingSummary {
  id?: number;
  code: string;
  booking_date?: string;
  slot_hour: number;
  slot_label?: string;
  layout_code: string;
  layout_label?: string;
  format_label: string;
  units: string[];
  team_name: string;
  captain_name?: string;
  captain_phone?: string;
  notes?: string;
  price_amount?: number;
  status: BookingStatus;
  source?: string;
  unit_issues?: string[];
  lights_on?: boolean;
  extensions?: {
    id: number;
    requested_slot_hour: number;
    requested_slot_label: string;
    status: string;
    reason: string;
  }[];
  can_request_extension?: boolean;
}

export interface StandbyOffer {
  id: number;
  booking_date: string;
  slot_hour: number;
  slot_label: string;
  layout_code: string;
  layout_label: string;
  format_label: string;
  price_amount: number;
  status: string;
  expires_at: string;
}

export interface StandbyEntryPublic {
  id: number;
  slot_hour: number;
  slot_label: string;
  layout_code: string;
  layout_label: string;
  team_name: string;
  position: number;
  captain_name?: string;
  captain_phone?: string;
}

export interface ExtensionRequestItem {
  id: number;
  booking_id: number;
  booking_code: string;
  team_name: string;
  layout_code: string;
  layout_label: string;
  current_slot_hour: number;
  requested_slot_hour: number;
  requested_slot_label: string;
  status: string;
  reason: string;
}

export interface FieldIncident {
  id: number;
  unit_code: string | null;
  category: string;
  note: string;
  resolved: boolean;
  created_at: string;
}

export interface AuditEvent {
  id: number;
  event_type: string;
  actor_role: string;
  actor_label: string;
  summary: string;
  created_at: string;
}

export interface BoardPayload {
  venue_name: string;
  currency_symbol: string;
  date: string;
  open_hour: number;
  close_hour: number;
  demo_mode: boolean;
  units: PitchUnit[];
  floodlights: FloodlightBank[];
  layouts: LayoutSpec[];
  locks_by_hour: Record<string, Record<string, string>>;
  bookings: BookingSummary[];
  standby_offers: StandbyOffer[];
  standby_counts: Record<string, number>;
  outdoor_closed: boolean;
  extension_requests?: ExtensionRequestItem[];
  incidents?: FieldIncident[];
  standby_entries?: StandbyEntryPublic[];
  audit_events?: AuditEvent[];
}

export interface StaffUser {
  id: number;
  email: string;
  name: string;
  role: 'manager' | 'groundsman';
  is_active: boolean;
}

export interface SummaryPayload {
  date: string;
  currency_symbol: string;
  total_bookings: number;
  active_or_completed: number;
  revenue_total: number;
  utilization_pct: number;
  unit_hours_booked: number;
  unit_hours_available: number;
  status_counts: Record<string, number>;
  by_format: {
    format_label: string;
    bookings: number;
    revenue: number;
    unit_hours: number;
    revenue_per_unit_hour: number;
  }[];
  best_split_format: string | null;
  peak_hour: { slot_hour: number; label: string; units_booked: number; capacity: number } | null;
  hourly_usage: { slot_hour: number; label: string; units_booked: number; capacity: number }[];
  standby_offers_total: number;
  standby_offers_claimed: number;
  standby_recovery_pct: number;
  floodlight_hours: number;
  closed_units_now: string[];
  open_incidents: number;
}
