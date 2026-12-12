import { api } from './client';
import type {
  BudgetLine,
  BudgetReport,
  Cashflow,
  Category,
  CategoryBreakdown,
  Comparison,
  Dashboard,
  ImportJob,
  ImportMapping,
  ImportPreview,
  ImportValidation,
  Page,
  RecurringInput,
  RecurringRule,
  SessionInfo,
  Summary,
  Transaction,
  TransactionInput,
  TransactionQuery,
  TxType,
  Upcoming,
  User,
} from './types';
import type { DateRange } from '@/lib/dates';

export const authApi = {
  session: () => api<SessionInfo>('/auth/session', { quiet401: true }),
  login: (email: string, password: string) =>
    api<SessionInfo>('/auth/login', {
      method: 'POST',
      body: { email, password },
      quiet401: true,
    }),
  register: (email: string, password: string, display_name?: string) =>
    api<SessionInfo>('/auth/register', {
      method: 'POST',
      body: { email, password, display_name },
    }),
  logout: () => api<void>('/auth/logout', { method: 'POST', quiet401: true }),
  updateMe: (patch: Partial<Pick<User, 'display_name' | 'timezone' | 'locale' | 'base_currency'>>) =>
    api<User>('/users/me', { method: 'PATCH', body: patch }),
};

export const categoriesApi = {
  list: () => api<Category[]>('/categories'),
  create: (body: { name: string; kind: TxType; color?: string | null }) =>
    api<Category>('/categories', { method: 'POST', body }),
  update: (id: string, body: Partial<Pick<Category, 'name' | 'color' | 'is_active'>>) =>
    api<Category>(`/categories/${id}`, { method: 'PATCH', body }),
};

export const transactionsApi = {
  list: (query: TransactionQuery) =>
    api<Page<Transaction>>('/transactions', { query: { ...query } }),
  get: (id: string) => api<Transaction>(`/transactions/${id}`),
  create: (body: TransactionInput) => api<Transaction>('/transactions', { method: 'POST', body }),
  update: (id: string, body: Partial<TransactionInput>) =>
    api<Transaction>(`/transactions/${id}`, { method: 'PATCH', body }),
  remove: (id: string) => api<void>(`/transactions/${id}`, { method: 'DELETE' }),
};

export const reportsApi = {
  dashboard: (range: DateRange) => api<Dashboard>('/dashboard', { query: { ...range } }),
  summary: (range: DateRange) => api<Summary>('/reports/summary', { query: { ...range } }),
  categories: (range: DateRange, type: TxType = 'expense') =>
    api<CategoryBreakdown>('/reports/categories', { query: { ...range, type } }),
  cashflow: (range: DateRange, granularity: 'day' | 'week' | 'month') =>
    api<Cashflow>('/reports/cashflow', { query: { ...range, granularity } }),
  budget: (month: string) => api<BudgetReport>('/reports/budget', { query: { month } }),
  compare: (a: DateRange, b: DateRange) =>
    api<Comparison>('/reports/compare', {
      query: { a_start: a.start, a_end: a.end, b_start: b.start, b_end: b.end },
    }),
};

export const budgetsApi = {
  month: (month: string) => api<BudgetReport>('/budgets', { query: { month } }),
  create: (body: {
    month: string;
    category_id: string | null;
    amount: string;
    warn_threshold_pct: number;
  }) => api<BudgetLine>('/budgets', { method: 'POST', body }),
  update: (id: string, body: { amount?: string; warn_threshold_pct?: number }) =>
    api<BudgetLine>(`/budgets/${id}`, { method: 'PATCH', body }),
  remove: (id: string) => api<void>(`/budgets/${id}`, { method: 'DELETE' }),
  copy: (from_month: string, to_month: string) =>
    api<BudgetReport>('/budgets/copy', { method: 'POST', body: { from_month, to_month } }),
};

export const recurringApi = {
  list: () => api<RecurringRule[]>('/recurring'),
  upcoming: (days = 30) => api<Upcoming[]>('/recurring/upcoming', { query: { days } }),
  create: (body: RecurringInput) => api<RecurringRule>('/recurring', { method: 'POST', body }),
  update: (id: string, body: Partial<RecurringInput> & { clear_end_date?: boolean }) =>
    api<RecurringRule>(`/recurring/${id}`, { method: 'PATCH', body }),
  pause: (id: string) => api<RecurringRule>(`/recurring/${id}/pause`, { method: 'POST' }),
  resume: (id: string) => api<RecurringRule>(`/recurring/${id}/resume`, { method: 'POST' }),
  cancel: (id: string) => api<RecurringRule>(`/recurring/${id}/cancel`, { method: 'POST' }),
  remove: (id: string) => api<void>(`/recurring/${id}`, { method: 'DELETE' }),
  processNow: () =>
    api<{ generated: number; rules_processed: number }>('/recurring/process', { method: 'POST' }),
};

export const importsApi = {
  list: () => api<ImportJob[]>('/imports'),
  preview: (file: File, encoding = 'auto') => {
    const form = new FormData();
    form.append('file', file);
    form.append('encoding', encoding);
    return api<ImportPreview>('/imports/preview', { method: 'POST', form });
  },
  validate: (id: string, mapping: ImportMapping) =>
    api<ImportValidation>(`/imports/${id}/validate`, { method: 'POST', body: mapping }),
  commit: (id: string, include_duplicate_rows: number[]) =>
    api<ImportJob>(`/imports/${id}/commit`, { method: 'POST', body: { include_duplicate_rows } }),
  discard: (id: string) => api<void>(`/imports/${id}`, { method: 'DELETE' }),
};
