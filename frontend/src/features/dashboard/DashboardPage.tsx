import { useState } from 'react';
import { Link } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { FileUp, Plus } from 'lucide-react';
import { reportsApi } from '@/api/endpoints';
import { qk } from '@/api/queryKeys';
import type { Dashboard, Summary, TxType } from '@/api/types';
import { CategoryDonut, IncomeExpenseChart } from '@/components/charts/Charts';
import { PeriodPicker, usePeriod } from '@/components/PeriodPicker';
import { Button, buttonClass } from '@/components/ui/Button';
import { Card, CardHeader } from '@/components/ui/Card';
import {
  Amount,
  BudgetStatusBadge,
  CategoryDot,
  ChangeIndicator,
  ProgressBar,
} from '@/components/ui/Misc';
import { EmptyState, ErrorState, Skeleton } from '@/components/ui/States';
import { useUser } from '@/features/auth/AuthProvider';
import { TransactionForm } from '@/features/transactions/TransactionForm';
import { formatDate, monthKey, rangeForMonth, shiftMonth } from '@/lib/dates';
import { formatMoney, formatPercent, signOf } from '@/lib/money';

/**
 * The one bold element of the product: a ledger strip showing how much of the money
 * that came in this period has already gone out.
 */
export function BalanceStrip({ summary, locale }: { summary: Summary; locale: string }) {
  const income = Number(summary.current.income);
  const expense = Number(summary.current.expense);
  const total = income + expense;
  const incomeShare = total === 0 ? 50 : (income / total) * 100;
  const net = summary.current.net;
  const netSign = signOf(net);
  return (
    <section aria-labelledby="balance-title" className="rounded-2xl bg-[#1d2a44] p-6 text-[#e8ecf4] sm:p-8 dark:bg-[#1a2234]">
      <h2 id="balance-title" className="text-sm text-[#b2bacb]">
        Net cash flow
      </h2>
      <p
        className="mt-1 text-4xl font-semibold tracking-tight tabular-nums sm:text-5xl"
        data-testid="net-cash-flow"
      >
        {formatMoney(net, summary.currency, locale, { signed: true })}
      </p>
      <p className="mt-1 text-sm text-[#b2bacb]">
        {netSign >= 0
          ? 'Income minus expenses for this period. This is cash flow, not an account balance.'
          : 'You spent more than you received in this period.'}
      </p>
      <div
        className="mt-6 flex h-3 overflow-hidden rounded-full bg-white/10"
        role="img"
        aria-label={`Income ${formatMoney(income, summary.currency, locale)}, expenses ${formatMoney(expense, summary.currency, locale)}`}
      >
        {total > 0 && (
          <>
            <span className="h-full bg-[#2e9c86]" style={{ width: `${incomeShare}%` }} />
            <span className="h-full bg-[#c2557a]" style={{ width: `${100 - incomeShare}%` }} />
          </>
        )}
      </div>
      <dl className="mt-5 grid grid-cols-2 gap-6">
        <div>
          <dt className="flex items-center gap-2 text-sm text-[#b2bacb]">
            <span aria-hidden className="size-2 rounded-full bg-[#2e9c86]" /> Money in
          </dt>
          <dd className="mt-1 text-xl font-semibold tabular-nums">
            {formatMoney(summary.current.income, summary.currency, locale)}
          </dd>
        </div>
        <div>
          <dt className="flex items-center gap-2 text-sm text-[#b2bacb]">
            <span aria-hidden className="size-2 rounded-full bg-[#c2557a]" /> Money out
          </dt>
          <dd className="mt-1 text-xl font-semibold tabular-nums">
            {formatMoney(summary.current.expense, summary.currency, locale)}
          </dd>
        </div>
      </dl>
    </section>
  );
}

