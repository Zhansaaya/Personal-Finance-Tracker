import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import type { BudgetReport, Dashboard, Transaction } from '@/api/types';
import { ProgressBar } from '@/components/ui/Misc';
import { categories, mockApi, renderApp } from '@/test/utils';
import { ProtectedRoute } from './auth/ProtectedRoute';
import { BudgetsPage } from './budgets/BudgetsPage';
import { DashboardPage } from './dashboard/DashboardPage';
import { ImportPage, guessDateFormat, guessDecimal } from './imports/ImportPage';
import { TransactionsPage } from './transactions/TransactionsPage';
import { describeSchedule } from './recurring/RecurringPage';

const zeroChange = { absolute: '0.00', percent: null, direction: 'flat' as const };
const food = categories[0]!;

function dashboard(overrides: Partial<Dashboard> = {}): Dashboard {
  return {
    summary: {
      currency: 'KZT',
      period: { start: '2026-10-01', end: '2026-10-31', days: 31 },
      previous_period: { start: '2026-09-01', end: '2026-09-30', days: 30 },
      current: { income: '450000.00', expense: '120500.50', net: '329499.50', transaction_count: 12 },
      previous: { income: '0.00', expense: '0.00', net: '0.00', transaction_count: 0 },
      income_change: zeroChange,
      expense_change: zeroChange,
      net_change: zeroChange,
      previous_has_data: false,
    },
    top_expense_categories: [
      { category: food, total: '80000.00', share_percent: '66.4', transaction_count: 4 },
    ],
    recent_transactions: [],
    upcoming: [],
    budget: null,
    has_any_transactions: true,
    ...overrides,
  };
}

const emptyCashflow = {
  currency: 'KZT',
  period: { start: '2026-05-01', end: '2026-10-31', days: 184 },
  granularity: 'month',
  points: [],
};

describe('protected routes', () => {
  it('redirects anonymous visitors to the login page', async () => {
    mockApi({});
    renderApp(
      <ProtectedRoute>
        <p>Secret ledger</p>
      </ProtectedRoute>,
      { authenticated: false },
    );
    expect(await screen.findByText('Login screen')).toBeInTheDocument();
    expect(screen.queryByText('Secret ledger')).not.toBeInTheDocument();
  });

  it('renders children for a signed-in user', async () => {
    mockApi({});
    renderApp(
      <ProtectedRoute>
        <p>Secret ledger</p>
      </ProtectedRoute>,
    );
    expect(await screen.findByText('Secret ledger')).toBeInTheDocument();
  });
});

