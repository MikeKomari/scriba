// Display helpers. Pure, no float maths on money.
import type { Status } from "./types.ts";

/** "1234567.5" -> "1,234,567.5". Works on the decimal string, so no precision is lost. */
export function money(value: string | null | undefined, currency?: string | null): string {
  if (value === null || value === undefined || value === "") return "—";
  const m = /^(-?)(\d+)(\.\d+)?$/.exec(value.trim());
  if (!m) return value;
  const grouped = m[2].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${currency ? currency + " " : ""}${m[1]}${grouped}${m[3] ?? ""}`;
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().slice(0, 16).replace("T", " ") + " UTC";
}

export const STATUS_LABEL: Record<Status, string> = {
  processing: "Processing",
  auto_approved: "Auto-approved",
  in_review: "In review",
  failed: "Failed",
  approved: "Approved",
  rejected: "Rejected",
  exported: "Exported",
};

export const FIELD_LABEL: Record<string, string> = {
  "vendor.name": "Vendor",
  "vendor.npwp": "Vendor NPWP",
  "vendor.address": "Vendor address",
  buyer_name: "Buyer",
  invoice_number: "Invoice number",
  invoice_date: "Invoice date",
  due_date: "Due date",
  currency: "Currency",
  subtotal: "Subtotal",
  discount: "Discount",
  "tax.rate": "Tax rate (%)",
  "tax.base": "Tax base (DPP)",
  "tax.amount": "Tax amount",
  other_charges: "Other charges",
  total: "Total",
  "payment.bank_name": "Bank",
  "payment.account_number": "Account number",
};

export const FIELDS = Object.keys(FIELD_LABEL);

export const AMOUNT_FIELDS = new Set([
  "subtotal",
  "discount",
  "tax.base",
  "tax.amount",
  "other_charges",
  "total",
]);
