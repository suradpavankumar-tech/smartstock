export type Role = "OWNER" | "MANAGER" | "CASHIER";

export type PaymentMethod = "CASH" | "UPI" | "CARD" | "CREDIT" | "SPLIT";
export type TaxMode = "REGULAR_GST" | "COMPOSITION_SCHEME" | "NON_GST_RETAIL";

export type InvoiceStatus = "COMPLETED" | "CANCELLED" | "REFUNDED";

export type POStatus = "DRAFT" | "ORDERED" | "PARTIALLY_RECEIVED" | "COMPLETED" | "CANCELLED";

export interface User {
  id: number;
  email: string;
  full_name: string;
  phone?: string;
  is_active: boolean;
  is_superuser: boolean;
}

export interface BusinessSummary {
  id: number;
  name: string;
  role: Role;
  city: string;
  district: string;
  gstin?: string;
}

export interface StaffMember {
  id: number;
  user_id: number;
  full_name: string;
  email: string;
  phone?: string | null;
  role: Role;
  is_active: boolean;
  created_at: string;
}

export interface StaffInvitation {
  id: number;
  business_id: number;
  email: string;
  full_name: string;
  phone?: string | null;
  role: Role;
  status: string;
  expires_at: string;
  created_at: string;
  invite_token?: string | null;
  invite_url?: string | null;
  message?: string | null;
}

export interface InvitationPreview {
  business_name: string;
  role: Role;
  masked_email: string;
  full_name: string;
  status: string;
  expires_at: string;
}

export interface Business {
  id: number;
  name: string;
  legal_name?: string;
  gstin?: string;
  phone?: string;
  email?: string;
  address_line?: string;
  city: string;
  district: string;
  state: string;
  pincode: string;
  currency: string;
  timezone: string;
  locale: string;
  tax_mode: TaxMode;
  upi_vpa?: string;
  is_active: boolean;
  created_at: string;
}

export interface Category {
  id: number;
  business_id: number;
  name: string;
  section_name: string;
  description?: string;
  is_archived: boolean;
  created_at: string;
  product_count?: number;
}

export interface Product {
  id: number;
  business_id: number;
  name: string;
  description?: string;
  sku?: string;
  barcode?: string;
  category_id?: number;
  category_name?: string;
  section_name?: string;
  supplier_id?: number;
  supplier_name?: string;
  unit: string;
  purchase_cost: number;
  selling_price: number;
  tax_rate_percent: number;
  current_stock: number;
  reorder_threshold: number;
  min_order_qty: number;
  is_archived: boolean;
  is_low_stock?: boolean;
  created_at: string;
  updated_at?: string;
}

export interface ProductBatch {
  id: number;
  batch_number: string;
  quantity: number;
  purchase_cost: number;
  expiry_date?: string;
  received_date: string;
  is_active: boolean;
  product_id?: number;
  product_name?: string;
  days_until_expiry?: number;
}

export interface StockMovement {
  id: number;
  business_id: number;
  product_id: number;
  product_name?: string;
  movement_type: string;
  quantity: number;
  balance_after: number;
  unit_cost: number;
  total_cost: number;
  reference_type?: string;
  reference_id?: string;
  reason?: string;
  notes?: string;
  created_by_user_id?: number;
  created_by_name?: string;
  created_at: string;
}

export interface InvoiceItem {
  id?: number;
  product_id: number;
  product_name: string;
  unit: string;
  quantity: number;
  unit_price: number;
  unit_cost: number;
  discount_amount: number;
  tax_rate_percent: number;
  tax_amount: number;
  total_amount: number;
}

export interface Invoice {
  id: number;
  business_id: number;
  invoice_number: string;
  customer_id?: number;
  customer_name?: string;
  customer_phone?: string;
  created_by_user_id?: number;
  created_by_name?: string;
  subtotal: number;
  discount_amount: number;
  tax_amount: number;
  cgst_amount: number;
  sgst_amount: number;
  igst_amount: number;
  total_amount: number;
  total_cost: number;
  paid_amount?: number;
  credit_amount?: number;
  promo_code?: string;
  promo_discount_amount?: number;
  loyalty_points_earned?: number;
  loyalty_points_redeemed?: number;
  loyalty_discount_amount?: number;
  payment_method: PaymentMethod;
  payment_status: string;
  status: InvoiceStatus;
  notes?: string;
  created_at: string;
  items: InvoiceItem[];
}

export interface SalesReturnItemPayload {
  product_id: number;
  quantity: number;
  restock_inventory: "YES" | "NO";
}

export interface SalesReturnCreateRequest {
  invoice_id: number;
  reason: string;
  notes?: string;
  idempotency_key?: string;
  items: SalesReturnItemPayload[];
}

export interface SalesReturn {
  id: number;
  business_id: number;
  invoice_id: number;
  return_number: string;
  idempotency_key?: string | null;
  refund_amount: number;
  reason: string;
  notes?: string | null;
  created_at: string;
}

