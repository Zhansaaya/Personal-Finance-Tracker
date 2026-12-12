import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Download } from 'lucide-react';
import { downloadFile } from '@/api/client';
import { reportsApi } from '@/api/endpoints';
import { qk } from '@/api/queryKeys';
import type { TxType } from '@/api/types';
import {
  BudgetVsActualChart,
  CashflowTrendChart,
  CategoryDonut,
  IncomeExpenseChart,
} from '@/components/charts/Charts';
import { PeriodPicker, usePeriod } from '@/components/PeriodPicker';
import { Button } from '@/components/ui/Button';
import { Card, CardHeader, PageHeader } from '@/components/ui/Card';
import { Select } from '@/components/ui/Field';
import { CategoryDot } from '@/components/ui/Misc';
import { EmptyState, ErrorState, Skeleton, errorMessage } from '@/components/ui/States';
import { useToast } from '@/components/ui/Toast';
import { useUser } from '@/features/auth/AuthProvider';
import { daysBetweenInclusive, isFullMonth, monthKey } from '@/lib/dates';
import { formatMoney, formatPercent } from '@/lib/money';
import { ComparePanel } from './ComparePanel';

type Granularity = 'day' | 'week' | 'month';

function defaultGranularity(days: number): Granularity {
  if (days <= 31) return 'day';
  if (days <= 120) return 'week';
  return 'month';
}