describe('dashboard', () => {
  it('shows server-calculated totals for the selected period', async () => {
    const { calls } = mockApi({
      'GET /api/v1/dashboard': { body: dashboard() },
      'GET /api/v1/reports/cashflow': { body: emptyCashflow },
    });
    renderApp(<DashboardPage />, { route: '/?start=2026-10-01&end=2026-10-31' });
    expect(await screen.findByTestId('net-cash-flow')).toHaveTextContent('+₸329,499.50');
    expect(screen.getByText('₸450,000.00')).toBeInTheDocument();
    expect(screen.getByText('₸120,500.50')).toBeInTheDocument();
    expect(screen.getAllByText('No data for the previous period').length).toBe(3);
    const request = calls.find((c) => c.url.pathname === '/api/v1/dashboard');
    expect(request?.url.searchParams.get('start')).toBe('2026-10-01');
    expect(request?.url.searchParams.get('end')).toBe('2026-10-31');
  });

  it('shows an honest empty state for a new user instead of sample numbers', async () => {
    mockApi({ 'GET /api/v1/dashboard': { body: dashboard({ has_any_transactions: false }) } });
    renderApp(<DashboardPage />);
    expect(await screen.findByText('Your ledger is empty')).toBeInTheDocument();
    expect(screen.queryByTestId('net-cash-flow')).not.toBeInTheDocument();
  });

  it('shows the API error and lets the user retry', async () => {
    let attempts = 0;
    mockApi({
      'GET /api/v1/dashboard': () => {
        attempts += 1;
        return attempts === 1
          ? { status: 500, body: { error: { code: 'internal_error', message: 'Something went wrong on our side', details: null } } }
          : { body: dashboard({ has_any_transactions: false }) };
      },
    });
    renderApp(<DashboardPage />);
    expect(await screen.findByText('Something went wrong on our side')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Your ledger is empty')).toBeInTheDocument();
  });

  it('moves to the previous month with the period navigation', async () => {
    const { calls } = mockApi({
      'GET /api/v1/dashboard': { body: dashboard({ has_any_transactions: false }) },
    });
    renderApp(<DashboardPage />, { route: '/?start=2026-03-01&end=2026-03-31' });
    await screen.findByText('Your ledger is empty');
    await userEvent.click(screen.getByRole('button', { name: 'Previous month' }));
    await waitFor(() => {
      const last = calls.filter((c) => c.url.pathname === '/api/v1/dashboard').at(-1);
      expect(last?.url.searchParams.get('start')).toBe('2026-02-01');
      expect(last?.url.searchParams.get('end')).toBe('2026-02-28');
    });
  });
});

describe('budget progress', () => {
  it('exposes usage to assistive technology and caps the bar', () => {
    renderApp(<ProgressBar percent="125.0" status="exceeded" label="Food budget" />);
    const bar = screen.getByRole('progressbar', { name: 'Food budget' });
    expect(bar).toHaveAttribute('aria-valuenow', '100');
    expect(bar).toHaveAttribute('aria-valuetext', '125.0% used');
  });

  it('renders budget status and over-limit warnings from the API', async () => {
    const report: BudgetReport = {
      month: '2026-10',
      currency: 'KZT',
      overall: null,
      categories: [
        {
          id: 'b1',
          month: '2026-10',
          category: food,
          amount: '100000.00',
          currency: 'KZT',
          warn_threshold_pct: 80,
          spent: '112000.00',
          remaining: '-12000.00',
          percent_used: '112.0',
          status: 'exceeded',
        },
      ],
      unbudgeted_spending: '5000.00',
      total_spent: '117000.00',
    };
    mockApi({
      'GET /api/v1/budgets': { body: report },
      'GET /api/v1/categories': { body: categories },
    });
    renderApp(<BudgetsPage />, { route: '/?month=2026-10' });
    expect(await screen.findByText('Over budget')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('is over its limit by ₸12,000.00');
    expect(screen.getByText(/Over by/)).toHaveTextContent('Over by ₸12,000.00');
  });
});

describe('transactions list', () => {
  const tx: Transaction = {
    id: 't1',
    type: 'expense',
    amount: '2500.00',
    currency: 'KZT',
    category: food,
    transaction_date: '2026-10-05',
    description: 'Groceries',
    payee: 'Market',
    notes: null,
    import_job_id: null,
    recurring_rule_id: null,
    created_at: '2026-10-05T10:00:00Z',
    updated_at: '2026-10-05T10:00:00Z',
  };

  it('sends date and category filters to the API', async () => {
    const { calls } = mockApi({
      'GET /api/v1/categories': { body: categories },
      'GET /api/v1/transactions': { body: { items: [tx], total: 1, page: 1, page_size: 25 } },
    });
    renderApp(<TransactionsPage />, { route: '/transactions?start=2026-10-01&end=2026-10-31' });
    const table = await screen.findByRole('table');
    expect(within(table).getByText('Groceries')).toBeInTheDocument();
    expect(within(table).getByText('−₸2,500.00')).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText('Category'), 'c-transport');
    await waitFor(() => {
      const last = calls.filter((c) => c.url.pathname === '/api/v1/transactions').at(-1)!;
      expect(last.url.searchParams.get('category_id')).toBe('c-transport');
      expect(last.url.searchParams.get('start')).toBe('2026-10-01');
      expect(last.url.searchParams.get('end')).toBe('2026-10-31');
    });
  });

  it('asks for confirmation before deleting', async () => {
    const { calls } = mockApi({
      'GET /api/v1/categories': { body: categories },
      'GET /api/v1/transactions': { body: { items: [tx], total: 1, page: 1, page_size: 25 } },
      'DELETE /api/v1/transactions/t1': { status: 204 },
    });
    renderApp(<TransactionsPage />);
    await userEvent.click(await screen.findByRole('button', { name: 'Delete Groceries' }));
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false);
    await userEvent.click(screen.getByRole('button', { name: 'Delete transaction' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE')).toBe(true));
  });
});

describe('CSV import feedback', () => {
  it('guesses formats from sample values', () => {
    expect(guessDateFormat('01.10.2026')).toBe('DD.MM.YYYY');
    expect(guessDateFormat('2026-10-01')).toBe('YYYY-MM-DD');
    expect(guessDecimal('-1 200,50')).toBe(',');
    expect(guessDecimal('1,234')).toBe('.');
  });

  it('walks through preview, validation report and commit', async () => {
    mockApi({
      'GET /api/v1/categories': { body: categories },
      'GET /api/v1/imports': { body: [] },
      'POST /api/v1/imports/preview': {
        status: 201,
        body: {
          id: 'j1',
          filename: 'bank.csv',
          encoding: 'utf-8',
          delimiter: ';',
          headers: ['Date', 'Amount', 'Description'],
          sample_rows: [['01.10.2026', '-1 200,50', 'Market']],
          total_rows: 2,
          suggested_mapping: { date_column: 'Date', amount_column: 'Amount', description_column: 'Description' },
          already_imported: false,
        },
      },
      'POST /api/v1/imports/j1/validate': {
        body: {
          id: 'j1',
          status: 'validated',
          total_rows: 2,
          valid_count: 1,
          invalid_count: 1,
          duplicate_count: 0,
          rows: [
            { row_number: 1, status: 'valid', errors: [], warnings: [], raw: [], values: { transaction_date: '2026-10-01', type: 'expense', amount: '1200.50', description: 'Market', payee: null, category_name: 'Other expenses' } },
            { row_number: 2, status: 'invalid', errors: ["Date '32.10.2026' does not match format DD.MM.YYYY"], warnings: [], raw: ['32.10.2026', '-5', 'x'], values: null },
          ],
        },
      },
      'POST /api/v1/imports/j1/commit': {
        body: { id: 'j1', filename: 'bank.csv', status: 'committed', imported_count: 1, skipped_duplicate_count: 0, rejected_count: 1, created_at: '', committed_at: '' },
      },
    });
    renderApp(<ImportPage />);
    const file = new File(['Date;Amount;Description\n01.10.2026;-1 200,50;Market\n'], 'bank.csv', { type: 'text/csv' });
    await userEvent.upload(screen.getByLabelText(/Choose CSV file/), file);
    expect(await screen.findByText('Map columns — bank.csv')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Check rows' }));
    expect(await screen.findByText('1 ready')).toBeInTheDocument();
    expect(screen.getByText('1 invalid')).toBeInTheDocument();
    expect(screen.getByText("Date '32.10.2026' does not match format DD.MM.YYYY")).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Import 1 transaction' }));
    expect(await screen.findByText('Import complete')).toBeInTheDocument();
    expect(screen.getByText(/1 imported · 0 duplicates skipped · 1 invalid rows rejected/)).toBeInTheDocument();
  });

  it('rejects non-CSV files before uploading', async () => {
    const { calls } = mockApi({ 'GET /api/v1/categories': { body: categories }, 'GET /api/v1/imports': { body: [] } });
    renderApp(<ImportPage />);
    const file = new File(['x'], 'statement.pdf', { type: 'application/pdf' });
    await userEvent.upload(screen.getByLabelText(/Choose CSV file/), file, { applyAccept: false });
    expect(await screen.findByText('Choose a .csv file.')).toBeInTheDocument();
    expect(calls.some((c) => c.url.pathname === '/api/v1/imports/preview')).toBe(false);
  });
});

describe('recurring schedule copy', () => {
  it('describes intervals in plain words', () => {
    expect(describeSchedule('monthly', 1)).toBe('Every month');
    expect(describeSchedule('weekly', 2)).toBe('Every 2 weeks');
  });
});