export interface Supplier {
  id: number;
  business_id: number;
  name: string;
  contact_person?: string;
  phone?: string;
  email?: string;
  gstin?: string;
  address?: string;
  lead_time_days: number;
  payment_terms_days: number;
  is_active: string;
  created_at: string;
  order_count?: number;
  fulfillment_rate_percent?: number;
}

export interface POItem {
  id: number;
  product_id: number;
  product_name?: string;
  unit?: string;
  quantity_ordered: number;
  quantity_received: number;
  remaining_quantity?: number;
  unit_cost: number;
  tax_rate_percent: number;
  total_cost: number;
}

export interface POReceiptItem {
  id: number;
  purchase_order_item_id: number;
  product_id: number;
  batch_id?: number;
  quantity_received: number;
  unit_cost: number;
  batch_number?: string;
  expiry_date?: string;
  created_at: string;
}

export interface POReceipt {
  id: number;
  purchase_order_id: number;
  receipt_number: string;
  received_date?: string;
  notes?: string;
  idempotency_key?: string;
  created_at: string;
  items: POReceiptItem[];
}

export interface PurchaseOrder {
  id: number;
  business_id: number;
  supplier_id: number;
  supplier_name?: string;
  supplier_phone?: string;
  supplier_email?: string;
  po_number: string;
  status: POStatus;
  order_date: string;
  expected_delivery_date?: string;
  received_date?: string;
  subtotal: number;
  tax_amount: number;
  total_amount: number;
  notes?: string;
  created_at: string;
  items: POItem[];
  receipts?: POReceipt[];
}

export interface Customer {
  id: number;
  business_id: number;
  name: string;
  phone?: string;
  email?: string;
  address?: string;
  gstin?: string;
  outstanding_balance: number;
  loyalty_points?: number;
  created_at: string;
}

export interface CustomerPaymentAllocation {
  id: number;
  payment_id: number;
  invoice_id: number;
  invoice_number?: string;
  allocated_amount: number;
  created_at: string;
}

export interface CustomerPayment {
  id: number;
  business_id: number;
  customer_id: number;
  amount: number;
  payment_method: string;
  reference_note?: string;
  idempotency_key?: string;
  unallocated_legacy_applied: number;
  is_reversed: boolean;
  reversed_at?: string;
  reversed_reason?: string;
  created_by_user_id?: number;
  created_at: string;
  allocations: CustomerPaymentAllocation[];
}

export interface Expense {
  id: number;
  business_id: number;
  category: string;
  title: string;
  amount: number;
  payment_method: string;
  expense_date: string;
  notes?: string;
  created_by_name?: string;
  created_at: string;
}

export interface CashShift {
  id: number;
  business_id: number;
  user_id: number;
  opening_float: number;
  cash_sales: number;
  cash_khata_collections?: number;
  cash_expenses: number;
  cash_refunds: number;
  expected_cash: number;
  counted_cash?: number;
  variance?: number;
  status: "OPEN" | "CLOSED";
  opened_at: string;
  closed_at?: string;
}

export interface FinancialSummary {
  start_date: string;
  end_date: string;
  gross_sales: number;
  discounts: number;
  returns: number;
  net_sales: number;
  cost_of_goods_sold: number;
  gross_profit: number;
  gross_margin_percent: number;
  operating_expenses: number;
  operating_profit: number;
  total_invoices_count: number;
  average_order_value: number;
  inventory_valuation: number;
  total_stock_units: number;
  low_stock_products_count: number;
}

export interface DailySalesPoint {
  date: string;
  sales: number;
  cost: number;
  profit: number;
  invoices: number;
}

export interface ProductPerformancePoint {
  product_id: number;
  product_name: string;
  category_name?: string;
  units_sold: number;
  revenue: number;
  cost: number;
  gross_profit: number;
  margin_percent: number;
}

export interface CategoryPerformancePoint {
  category_id?: number;
  category_name: string;
  units_sold: number;
  revenue: number;
  revenue_percentage: number;
}

export interface StockAgeingCohort {
  cohort_name: string;
  product_count: number;
  total_units: number;
  total_tied_up_capital: number;
}

export interface StockAgeingProduct {
  product_id: number;
  product_name: string;
  current_stock: number;
  unit_cost: number;
  inventory_value: number;
  days_since_last_sale: number;
  status: string;
}

export interface StockAgeingReport {
  cohorts: StockAgeingCohort[];
  slow_and_dead_products: StockAgeingProduct[];
  total_dead_stock_value: number;
}

export interface ForecastDailyPoint {
  day_offset: number;
  date: string;
  day_name: string;
  projected_demand: number;
  lower_bound: number;
  upper_bound: number;
  is_weekend?: boolean;
  event_tag?: string | null;
}

export type ForecastActionStatus =
  | "ORDER_TODAY"
  | "ORDER_SOON"
  | "HEALTHY"
  | "EXPIRY_RISK"
  | "NO_DATA";

