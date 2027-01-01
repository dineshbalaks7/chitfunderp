export interface AuthUser {
  id: string;
  organization_id: string;
  organization_name: string;
  organization_code: string;
  full_name: string;
  email: string;
  phone?: string | null;
  role: 'admin' | 'agent';
  is_active: boolean;
  last_login_at?: string | null;
}

export interface StoreInfo {
  id: number;
  name: string;
  aliases: string[];
}

export interface ErpStoreMembershipMeta {
  id: string;
  plan_id: string;
  plan_name: string;
  member_label: string;
  installment_amount: string;
  is_default: boolean;
}

export interface ErpStoreVoiceMeta {
  id: number;
  store_uuid: string;
  store_code: string;
  section?: string | null;
  name: string;
  aliases: string[];
  memberships: ErpStoreMembershipMeta[];
  requires_allocation: boolean;
}

export interface ErpStore {
  id: string;
  store_code: string;
  name: string;
  section?: string | null;
  owner_name?: string | null;
  mobile_number?: string | null;
  address?: string | null;
  collection_frequency: string;
  is_active: boolean;
  aliases: string[];
  assigned_agents: Array<{ agent_id: string; agent_name: string }>;
  membership_count: number;
  daily_amount?: string | null;
  chit_value?: string | null;
  has_withdrawn?: boolean | null;
  ongoing_installment?: number | null;
  total_installments?: number | null;
  active_plan_names?: string[];
  expected_amount: string;
  collected_amount: string;
  outstanding_balance: string;
}

export interface ChitPlan {
  id: string;
  name: string;
  chit_value: string;
  installment_amount: string;
  non_prized_monthly_due: string;
  prized_monthly_due: string;
  maturity_payout_amount: string;
  early_withdrawal_total_payable: string;
  interest_rate: string;
  collection_frequency: string;
  duration_count: number;
  start_date: string;
  end_date: string;
  is_active: boolean;
  member_count: number;
  expected_amount: string;
  collected_amount: string;
  remaining_amount: string;
}

export interface ChitMembership {
  id: string;
  plan_id: string;
  plan_name: string;
  store_id: string;
  store_name: string;
  store_section?: string | null;
  member_label: string;
  status: string;
  has_withdrawn: boolean;
  withdrawn_date?: string | null;
  monthly_target: string;
  paid_this_month: string;
  remaining_this_month: string;
  month_status: 'fulfilled' | 'partial' | 'pending';
  is_default_for_store: boolean;
  installment_amount: string;
  expected_amount: string;
  collected_amount: string;
  remaining_amount: string;
  joined_at: string;
}

export interface CollectionRecord {
  id: string;
  store_id: string;
  store_name: string;
  store_code: string;
  store_section?: string | null;
  membership_id?: string | null;
  plan_name?: string | null;
  agent_id: string;
  agent_name: string;
  client_transaction_id: string;
  amount: string;
  payment_method: string;
  source: string;
  collection_date: string;
  remarks?: string | null;
  status: 'confirmed' | 'reversed';
  created_at: string;
}

export type TransactionStatus = 'provisional' | 'finalized' | 'edited';

export interface CollectionEntry {
  id: string;
  store_id: number;
  store_name: string;
  matched_alias: string;
  amount: number;
  section?: string | null;
  raw_text: string;
  utterance_idx: number;
  token_start: number;
  token_end: number;
  status: TransactionStatus;
  confidence: string;
  created_at: string;
  updated_at: string;
  detection_latency_ms?: number | null;
}

export interface UnknownCandidate {
  store_id: number;
  store_name: string;
  section?: string | null;
  store_code?: string | null;
}

export interface UnknownEntry {
  id: string;
  spoken_name: string;
  amount: number | null;
  section?: string | null;
  raw_text: string;
  reason: string;
  utterance_idx: number;
  token_start: number;
  token_end: number;
  candidates?: UnknownCandidate[];
  status: 'needs_review' | 'resolved' | 'dismissed';
  created_at: string;
}

export interface SessionSummary {
  session_id: string;
  confirmed: boolean;
  confirmed_at: string | null;
  total_amount: number;
  transaction_count: number;
  provisional_count: number;
  unknown_count: number;
  persisted: boolean;
  note: string;
}

export interface PerformanceMetrics {
  chunks_received: number;
  bytes_received: number;
  transcript_events: number;
  final_transcript_events: number;
  avg_parse_latency_ms: number;
  max_parse_latency_ms: number;
  avg_transcript_latency_ms: number | null;
  last_transcript_latency_ms: number | null;
  avg_detection_latency_ms: number | null;
  entries_detected: number;
  unknowns_detected: number;
}

export type ConnectionState = 'connecting' | 'connected' | 'reconnecting' | 'disconnected';
export type SarvamStatusState =
  | 'idle'
  | 'connecting'
  | 'connected'
  | 'ready'
  | 'unconfigured'
  | 'disconnected'
  | 'error';