export function ReportsPage() {
  const user = useUser();
  const { notify } = useToast();
  const [range, setRange] = usePeriod();
  const days = daysBetweenInclusive(range);
  const [granularityChoice, setGranularity] = useState<Granularity | null>(null);
  const granularity = granularityChoice ?? defaultGranularity(days);
  const [breakdownType, setBreakdownType] = useState<TxType>('expense');

  const cashflow = useQuery({
    queryKey: [...qk.reports, 'cashflow', range, granularity],
    queryFn: () => reportsApi.cashflow(range, granularity),
  });
  const breakdown = useQuery({
    queryKey: [...qk.reports, 'categories', range, breakdownType],
    queryFn: () => reportsApi.categories(range, breakdownType),
  });
  const month = monthKey(range.start);
  const budget = useQuery({
    queryKey: [...qk.reports, 'budget', month],
    queryFn: () => reportsApi.budget(month),
    enabled: isFullMonth(range),
  });

  const exportFile = (path: string, query: Record<string, string>) =>
    downloadFile(path, query)
      .then((name) => notify(`Exported ${name}`))
      .catch((e) => notify(errorMessage(e), 'error'));

  const currency = user.base_currency;
  const hasFlow = cashflow.data?.points.some((p) => p.income !== '0.00' || p.expense !== '0.00');

  return (
    <>
      <PageHeader
        title="Reports"
        description={`All figures are in ${currency}, calculated by the server from your recorded transactions. Net cash flow is income minus expenses for each period.`}
        actions={
          <>
            <Button size="sm" onClick={() => exportFile('/exports/monthly-summary.csv', { ...range })}>
              <Download className="size-4" aria-hidden /> Monthly summary
            </Button>
            <Button size="sm" onClick={() => exportFile('/exports/category-totals.csv', { ...range, type: breakdownType })}>
              <Download className="size-4" aria-hidden /> Category totals
            </Button>
          </>
        }
      />
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <PeriodPicker range={range} onChange={setRange} />
        <label className="flex items-center gap-2 text-sm text-ink-2">
          Group by
          <Select
            className="h-9 w-32"
            value={granularity}
            onChange={(e) => setGranularity(e.target.value as Granularity)}
          >
            <option value="day" disabled={days > 400}>
              Day
            </option>
            <option value="week">Week</option>
            <option value="month">Month</option>
          </Select>
        </label>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Income vs expenses" description="Totals per period. Transfers are not part of this version." />
          {cashflow.isError ? (
            <ErrorState error={cashflow.error} onRetry={() => void cashflow.refetch()} />
          ) : cashflow.isPending ? (
            <Skeleton className="h-64" />
          ) : !hasFlow ? (
            <EmptyState title="No transactions in this period" />
          ) : (
            <IncomeExpenseChart points={cashflow.data.points} granularity={granularity} currency={currency} locale={user.locale} />
          )}
        </Card>
        <Card>
          <CardHeader title="Cash flow trend" description="Net cash flow (solid) and spending (dashed). Below zero means you spent more than you received." />
          {cashflow.isPending ? (
            <Skeleton className="h-64" />
          ) : cashflow.isError || !hasFlow ? (
            <EmptyState title="Nothing to chart yet" />
          ) : (
            <CashflowTrendChart points={cashflow.data.points} granularity={granularity} currency={currency} locale={user.locale} />
          )}
        </Card>

        <Card>
          <CardHeader
            title={breakdownType === 'expense' ? 'Spending by category' : 'Income by source'}
            description={breakdown.data ? `Total ${formatMoney(breakdown.data.total, currency, user.locale)}` : undefined}
            action={
              <Select className="h-8 w-32" aria-label="Breakdown type" value={breakdownType} onChange={(e) => setBreakdownType(e.target.value as TxType)}>
                <option value="expense">Expenses</option>
                <option value="income">Income</option>
              </Select>
            }
          />
          {breakdown.isError ? (
            <ErrorState error={breakdown.error} />
          ) : breakdown.isPending ? (
            <Skeleton className="h-64" />
          ) : breakdown.data.items.length === 0 ? (
            <EmptyState title={`No ${breakdownType === 'expense' ? 'expenses' : 'income'} in this period`} />
          ) : (
            <div className="grid items-center gap-4 sm:grid-cols-2">
              <CategoryDonut items={breakdown.data.items} currency={currency} locale={user.locale} />
              <table className="w-full text-sm">
                <caption className="sr-only">Category totals</caption>
                <thead className="text-left text-xs text-ink-3">
                  <tr>
                    <th scope="col" className="pb-2 font-medium">Category</th>
                    <th scope="col" className="pb-2 text-right font-medium">Total</th>
                    <th scope="col" className="pb-2 text-right font-medium">Share</th>
                  </tr>
                </thead>
                <tbody>
                  {breakdown.data.items.map((i) => (
                    <tr key={i.category.id} className="border-t border-line">
                      <td className="py-1.5">
                        <span className="flex items-center gap-2">
                          <CategoryDot color={i.category.color} />
                          {i.category.name}
                        </span>
                      </td>
                      <td className="py-1.5 text-right tabular-nums">{formatMoney(i.total, currency, user.locale)}</td>
                      <td className="py-1.5 text-right text-ink-3 tabular-nums">{formatPercent(i.share_percent, user.locale)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card>
          <CardHeader
            title="Budget vs actual"
            description={isFullMonth(range) ? 'Limits and spending for the selected month.' : 'Budgets are monthly — choose a single calendar month.'}
            action={
              isFullMonth(range) ? (
                <Button size="sm" variant="ghost" onClick={() => exportFile('/exports/budget-report.csv', { month })}>
                  <Download className="size-4" aria-hidden /> Export
                </Button>
              ) : undefined
            }
          />
          {!isFullMonth(range) ? null : budget.isError ? (
            <ErrorState error={budget.error} />
          ) : budget.isPending ? (
            <Skeleton className="h-48" />
          ) : !budget.data.overall && budget.data.categories.length === 0 ? (
            <EmptyState title="No budgets for this month" />
          ) : (
            <BudgetVsActualChart
              lines={[...(budget.data.overall ? [budget.data.overall] : []), ...budget.data.categories]}
              currency={currency}
              locale={user.locale}
            />
          )}
        </Card>
      </div>

      <ComparePanel />
    </>
  );
}