export type ForecastDemandPattern =
  | "DAILY_STAPLE"
  | "ERRATIC"
  | "OCCASIONAL"
  | "LUMPY"
  | "NEW";

export interface ProductForecastReport {
  product_id: number;
  product_name: string;
  sku?: string;
  category_name?: string;
  unit: string;
  current_stock: number;
  incoming_po_stock?: number;
  projected_stock?: number;
  status: string;
  action_status?: ForecastActionStatus;
  demand_pattern?: ForecastDemandPattern;
  pattern_label?: string;
  confidence_level: string;
  reliability_label?: string;
  model_name: string;
  daily_velocity: number;
  days_of_sales_history: number;
  required_history_days: number;
  forecast_7d?: number;
  forecast_14d?: number;
  forecast_30d?: number;
  stockout_risk_days?: number;
  suggested_order_qty?: number;
  estimated_order_cost?: number;
  supplier_lead_time_days?: number;
  supplier_id?: number | null;
  supplier_name?: string | null;
  nearest_expiry_days?: number | null;
  expiry_risk_qty?: number;
  expiry_warning?: string | null;
  trend_direction?: "UP" | "DOWN" | "FLAT";
  trend_percent?: number;
  censored_stockout_days?: number;
  adi?: number | null;
  cv_squared?: number | null;
  drivers?: string[];
  plain_summary?: string;
  explanation: string;
}

export interface ForecastItemDetail {
  product_id: number;
  product_name: string;
  unit?: string;
  current_stock?: number;
  incoming_po_stock?: number;
  projected_stock?: number;
  status: string;
  action_status?: ForecastActionStatus;
  demand_pattern?: ForecastDemandPattern;
  pattern_label?: string;
  horizon_days: number;
  forecast_quantity: number;
  lower_bound: number;
  upper_bound: number;
  historical_daily_avg: number;
  daily_run_rate: number;
  suggested_order_qty?: number;
  safety_stock?: number;
  estimated_order_cost?: number;
  supplier_lead_time_days?: number;
  supplier_id?: number | null;
  supplier_name?: string | null;
  nearest_expiry_days?: number | null;
  expiry_risk_qty?: number;
  expiry_warning?: string | null;
  trend_direction?: "UP" | "DOWN" | "FLAT";
  trend_percent?: number;
  reliability_label?: string;
  censored_stockout_days?: number;
  adi?: number | null;
  cv_squared?: number | null;
  selected_model: string;
  confidence_level: string;
  mae?: number;
  wape?: number;
  model_version: string;
  trained_at?: string;
  stockout_risk_days?: number;
  drivers?: string[];
  plain_summary?: string;
  explanation: string;
  daily_projections: ForecastDailyPoint[];
}

export interface ReorderRecommendation {
  product_id: number;
  product_name: string;
  sku?: string | null;
  current_stock: number;
  incoming_po_stock: number;
  effective_stock: number;
  avg_daily_demand: number;
  supplier_lead_time_days: number;
  lead_time_demand: number;
  safety_stock: number;
  reorder_point: number;
  recommended_order_qty: number;
  min_order_qty: number;
  unit: string;
  unit_cost: number;
  estimated_cost: number;
  supplier_id?: number | null;
  supplier_name?: string | null;
  urgency_level: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "HEALTHY";
  stockout_risk_days?: number | null;
  needs_reorder: boolean;
  reason: string;
  is_forecast_backed: boolean;
}

export interface AuditLog {
  id: number;
  user_id?: number;
  user_name?: string;
  user_role?: string;
  action: string;
  entity_type?: string;
  entity_id?: string;
  details_json?: string;
  ip_address?: string;
  created_at: string;
  is_high_risk?: boolean;
}

export interface AuditSummary {
  total_events: number;
  today_events: number;
  cancelled_invoices_count: number;
  stock_adjustments_count: number;
  security_events_count: number;
  unique_users_count: number;
}

export interface AssistantMetricCard {
  label: string;
  value: string;
  subtext?: string;
  status: "positive" | "warning" | "critical" | "neutral";
}

export interface AssistantDataTable {
  title: string;
  columns: string[];
  rows: (string | number | boolean | null | undefined)[][];
}

export interface AssistantResponse {
  query: string;
  intent: string;
  model_name?: string;
  confidence_score?: number;
  latency_ms?: number;
  thinking_steps?: string[];
  executive_summary?: string;
  answer_text: string;
  metric_cards?: AssistantMetricCard[];
  data_table?: AssistantDataTable;
  actionable_recommendations?: string[];
  metric_definition: string;
  date_range_explained: string;
  supporting_data?: Record<string, unknown>;
  drilldown_route: string;
  data_limitation_notes: string;
  source_tables?: string[];
}

export interface Gstr1B2bItem {
  invoice_number: string;
  invoice_date: string;
  customer_name: string;
  customer_gstin: string;
  taxable_value: number;
  cgst_amount: number;
  sgst_amount: number;
  igst_amount: number;
  total_amount: number;
}

