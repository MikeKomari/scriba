// Shapes from api/openapi.yaml. Money is a decimal string; never parse it to a float for maths.
export type Money = string;
export type Status =
  | "processing"
  | "auto_approved"
  | "in_review"
  | "failed"
  | "approved"
  | "rejected"
  | "exported";
export type Level = "high" | "medium" | "low";

export interface Reason {
  code: string;
  subject: string;
  message: string;
}

export interface DocumentSummary {
  id: string;
  filename: string;
  media_type: string;
  page_count: number;
  status: Status;
  review_reasons: Reason[];
  vendor_name: string | null;
  invoice_number: string | null;
  total: Money | null;
  currency: string | null;
  created_at: string;
  approved_at: string | null;
  version: number;
}

export interface LineItem {
  description: string | null;
  quantity: string | null;
  unit_price: Money | null;
  amount: Money | null;
}

export interface Invoice {
  schema_version: 1;
  vendor: { name: string | null; npwp: string | null; address: string | null };
  buyer_name: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  due_date: string | null;
  currency: string | null;
  line_items: LineItem[];
  subtotal: Money | null;
  discount: Money | null;
  tax: { rate: string | null; base: Money | null; amount: Money | null };
  other_charges: Money | null;
  total: Money | null;
  payment: { bank_name: string | null; account_number: string | null };
  null_reasons: Record<string, string>;
}

export interface Check {
  rule: string;
  status: "pass" | "fail" | "skipped";
  fields: string[];
  message: string;
}

export interface FieldConfidence {
  level: Level;
  signals: string[];
  explanation: string;
}

export interface Word {
  page: number;
  text: string;
  box: [number, number, number, number];
}

export interface TraceStep {
  seq: number;
  kind: string;
  name: string;
  input: unknown;
  output: unknown;
  error: string | null;
  latency_ms: number;
  model: string | null;
  tokens_in: number;
  tokens_out: number;
  cost_usd: Money | null;
}

export interface DocumentDetail extends DocumentSummary {
  extraction: {
    version: number;
    extractor: "agent" | "baseline" | "human";
    invoice: Invoice;
    checks: Check[];
    confidence: Record<string, FieldConfidence>;
    revision_rounds: number;
    created_at: string;
  } | null;
  words: Word[];
  trace: TraceStep[];
  reviews: {
    action: string;
    override_reason: string | null;
    reviewed_at: string;
    seconds_spent: number;
    corrected_fields: string[];
  }[];
}

export interface Stats {
  from: string;
  to: string;
  uploaded: number;
  by_status: Partial<Record<Status, number>>;
  straight_through_rate: number | null;
  review_queue_size: number;
  oldest_in_queue_hours: number | null;
  mean_review_seconds: number | null;
  model_cost_usd: Money;
  corrections_by_field: Record<string, number>;
  failed_jobs: number;
  pending_deliveries: number;
  dead_deliveries: number;
}

export interface SystemInfo {
  model_available: boolean;
  model_name: string;
  demo_mode: boolean;
  upload_cap_per_day: number;
  cost_cap_usd_per_day: Money;
  uploads_today: number;
  cost_today_usd: Money;
  webhook_configured: boolean;
  catena_enabled: boolean;
  max_upload_mb: number;
  max_pages: number;
}

export interface Delivery {
  event_id: string;
  document_id: string;
  target: "webhook" | "catena";
  attempt: number;
  status_code: number | null;
  error: string | null;
  at: string;
  state: "pending" | "delivered" | "dead";
}

export interface Vendor {
  name: string;
  npwp: string | null;
  bank_name: string | null;
  account_number: string | null;
}
