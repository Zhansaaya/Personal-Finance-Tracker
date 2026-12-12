/** Types mirroring the backend's Pydantic schemas. Money is always a decimal string. */

export type Money = string;
export type TxType = 'income' | 'expense';
export type Frequency = 'daily' | 'weekly' | 'monthly' | 'yearly';
export type Direction = 'up' | 'down' | 'flat';
export type BudgetStatus = 'within' | 'nearing' | 'exceeded';

export interface User {
  id: string;
  email: string;
  display_name: string | null;
  base_currency: string;
  timezone: string;
  locale: string;
  created_at: string;
}

export interface SessionInfo {
  user: User;
  csrf_token: string;
  expires_at: string;
}

export interface Category {
  id: string;
  name: string;
  kind: TxType;
  color: string | null;
  icon: string | null;
  is_active: boolean;
  is_default?: boolean;
}

export interface Transaction {
  id: string;
  type: TxType;
  amount: Money;
  currency: string;
  category: Category;
  transaction_date: string;
  description: string | null;
  payee: string | null;
  notes: string | null;
  import_job_id: string | null;
  recurring_rule_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface TransactionInput {
  type: TxType;
  amount: Money;
  category_id: string;
  transaction_date: string;
  description?: string | null;
  payee?: string | null;
  notes?: string | null;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface TransactionQuery {
  start?: string;
  end?: string;
  type?: TxType;
  category_id?: string[];
  min_amount?: string;
  max_amount?: string;
  search?: string;
  sort?: 'date' | 'amount' | 'created';
  order?: 'asc' | 'desc';
  page?: number;
  page_size?: number;
}

export interface Change {
  absolute: Money;
  percent: string | null;
  direction: Direction;
}

export interface PeriodInfo {
  start: string;
  end: string;
  days: number;
}

export interface Totals {
  income: Money;
  expense: Money;
  net: Money;
  transaction_count: number;
}

export interface Summary {
  currency: string;
  period: PeriodInfo;
  previous_period: PeriodInfo;
  current: Totals;
  previous: Totals;
  income_change: Change;
  expense_change: Change;
  net_change: Change;
  previous_has_data: boolean;
}

export interface CategoryTotal {
  category: Category;
  total: Money;
  share_percent: string | null;
  transaction_count: number;
}

export interface CategoryBreakdown {
  currency: string;
  period: PeriodInfo;
  type: TxType;
  total: Money;
  items: CategoryTotal[];
}

export interface CashflowPoint {
  start: string;
  end: string;
  income: Money;
  expense: Money;
  net: Money;
}

export interface Cashflow {
  currency: string;
  period: PeriodInfo;
  granularity: 'day' | 'week' | 'month';
  points: CashflowPoint[];
}

export interface BudgetLine {
  id: string;
  month: string;
  category: Category | null;
  amount: Money;
  currency: string;
  warn_threshold_pct: number;
  spent: Money;
  remaining: Money;
  percent_used: string | null;
  status: BudgetStatus;
}

export interface BudgetReport {
  month: string;
  currency: string;
  overall: BudgetLine | null;
  categories: BudgetLine[];
  unbudgeted_spending: Money;
  total_spent: Money;
}

export interface Upcoming {
  rule_id: string;
  date: string;
  type: TxType;
  amount: Money;
  currency: string;
  description: string | null;
  category: Category;
}

export interface Dashboard {
  summary: Summary;
  top_expense_categories: CategoryTotal[];
  recent_transactions: Transaction[];
  upcoming: Upcoming[];
  budget: BudgetReport | null;
  has_any_transactions: boolean;
}

export interface CategoryComparison {
  category: Category;
  a: Money;
  b: Money;
  change: Change;
  only_in: 'a' | 'b' | null;
}

export interface Comparison {
  currency: string;
  period_a: PeriodInfo;
  period_b: PeriodInfo;
  a: Totals;
  b: Totals;
  income_change: Change;
  expense_change: Change;
  net_change: Change;
  average_daily_expense_a: Money;
  average_daily_expense_b: Money;
  different_lengths: boolean;
  categories: CategoryComparison[];
  budget_a: BudgetReport | null;
  budget_b: BudgetReport | null;
  notes: string[];
}

export interface RecurringRule {
  id: string;
  type: TxType;
  amount: Money;
  currency: string;
  category: Category;
  description: string | null;
  payee: string | null;
  frequency: Frequency;
  interval_count: number;
  start_date: string;
  end_date: string | null;
  next_occurrence: string | null;
  status: 'active' | 'paused' | 'ended';
  created_at: string;
}

export interface RecurringInput {
  type: TxType;
  amount: Money;
  category_id: string;
  description?: string | null;
  payee?: string | null;
  frequency: Frequency;
  interval_count: number;
  start_date: string;
  end_date?: string | null;
}

export type DateFormat = 'YYYY-MM-DD' | 'DD.MM.YYYY' | 'DD/MM/YYYY' | 'MM/DD/YYYY' | 'YYYY/MM/DD';
export type AmountMode = 'type_column' | 'signed' | 'all_expense' | 'all_income';

export interface ImportPreview {
  id: string;
  filename: string;
  encoding: string;
  delimiter: string;
  headers: string[];
  sample_rows: string[][];
  total_rows: number;
  suggested_mapping: Record<string, string | null>;
  already_imported: boolean;
}

export interface ImportMapping {
  date_column: string;
  amount_column: string;
  date_format: DateFormat;
  decimal_separator: '.' | ',';
  amount_mode: AmountMode;
  type_column?: string | null;
  category_column?: string | null;
  description_column?: string | null;
  payee_column?: string | null;
  notes_column?: string | null;
  currency_column?: string | null;
  default_expense_category_id?: string | null;
  default_income_category_id?: string | null;
}

export interface ImportRow {
  row_number: number;
  status: 'valid' | 'invalid' | 'duplicate';
  errors: string[];
  warnings: string[];
  values: Record<string, string | null> | null;
  raw: string[];
}

export interface ImportValidation {
  id: string;
  status: string;
  total_rows: number;
  valid_count: number;
  invalid_count: number;
  duplicate_count: number;
  rows: ImportRow[];
}

export interface ImportJob {
  id: string;
  filename: string;
  status: string;
  imported_count: number;
  skipped_duplicate_count: number;
  rejected_count: number;
  created_at: string;
  committed_at: string | null;
}

export interface ApiErrorBody {
  error: { code: string; message: string; details: unknown };
}