export interface Gstr1B2csItem {
  tax_rate: number;
  taxable_value: number;
  cgst_amount: number;
  sgst_amount: number;
  total_amount: number;
  invoice_count: number;
}

export interface Gstr1HsnItem {
  product_name: string;
  sku?: string;
  unit: string;
  total_quantity: number;
  tax_rate: number;
  taxable_value: number;
  cgst_amount: number;
  sgst_amount: number;
  total_amount: number;
}

export interface Gstr1Summary {
  start_date: string;
  end_date: string;
  total_invoices: number;
  cancelled_invoices: number;
  net_invoices: number;
  first_invoice_number?: string;
  last_invoice_number?: string;
  total_taxable_value: number;
  total_cgst: number;
  total_sgst: number;
  total_igst: number;
  total_tax: number;
  grand_total: number;
}

export interface Gstr1ReportOut {
  summary: Gstr1Summary;
  b2b: Gstr1B2bItem[];
  b2cs: Gstr1B2csItem[];
  hsn_summary: Gstr1HsnItem[];
}

export interface AgentChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface AgentFunctionSpec {
  name: string;
  label: string;
  description: string;
  category: string;
  status: "ACTIVE" | "SLOT_READY";
  example_prompt?: string | null;
}

export interface AgentToolCall {
  tool_name: string;
  label: string;
  status: "COMPLETED" | "UNBOUND" | "ERROR";
  summary: string;
  duration_ms: number;
}

export interface AgentMetricItem {
  label: string;
  value: string;
  tone: "neutral" | "positive" | "warning" | "critical" | "info";
}

export interface AgentAction {
  label: string;
  target_tab?: string | null;
  prompt?: string | null;
}

export interface AgentCapabilities {
  agent_name: string;
  workspace_name: string;
  role: string;
  runtime_status: string;
  functions: AgentFunctionSpec[];
}

export interface AgentChatResponse {
  reply: string;
  intent: string;
  tool_calls: AgentToolCall[];
  metrics: AgentMetricItem[];
  actions: AgentAction[];
  functions: AgentFunctionSpec[];
  latency_ms: number;
}

// ============================================================
// SMARTSTOCK AI ULTRA TYPES
// ============================================================

export type AIModeType = "QUICK_ASSIST" | "DEEP_ANALYSIS" | "AGENT";
export type AILanguageType = "auto" | "en" | "kn" | "hi";
export type AIDataType = "ACTUAL" | "FORECAST" | "HYPOTHETICAL_SIMULATION";

export interface AIKpiMetric {
  label: string;
  value: string;
  delta?: string | null;
  tone: "neutral" | "positive" | "warning" | "critical" | "info";
  data_type: AIDataType;
}

export interface AIChartPoint {
  label: string;
  value: number;
  secondary_value?: number | null;
  color?: string | null;
}

export interface AIChartSpec {
  chart_id: string;
  title: string;
  subtitle?: string | null;
  chart_type: "bar" | "line" | "donut";
  unit_prefix: string;
  unit_suffix: string;
  data_type: AIDataType;
  series_label: string;
  secondary_label?: string | null;
  points: AIChartPoint[];
}

export interface AITableSpec {
  table_id: string;
  title: string;
  columns: string[];
  rows: string[][];
  highlight_col?: number | null;
}

export interface AIEvidenceItem {
  source: string;
  label: string;
  value: string;
  record_count?: number | null;
  data_type: AIDataType;
}

export interface AISpecialistTrace {
  agent_name: string;
  agent_role: string;
  status: string;
  summary: string;
  confidence: number;
  duration_ms: number;
}

export interface AIToolTrace {
  tool_name: string;
  agent_name?: string | null;
  label: string;
  status: "COMPLETED" | "DENIED" | "ERROR";
  is_mutating: boolean;
  summary: string;
  duration_ms: number;
}

export interface AIActionShortcut {
  label: string;
  target_tab?: string | null;
  prompt?: string | null;
  mode?: AIModeType | null;
}

export interface AIApprovalPreviewItem {
  product_id?: number;
  product_name?: string;
  quantity_ordered?: number;
  quantity?: number;
  unit_cost?: number;
  [key: string]: unknown;
}

export interface AIApprovalPreview {
  supplier_name?: string;
  estimated_total?: number;
  total_amount?: number;
  items?: AIApprovalPreviewItem[];
  [key: string]: string | number | boolean | null | undefined | AIApprovalPreviewItem[];
}

export interface AIApprovalExecutionResult {
  message?: string;
  po_number?: string;
  [key: string]: unknown;
}

export interface AISourceChip {
  label: string;
  detail?: string | null;
  data_type: "ACTUAL" | "FORECAST" | "HYPOTHETICAL_SIMULATION" | string;
  target_tab?: string | null;
}

