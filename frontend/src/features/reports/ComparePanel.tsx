import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { reportsApi } from '@/api/endpoints';
import { qk } from '@/api/queryKeys';
import type { Change } from '@/api/types';
import { Card, CardHeader } from '@/components/ui/Card';
import { Input } from '@/components/ui/Field';
import { CategoryDot } from '@/components/ui/Misc';
import { ErrorState, Skeleton } from '@/components/ui/States';
import { useUser } from '@/features/auth/AuthProvider';
import { formatRange, monthKey, rangeForMonth, shiftMonth, todayInTimeZone } from '@/lib/dates';
import { formatMoney, formatPercent } from '@/lib/money';
import { cn } from '@/lib/cn';

function ChangeCell({ change, goodWhen, currency, locale }: { change: Change; goodWhen: 'up' | 'down'; currency: string; locale: string }) {
  const good = change.direction === 'flat' ? null : change.direction === goodWhen;
  return (
    <td className={cn('py-2 text-right tabular-nums', good === null ? 'text-ink-3' : good ? 'text-income' : 'text-expense')}>
      {formatMoney(change.absolute, currency, locale, { signed: true })}
      <span className="ml-1 text-xs text-ink-3">
        {change.percent === null ? '(no baseline)' : `(${formatPercent(change.percent, locale)})`}
      </span>
    </td>
  );
}

/** Compare two calendar months (A = baseline, B = compared). */
export function ComparePanel() {
  const user = useUser();
  const current = monthKey(todayInTimeZone(user.timezone));
  const [monthA, setMonthA] = useState(shiftMonth(current, -1));
  const [monthB, setMonthB] = useState(current);
  const a = rangeForMonth(monthA);
  const b = rangeForMonth(monthB);
  const data = useQuery({
    queryKey: [...qk.reports, 'compare', a, b],
    queryFn: () => reportsApi.compare(a, b),
  });
  const cur = user.base_currency;
  const loc = user.locale;

  return (
    <Card className="mt-4">
      <CardHeader title="Compare two months" description="Changes show the second month relative to the first." />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <label className="text-sm">
          <span className="mb-1 block font-medium text-ink-2">First month</span>
          <Input type="month" value={monthA} onChange={(e) => e.target.value && setMonthA(e.target.value)} className="w-44" />
        </label>
        <label className="text-sm">
          <span className="mb-1 block font-medium text-ink-2">Second month</span>
          <Input type="month" value={monthB} onChange={(e) => e.target.value && setMonthB(e.target.value)} className="w-44" />
        </label>
      </div>
      {data.isError ? (
        <ErrorState error={data.error} onRetry={() => void data.refetch()} />
      ) : data.isPending ? (
        <Skeleton className="h-48" />
      ) : (
        <>
          {data.data.notes.length > 0 && (
            <ul className="mb-3 list-disc pl-5 text-sm text-ink-2">
              {data.data.notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          )}
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-sm">
              <caption className="sr-only">Month comparison</caption>
              <thead className="text-left text-xs text-ink-3">
                <tr>
                  <th scope="col" className="pb-2 font-medium">Metric</th>
                  <th scope="col" className="pb-2 text-right font-medium">{formatRange(a, loc)}</th>
                  <th scope="col" className="pb-2 text-right font-medium">{formatRange(b, loc)}</th>
                  <th scope="col" className="pb-2 text-right font-medium">Change</th>
                </tr>
              </thead>
              <tbody>
                {(
                  [
                    ['Income', 'income', 'income_change', 'up'],
                    ['Expenses', 'expense', 'expense_change', 'down'],
                    ['Net cash flow', 'net', 'net_change', 'up'],
                  ] as const
                ).map(([label, key, changeKey, good]) => (
                  <tr key={key} className="border-t border-line font-medium">
                    <th scope="row" className="py-2 text-left">{label}</th>
                    <td className="py-2 text-right tabular-nums">{formatMoney(data.data.a[key], cur, loc)}</td>
                    <td className="py-2 text-right tabular-nums">{formatMoney(data.data.b[key], cur, loc)}</td>
                    <ChangeCell change={data.data[changeKey]} goodWhen={good} currency={cur} locale={loc} />
                  </tr>
                ))}
                <tr className="border-t border-line text-ink-2">
                  <th scope="row" className="py-2 text-left font-normal">Average daily spending</th>
                  <td className="py-2 text-right tabular-nums">{formatMoney(data.data.average_daily_expense_a, cur, loc)}</td>
                  <td className="py-2 text-right tabular-nums">{formatMoney(data.data.average_daily_expense_b, cur, loc)}</td>
                  <td />
                </tr>
                {data.data.budget_a?.overall && data.data.budget_b?.overall && (
                  <tr className="border-t border-line text-ink-2">
                    <th scope="row" className="py-2 text-left font-normal">Overall budget used</th>
                    <td className="py-2 text-right">{formatPercent(data.data.budget_a.overall.percent_used, loc)}</td>
                    <td className="py-2 text-right">{formatPercent(data.data.budget_b.overall.percent_used, loc)}</td>
                    <td />
                  </tr>
                )}
                {data.data.categories.map((c) => (
                  <tr key={c.category.id} className="border-t border-line">
                    <th scope="row" className="py-2 text-left font-normal">
                      <span className="flex items-center gap-2">
                        <CategoryDot color={c.category.color} />
                        {c.category.name}
                        {c.only_in && (
                          <span className="text-xs text-ink-3">only in {c.only_in === 'a' ? 'first' : 'second'} month</span>
                        )}
                      </span>
                    </th>
                    <td className="py-2 text-right tabular-nums">{formatMoney(c.a, cur, loc)}</td>
                    <td className="py-2 text-right tabular-nums">{formatMoney(c.b, cur, loc)}</td>
                    <ChangeCell change={c.change} goodWhen="down" currency={cur} locale={loc} />
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Card>
  );
}