function Comparison({ summary, locale }: { summary: Summary; locale: string }) {
  const rows: Array<{ label: string; key: 'income_change' | 'expense_change' | 'net_change'; good: 'up' | 'down' }> = [
    { label: 'Income', key: 'income_change', good: 'up' },
    { label: 'Expenses', key: 'expense_change', good: 'down' },
    { label: 'Net cash flow', key: 'net_change', good: 'up' },
  ];
  return (
    <Card>
      <CardHeader
        title="Compared with the previous period"
        description={`${formatDate(summary.previous_period.start, locale)} – ${formatDate(summary.previous_period.end, locale)}`}
      />
      <ul className="flex flex-col gap-3">
        {rows.map((r) => (
          <li key={r.key} className="flex flex-wrap items-baseline justify-between gap-2">
            <span className="text-sm text-ink-2">{r.label}</span>
            <ChangeIndicator
              change={summary[r.key]}
              currency={summary.currency}
              locale={locale}
              goodWhen={r.good}
              hasPrevious={summary.previous_has_data}
            />
          </li>
        ))}
      </ul>
    </Card>
  );
}

function BudgetCard({ data, locale }: { data: Dashboard; locale: string }) {
  const budget = data.budget;
  if (!budget) {
    return (
      <Card>
        <CardHeader title="Budget" />
        <p className="text-sm text-ink-2">Budgets are monthly. Pick a single month to see budget usage.</p>
      </Card>
    );
  }
  const lines = [...(budget.overall ? [budget.overall] : []), ...budget.categories].slice(0, 5);
  return (
    <Card>
      <CardHeader
        title="Budget usage"
        action={
          <Link to={`/budgets?month=${budget.month}`} className="text-sm font-medium text-accent hover:underline">
            Manage
          </Link>
        }
      />
      {lines.length === 0 ? (
        <EmptyState
          title="No budgets for this month"
          description="Set an overall limit or per-category limits to get warnings before you overspend."
          action={
            <Link to={`/budgets?month=${budget.month}`} className={buttonClass('secondary', 'sm')}>
              Create a budget
            </Link>
          }
        />
      ) : (
        <ul className="flex flex-col gap-4">
          {lines.map((l) => (
            <li key={l.id}>
              <div className="mb-1.5 flex items-center justify-between gap-2 text-sm">
                <span className="flex items-center gap-2 font-medium">
                  {l.category ? <CategoryDot color={l.category.color} /> : null}
                  {l.category?.name ?? 'Overall'}
                </span>
                <BudgetStatusBadge status={l.status} />
              </div>
              <ProgressBar
                percent={l.percent_used}
                status={l.status}
                threshold={l.warn_threshold_pct}
                label={`${l.category?.name ?? 'Overall'} budget`}
              />
              <p className="mt-1 text-xs text-ink-3 tabular-nums">
                {formatMoney(l.spent, l.currency, locale)} of {formatMoney(l.amount, l.currency, locale)} ·{' '}
                {formatPercent(l.percent_used, locale)} used
              </p>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function DashboardPage() {
  const user = useUser();
  const [range, setRange] = usePeriod();
  const [formType, setFormType] = useState<TxType | null>(null);

  const dashboard = useQuery({
    queryKey: [...qk.dashboard, range],
    queryFn: () => reportsApi.dashboard(range),
  });
  // Six months of history ending with the selected period's month, for context.
  const endMonth = monthKey(range.end);
  const trendRange = { start: rangeForMonth(shiftMonth(endMonth, -5)).start, end: rangeForMonth(endMonth).end };
  const trend = useQuery({
    queryKey: [...qk.reports, 'cashflow', trendRange, 'month'],
    queryFn: () => reportsApi.cashflow(trendRange, 'month'),
    enabled: Boolean(dashboard.data?.has_any_transactions),
  });

  const actions = (
    <>
      <Button onClick={() => setFormType('income')}>
        <Plus className="size-4" aria-hidden /> Income
      </Button>
      <Button variant="primary" onClick={() => setFormType('expense')}>
        <Plus className="size-4" aria-hidden /> Expense
      </Button>
    </>
  );

  return (
    <>
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            {user.display_name ? `Hello, ${user.display_name}` : 'Overview'}
          </h1>
          <div className="mt-3">
            <PeriodPicker range={range} onChange={setRange} />
          </div>
        </div>
        <div className="flex gap-2">{actions}</div>
      </header>

      {dashboard.isError ? (
        <ErrorState error={dashboard.error} onRetry={() => void dashboard.refetch()} />
      ) : dashboard.isPending ? (
        <div className="grid gap-4">
          <Skeleton className="h-56 w-full rounded-2xl" />
          <div className="grid gap-4 md:grid-cols-2">
            <Skeleton className="h-48" />
            <Skeleton className="h-48" />
          </div>
        </div>
      ) : !dashboard.data.has_any_transactions ? (
        <EmptyState
          title="Your ledger is empty"
          description="Record your first income or expense, or import transactions from a bank CSV. Totals, charts and budgets appear as soon as there is data — nothing here is sample data."
          action={
            <div className="flex flex-wrap gap-2">
              {actions}
              <Link to="/import" className={buttonClass()}>
                <FileUp className="size-4" aria-hidden /> Import CSV
              </Link>
            </div>
          }
        />
      ) : (
        <DashboardBody data={dashboard.data} trend={trend.data?.points} locale={user.locale} />
      )}

      <TransactionForm
        open={formType !== null}
        defaultType={formType ?? 'expense'}
        onClose={() => setFormType(null)}
      />
    </>
  );
}

function DashboardBody({
  data,
  trend,
  locale,
}: {
  data: Dashboard;
  trend: Parameters<typeof IncomeExpenseChart>[0]['points'] | undefined;
  locale: string;
}) {
  const s = data.summary;
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <div className="lg:col-span-2">
        <BalanceStrip summary={s} locale={locale} />
      </div>
      <Comparison summary={s} locale={locale} />

      <Card className="lg:col-span-2">
        <CardHeader title="Income and expenses, last 6 months" />
        {trend ? (
          <IncomeExpenseChart points={trend} granularity="month" currency={s.currency} locale={locale} />
        ) : (
          <Skeleton className="h-64" />
        )}
      </Card>
      <BudgetCard data={data} locale={locale} />

      <Card>
        <CardHeader title="Where the money went" description="Top expense categories" />
        {data.top_expense_categories.length === 0 ? (
          <p className="text-sm text-ink-2">No expenses in this period.</p>
        ) : (
          <>
            <CategoryDonut items={data.top_expense_categories} currency={s.currency} locale={locale} />
            <ul className="mt-2 flex flex-col gap-2">
              {data.top_expense_categories.map((c) => (
                <li key={c.category.id} className="flex items-center justify-between gap-2 text-sm">
                  <span className="flex items-center gap-2">
                    <CategoryDot color={c.category.color} />
                    {c.category.name}
                  </span>
                  <span className="tabular-nums">
                    {formatMoney(c.total, s.currency, locale)}{' '}
                    <span className="text-ink-3">{formatPercent(c.share_percent, locale)}</span>
                  </span>
                </li>
              ))}
            </ul>
          </>
        )}
      </Card>

      <Card>
        <CardHeader
          title="Recent transactions"
          action={
            <Link to="/transactions" className="text-sm font-medium text-accent hover:underline">
              View all
            </Link>
          }
        />
        <ul className="flex flex-col divide-y divide-line">
          {data.recent_transactions.map((t) => (
            <li key={t.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
              <div className="min-w-0">
                <p className="truncate font-medium">{t.description || t.payee || t.category.name}</p>
                <p className="text-xs text-ink-3">
                  {formatDate(t.transaction_date, locale, false)} · {t.category.name}
                </p>
              </div>
              <Amount value={t.amount} currency={t.currency} locale={locale} type={t.type} className="font-medium" />
            </li>
          ))}
        </ul>
      </Card>

      <Card>
        <CardHeader
          title="Coming up"
          description="Recurring items in the next 30 days"
          action={
            <Link to="/recurring" className="text-sm font-medium text-accent hover:underline">
              Recurring
            </Link>
          }
        />
        {data.upcoming.length === 0 ? (
          <p className="text-sm text-ink-2">Nothing scheduled. Add rent, salary or subscriptions as recurring items.</p>
        ) : (
          <ul className="flex flex-col divide-y divide-line">
            {data.upcoming.map((u) => (
              <li key={`${u.rule_id}-${u.date}`} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                <div className="min-w-0">
                  <p className="truncate font-medium">{u.description || u.category.name}</p>
                  <p className="text-xs text-ink-3">{formatDate(u.date, locale)}</p>
                </div>
                <Amount value={u.amount} currency={u.currency} locale={locale} type={u.type} />
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