export interface AIApproval {
  id: number;
  business_id: number;
  conversation_id?: number | null;
  task_id?: number | null;
  action_type: string;
  title: string;
  summary: string;
  preview: AIApprovalPreview;
  idempotency_key: string;
  payload_hash?: string | null;
  status: "PENDING" | "EXECUTING" | "EXECUTED" | "REJECTED" | "FAILED" | string;
  decision_note?: string | null;
  execution_result?: AIApprovalExecutionResult | null;
  created_at: string;
  decided_at?: string | null;
  executed_at?: string | null;
}

export interface AIConversation {
  id: number;
  business_id: number;
  user_id: number;
  title: string;
  mode: string;
  language: string;
  context_summary?: string | null;
  last_message_at: string;
  created_at: string;
  message_count: number;
}

export interface AIMessagePayload {
  kpis: AIKpiMetric[];
  charts: AIChartSpec[];
  tables: AITableSpec[];
  evidence: AIEvidenceItem[];
  source_chips?: AISourceChip[];
  spoken_summary?: string | null;
  assumptions: string[];
  recommendations: string[];
  agents_involved: AISpecialistTrace[];
  tool_traces: AIToolTrace[];
  actions: AIActionShortcut[];
  approval_ids: number[];
  approvals: AIApproval[];
  follow_ups: string[];
  data_quality?: string | null;
  llm_provider: string;
}

export interface AIMessage {
  id: number;
  conversation_id: number;
  role: "user" | "assistant" | string;
  content: string;
  mode: string;
  language: string;
  intent?: string | null;
  confidence: number;
  payload: AIMessagePayload;
  tokens_used: number;
  latency_ms: number;
  created_at: string;
}

export interface AIChatResponse {
  conversation_id: number;
  user_message: AIMessage;
  assistant_message: AIMessage;
  detected_language: string;
  task_id?: number | null;
  status: string;
}

export interface AIMemory {
  id: number;
  business_id: number;
  memory_key: string;
  memory_value: string;
  category: "PREFERENCE" | "SUPPLIER" | "INVENTORY_RULE" | "REPORTING" | "GENERAL" | string;
  is_active: boolean;
  source: string;
  created_at: string;
  updated_at: string;
}

export interface AIWorkflow {
  id: number;
  business_id: number;
  name: string;
  natural_language_rule: string;
  trigger_type: "SCHEDULED" | "EVENT" | "MANUAL" | string;
  schedule_cron?: string | null;
  condition: Record<string, unknown>;
  action: Record<string, unknown>;
  requires_approval: boolean;
  is_active: boolean;
  last_run_at?: string | null;
  last_run_summary?: string | null;
  run_count: number;
  created_at: string;
}

export interface AIAlert {
  id: number;
  business_id: number;
  alert_key: string;
  category: string;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | string;
  title: string;
  what_happened: string;
  why_it_matters: string;
  supporting_data: Record<string, unknown>;
  recommended_action: string;
  recommended_tab?: string | null;
  status: "ACTIVE" | "ACKNOWLEDGED" | "RESOLVED" | "DISMISSED" | string;
  detected_at: string;
  resolved_at?: string | null;
}

export interface AIDocument {
  id: number;
  business_id: number;
  conversation_id?: number | null;
  filename: string;
  content_type: string;
  document_type: string;
  file_size_bytes: number;
  extraction_status: string;
  raw_excerpt?: string | null;
  extracted: Record<string, unknown>;
  created_at: string;
}

export interface AIRuntime {
  assistant_name: string;
  version: string;
  workspace_name: string;
  role: string;
  active_provider: string;
  external_llm_enabled: boolean;
  external_providers: Record<string, boolean>;
  supported_modes: string[];
  supported_languages: string[];
  specialists: { name: string; role: string; description?: string }[];
  allowed_tools: string[];
  restricted_tools: string[];
  pending_approvals_count: number;
  active_alerts_count: number;
}

export interface AIBriefing {
  generated_at: string;
  workspace_name: string;
  headline: string;
  summary_markdown: string;
  kpis: AIKpiMetric[];
  top_risks: AIAlert[];
  opportunities: string[];
  recommended_actions: AIActionShortcut[];
}

export interface AIObservability {
  total_tasks: number;
  total_messages: number;
  avg_latency_ms: number;
  total_tokens_used: number;
  approvals_pending: number;
  approvals_executed: number;
  approvals_rejected: number;
  active_alerts: number;
  benchmark_pass_rate?: number | null;
  recent_tasks: Record<string, unknown>[];
}

export interface RegisterRequest {
  email: string;
  password: string;
  full_name: string;
  phone?: string;
  business_name: string;
  city: string;
  district: string;
  state?: string;
  gstin?: string;
}

export interface AuthSessionResponse {
  access_token: string;
  user_id: number;
  business_id: number;
  role: string;
  business_name: string;
}

export interface ProductCreateRequest {
  name: string;
  description?: string;
  sku?: string;
  barcode?: string;
  category_id?: number;
  supplier_id?: number;
  unit: string;
  purchase_cost: number;
  selling_price: number;
  tax_rate_percent: number;
  initial_stock: number;
  reorder_threshold: number;
  min_order_qty?: number;
  batch_number?: string;
  expiry_date?: string;
}

export interface ProductUpdateRequest {
  name?: string;
  description?: string;
  sku?: string;
  barcode?: string;
  category_id?: number | null;
  supplier_id?: number | null;
  unit?: string;
  purchase_cost?: number;
  selling_price?: number;
  tax_rate_percent?: number;
  reorder_threshold?: number;
  min_order_qty?: number;
  is_archived?: boolean;
}

export interface CsvPreviewRow {
  id?: number | null;
  name: string;
  sku?: string | null;
  barcode?: string | null;
  category_name: string;
  section_name: string;
  unit: string;
  selling_price: number;
  purchase_cost: number;
  initial_stock: number | null;
  reorder_threshold: number;
  min_order_qty: number;
  tax_rate_percent: number;
  row_number: number;
}

export interface CsvRejectedRow {
  row_number: number;
  product_name?: string;
  raw_data?: Record<string, unknown>;
  reason: string;
}

export interface CsvImportPreviewResult {
  filename: string;
  total_parsed: number;
  valid_count: number;
  rejected_count: number;
  valid_preview: CsvPreviewRow[];
  rejected_rows: CsvRejectedRow[];
}

export interface CsvImportExecuteResult {
  total_rows: number;
  imported_count: number;
  rejected_count: number;
  rejected_rows: CsvRejectedRow[];
}

export interface LowStockAlert {
  product_id: number;
  product_name: string;
  sku?: string | null;
  barcode?: string | null;
  current_stock: number;
  reorder_threshold: number;
  min_order_qty: number;
  unit: string;
  unit_cost: number;
  supplier_name?: string | null;
  supplier_lead_time_days?: number | null;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | string;
  estimated_depletion_days?: number | null;
  explanation: string;
}

export interface InvoiceItemCreateInput {
  product_id: number;
  quantity: number;
  unit_price: number;
  discount_amount?: number;
}

export interface InvoiceCreateRequest {
  customer_id?: number;
  customer_name?: string;
  customer_phone?: string;
  payment_method: PaymentMethod;
  discount_amount?: number;
  promo_code?: string;
  redeem_loyalty_points?: number;
  paid_amount?: number;
  notes?: string;
  idempotency_key?: string;
  items: InvoiceItemCreateInput[];
}

export interface SupplierCreateRequest {
  name: string;
  contact_person?: string;
  phone?: string;
  email?: string;
  gstin?: string;
  address?: string;
  lead_time_days?: number;
  payment_terms_days?: number;
}

export interface SupplierUpdateRequest {
  name?: string;
  contact_person?: string | null;
  phone?: string | null;
  email?: string | null;
  gstin?: string | null;
  address?: string | null;
  lead_time_days?: number;
  payment_terms_days?: number;
  is_active?: string;
}

export interface PurchaseOrderCreateRequest {
  supplier_id: number;
  order_date?: string;
  expected_delivery_date?: string;
  notes?: string;
  items: Array<{
    product_id: number;
    quantity_ordered: number;
    unit_cost: number;
    tax_rate_percent?: number;
  }>;
}

export interface PurchaseReceiveRequest {
  notes?: string;
  idempotency_key?: string;
  items: Array<{
    po_item_id: number;
    quantity_received_now: number;
    batch_number?: string;
    expiry_date?: string;
  }>;
}

export interface CustomerCreateRequest {
  name: string;
  phone?: string;
  email?: string;
  address?: string;
  gstin?: string;
}

export interface ExpenseCreateRequest {
  category: string;
  title: string;
  amount: number;
  payment_method: string;
  expense_date?: string;
  notes?: string;
}

export interface DelaySimulationProduct {
  product_id: number;
  product_name: string;
  unit: string;
  current_stock: number;
  daily_burn_rate: number;
  avg_daily_demand: number;
  normal_lead_time_days: number;
  simulated_lead_time_days: number;
  days_until_stockout: number;
  buffer_days: number;
  projected_units_short: number;
  potential_lost_revenue: number;
  lost_revenue: number;
  risk_level: "CRITICAL" | "WARNING" | "SAFE" | string;
  status_label: string;
  is_baseline_estimate: boolean;
}

export interface DelaySimulationResult {
  scenario_type: string;
  assumptions: string;
  simulated_delay_days: number;
  impacted_products_count: number;
  stockout_products_count: number;
  total_potential_lost_revenue: number;
  estimated_lost_revenue: number;
  impacted_products: DelaySimulationProduct[];
  vulnerable_products: DelaySimulationProduct[];
  recommendation: string;
}

export interface DemandSimulationLine {
  product_id: number;
  product_name: string;
  unit: string;
  current_stock: number;
  normal_daily_burn: number;
  simulated_daily_burn: number;
  normal_runway_days: number;
  simulated_runway_days: number;
  emergency_order_units: number;
  capital_required: number;
  urgency: "CRITICAL" | "HIGH" | "NORMAL" | string;
  is_baseline_estimate: boolean;
}

export interface DemandSimulationResult {
  scenario_type: string;
  assumptions: string;
  demand_change_percent: number;
  critical_lines_count: number;
  total_capital_needed_for_reorder: number;
  additional_capital_required: number;
  projected_additional_profit: number;
  depletion_acceleration: string;
  critical_lines: DemandSimulationLine[];
  summary: string;
}

export interface PriceSimulationProduct {
  product_id: number;
  product_name: string;
  unit: string;
  base_selling_price: number;
  simulated_selling_price: number;
  purchase_cost: number;
  base_unit_margin: number;
  simulated_unit_margin: number;
  base_margin_percent: number;
  simulated_margin_percent: number;
  base_monthly_units: number;
  simulated_monthly_units: number;
  monthly_revenue_delta: number;
  monthly_profit_delta: number;
}

export interface PriceSimulationResult {
  scenario_type: string;
  price_change_percent: number;
  elasticity_coefficient: number;
  total_baseline_monthly_revenue: number;
  total_simulated_monthly_revenue: number;
  monthly_revenue_delta: number;
  total_baseline_monthly_profit: number;
  total_simulated_monthly_profit: number;
  monthly_profit_delta: number;
  products_simulated_count: number;
  product_results: PriceSimulationProduct[];
  recommendation: string;
}

export interface UnifiedSimulationRequest {
  preset_id?: string | null;
  horizon_days?: number;
  demand_change_percent?: number;
  price_change_percent?: number;
  supplier_delay_days?: number;
  khata_delay_days?: number;
  category_name?: string | null;
  product_id?: number | null;
  trials?: number;
}

export interface ProfitBand {
  baseline: number;
  p10_worst: number;
  p50_expected: number;
  p90_best: number;
  delta_expected: number;
  delta_percent: number;
}

export interface CashFlowStressResult {
  upfront_cash_needed: number;
  khata_receivables_locked: number;
  estimated_monthly_fixed_costs: number;
  baseline_ccc_days: number;
  simulated_ccc_days: number;
  net_cash_p10: number;
  net_cash_p50: number;
  cash_tight_out_of_10: number;
  cash_status: "SAFE" | "TIGHT" | "CRUNCH";
  cash_note: string;
}

export interface SimulatedProductImpact {
  product_id: number;
  product_name: string;
  category_name: string;
  unit: string;
  current_stock: number;
  incoming_po_stock: number;
  expected_demand: number;
  capped_sales: number;
  stockout_shortfall: number;
  spoilage_units: number;
  stockout_out_of_10: number;
  profit_delta_p50: number;
  reorder_qty_needed: number;
  capital_needed: number;
  elasticity_used: number;
  status: "CRITICAL" | "WARNING" | "SAFE" | "EXPIRY_RISK";
}

export interface TechnicalSimulationDiagnostics {
  engine_version: string;
  monte_carlo_trials: number;
  horizon_days: number;
  avg_elasticity_applied: number;
  cannibalization_haircut_pct: number;
  break_even_volume_lift_pct?: number | null;
  expected_volume_lift_pct: number;
  deterministic_vs_mc_gap: number;
  runtime_ms: number;
}

export interface UnifiedSimulationResult {
  preset_id?: string | null;
  verdict: "SAFE" | "CAREFUL" | "RISKY";
  verdict_title: string;
  verdict_summary: string;
  action_tips: string[];
  assumptions_note: string;
  break_even_warning?: string | null;
  profit: ProfitBand;
  revenue_baseline: number;
  revenue_expected: number;
  revenue_delta: number;
  lost_sales_from_stockouts: number;
  spoilage_loss: number;
  stockout_items_count: number;
  stockout_out_of_10: number;
  total_products_simulated: number;
  cash_flow: CashFlowStressResult;
  impacted_products: SimulatedProductImpact[];
  diagnostics: TechnicalSimulationDiagnostics;
}

export interface AIWorkflowRunResult {
  status?: string;
  summary?: string;
  approval_id?: number | null;
  [key: string]: unknown;
}

export interface OfflineQueueItem {
  client_uuid: string;
  action_type: string;
  payload: Record<string, unknown>;
  created_at_client: string;
}

export interface SyncItemResult {
  client_uuid: string;
  status: string;
  server_id?: string | null;
  message: string;
}

export interface SyncPushResponse {
  processed_count: number;
  skipped_count: number;
  failed_count: number;
  results: SyncItemResult[];
}

export interface SyncStatusResponse {
  server_time?: string;
  active_business_id?: number;
  business_name?: string;
  pending_conflicts_count?: number;
  connection_status?: string;
  status?: string;
}

export interface Gstr3bOutwardSupplyRow {
  section: string;
  taxable_value: number;
  cgst_amount: number;
  sgst_amount: number;
  igst_amount: number;
  total_tax: number;
  invoice_count: number;
}

export interface Gstr3bItcSummary {
  eligible_purchase_value: number;
  cgst_itc: number;
  sgst_itc: number;
  igst_itc: number;
  total_itc: number;
  purchase_receipts_count: number;
}

export interface Gstr3bReportOut {
  month: string;
  start_date: string;
  end_date: string;
  table_3_1_outward: Gstr3bOutwardSupplyRow[];
  outward_taxable_value: number;
  outward_cgst: number;
  outward_sgst: number;
  outward_igst: number;
  total_outward_tax: number;
  table_4_itc: Gstr3bItcSummary;
  net_cgst_payable: number;
  net_sgst_payable: number;
  net_igst_payable: number;
  net_cash_tax_payable: number;
  itc_carry_forward: number;
  notes?: string | null;
}

export interface PromoCode {
  id: number;
  business_id: number;
  code: string;
  description?: string | null;
  discount_type: "PERCENT" | "FIXED";
  discount_value: number;
  min_order_amount: number;
  max_discount?: number | null;
  valid_from?: string | null;
  valid_until?: string | null;
  usage_limit?: number | null;
  times_used: number;
  is_active: boolean;
  created_at: string;
}

export interface PromoCodeCreateRequest {
  code: string;
  description?: string;
  discount_type: "PERCENT" | "FIXED";
  discount_value: number;
  min_order_amount?: number;
  max_discount?: number;
  valid_from?: string;
  valid_until?: string;
  usage_limit?: number;
  is_active?: boolean;
}

export type PromoCodeUpdateRequest = Partial<PromoCodeCreateRequest>;

export interface PromoValidateResponse {
  valid: boolean;
  code: string;
  discount_type: "PERCENT" | "FIXED";
  discount_value: number;
  discount_amount: number;
  final_amount: number;
  message: string;
}

// ============================================================
// FINANCIAL ANALYTICS v3.0 — INTELLIGENCE TYPES
// ============================================================

export interface PeriodDelta {
  current: number;
  previous: number;
  change_abs: number;
  change_pct?: number | null;
  direction: "UP" | "DOWN" | "FLAT" | string;
}

export interface PnLWaterfallStep {
  key: string;
  label_en: string;
  label_kn: string;
  amount: number;
  step_type: "BASE" | "DEDUCTION" | "SUBTOTAL" | "TOTAL" | string;
  share_of_gross_pct: number;
}

export interface PaymentModeSplit {
  method: string;
  amount: number;
  invoice_count: number;
  share_pct: number;
}

export interface KhataAgeingBucket {
  bucket: string;
  rbi_tag: string;
  amount: number;
  customer_count: number;
  share_pct: number;
}

export interface WorkingCapitalMetrics {
  dio_days: number;
  dso_days: number;
  dpo_days: number;
  ccc_days: number;
  total_pending_khata: number;
  khata_overdue_30d: number;
  khata_ageing: KhataAgeingBucket[];
}

export interface GmroiSkuPoint {
  product_id: number;
  product_name: string;
  category_name?: string | null;
  units_sold: number;
  revenue: number;
  gross_profit: number;
  margin_percent: number;
  stock_value: number;
  gmroi: number;
  quadrant: "STAR" | "FAST_STAPLE" | "CASH_TRAP" | "MARGIN_LEAK" | string;
}

export interface FinancialAlertItem {
  severity: "CRITICAL" | "WARNING" | "INFO" | string;
  code: string;
  title_en: string;
  title_kn: string;
  detail_en: string;
  detail_kn: string;
}

export interface FinancialIntelligence {
  engine_version: string;
  start_date: string;
  end_date: string;
  period_days: number;
  prev_start_date: string;
  prev_end_date: string;

  health_status: "HEALTHY" | "WATCH" | "TIGHT" | string;
  headline_en: string;
  headline_kn: string;
  summary_en: string;
  summary_kn: string;
  action_tips_en: string[];
  action_tips_kn: string[];
  alerts: FinancialAlertItem[];

  revenue_delta: PeriodDelta;
  gross_profit_delta: PeriodDelta;
  operating_profit_delta: PeriodDelta;
  gross_margin_delta_pp: number;

  waterfall: PnLWaterfallStep[];

  total_billed_incl_gst: number;
  cash_collected_from_sales: number;
  khata_sales_in_period: number;
  khata_collections_in_period: number;
  net_cash_flow: number;
  cash_conversion_pct: number;
  payment_modes: PaymentModeSplit[];

  gst_collected_output: number;
  gst_itc_input: number;
  gst_net_reserve: number;
  gst_itc_credit_carryforward: number;

  working_capital: WorkingCapitalMetrics;

  store_gmroi: number;
  gmroi_quadrant_counts: Record<string, number>;
  gmroi_skus: GmroiSkuPoint[];
}



