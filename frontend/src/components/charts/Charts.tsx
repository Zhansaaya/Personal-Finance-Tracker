import type { ReactElement } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { BudgetLine, CashflowPoint, CategoryTotal } from '@/api/types';
import { formatDate } from '@/lib/dates';
import { formatMoney, toChartNumber } from '@/lib/money';
import { useChartColors } from './useChartColors';

interface Common {
  currency: string;
  locale: string;
}

function bucketLabel(p: CashflowPoint, granularity: 'day' | 'week' | 'month', locale: string) {
  if (granularity === 'month') {
    return new Intl.DateTimeFormat(locale, { month: 'short', year: '2-digit' }).format(
      new Date(Number(p.start.slice(0, 4)), Number(p.start.slice(5, 7)) - 1, 1),
    );
  }
  return formatDate(p.start, locale, false);
}

function ChartFrame({ label, height = 260, children }: { label: string; height?: number; children: ReactElement }) {
  return (
    <figure role="img" aria-label={label} className="w-full" style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        {children}
      </ResponsiveContainer>
    </figure>
  );
}

/** Income vs expenses per bucket (grouped bars). */
export function IncomeExpenseChart({
  points,
  granularity,
  currency,
  locale,
}: Common & { points: CashflowPoint[]; granularity: 'day' | 'week' | 'month' }) {
  const c = useChartColors();
  const data = points.map((p) => ({
    label: bucketLabel(p, granularity, locale),
    income: toChartNumber(p.income),
    expense: toChartNumber(p.expense),
  }));
  const money = (v: number) => formatMoney(v, currency, locale);
  return (
    <ChartFrame label="Income versus expenses over time">
      <BarChart data={data} margin={{ top: 8, right: 8, left: 8, bottom: 0 }} barGap={2}>
        <CartesianGrid vertical={false} stroke={c.line} />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fill: c.ink3, fontSize: 12 }} />
        <YAxis
          tickLine={false}
          axisLine={false}
          width={64}
          tick={{ fill: c.ink3, fontSize: 12 }}
          tickFormatter={(v: number) => formatMoney(v, currency, locale, { compact: true })}
        />
        <Tooltip
          formatter={(v) => money(Number(v))}
          contentStyle={{ background: c.surface, border: `1px solid ${c.line}`, borderRadius: 8 }}
          cursor={{ fill: c.line, opacity: 0.4 }}
        />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Bar dataKey="income" name="Income" fill={c.income} radius={[3, 3, 0, 0]} maxBarSize={28} />
        <Bar dataKey="expense" name="Expenses" fill={c.expense} radius={[3, 3, 0, 0]} maxBarSize={28} />
      </BarChart>
    </ChartFrame>
  );
}

/** Net cash flow (income − expenses) per bucket, with a zero line. */
export function CashflowTrendChart({
  points,
  granularity,
  currency,
  locale,
}: Common & { points: CashflowPoint[]; granularity: 'day' | 'week' | 'month' }) {
  const c = useChartColors();
  const data = points.map((p) => ({
    label: bucketLabel(p, granularity, locale),
    net: toChartNumber(p.net),
    expense: toChartNumber(p.expense),
  }));
  return (
    <ChartFrame label="Net cash flow and spending trend">
      <LineChart data={data} margin={{ top: 8, right: 8, left: 8, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke={c.line} />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fill: c.ink3, fontSize: 12 }} />
        <YAxis
          tickLine={false}
          axisLine={false}
          width={64}
          tick={{ fill: c.ink3, fontSize: 12 }}
          tickFormatter={(v: number) => formatMoney(v, currency, locale, { compact: true })}
        />
        <ReferenceLine y={0} stroke={c.ink3} strokeDasharray="4 4" />
        <Tooltip
          formatter={(v) => formatMoney(Number(v), currency, locale)}
          contentStyle={{ background: c.surface, border: `1px solid ${c.line}`, borderRadius: 8 }}
        />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Line type="monotone" dataKey="net" name="Net cash flow" stroke={c.accent} strokeWidth={2} dot={false} />
        <Line type="monotone" dataKey="expense" name="Expenses" stroke={c.expense} strokeWidth={1.5} strokeDasharray="5 3" dot={false} />
      </LineChart>
    </ChartFrame>
  );
}

/** Spending by category as a donut, with an accessible list beside it. */
export function CategoryDonut({ items, currency, locale }: Common & { items: CategoryTotal[] }) {
  const c = useChartColors();
  const data = items.map((i) => ({
    name: i.category.name,
    value: toChartNumber(i.total),
    color: i.category.color ?? c.ink3,
  }));
  return (
    <ChartFrame label="Spending by category" height={240}>
      <PieChart>
        <Pie data={data} dataKey="value" nameKey="name" innerRadius="58%" outerRadius="90%" paddingAngle={1} stroke={c.surface}>
          {data.map((d) => (
            <Cell key={d.name} fill={d.color} />
          ))}
        </Pie>
        <Tooltip
          formatter={(v) => formatMoney(Number(v), currency, locale)}
          contentStyle={{ background: c.surface, border: `1px solid ${c.line}`, borderRadius: 8 }}
        />
      </PieChart>
    </ChartFrame>
  );
}

/** Budget limit vs actual spending per category (horizontal bars). */
export function BudgetVsActualChart({ lines, currency, locale }: Common & { lines: BudgetLine[] }) {
  const c = useChartColors();
  const data = lines.map((l) => ({
    name: l.category?.name ?? 'Overall',
    budget: toChartNumber(l.amount),
    spent: toChartNumber(l.spent),
    over: l.status === 'exceeded',
  }));
  return (
    <ChartFrame label="Budget versus actual spending" height={Math.max(160, data.length * 52)}>
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, left: 8, bottom: 0 }} barGap={2}>
        <CartesianGrid horizontal={false} stroke={c.line} />
        <XAxis
          type="number"
          tickLine={false}
          axisLine={false}
          tick={{ fill: c.ink3, fontSize: 12 }}
          tickFormatter={(v: number) => formatMoney(v, currency, locale, { compact: true })}
        />
        <YAxis type="category" dataKey="name" width={140} tickLine={false} axisLine={false} tick={{ fill: c.ink, fontSize: 12 }} />
        <Tooltip
          formatter={(v) => formatMoney(Number(v), currency, locale)}
          contentStyle={{ background: c.surface, border: `1px solid ${c.line}`, borderRadius: 8 }}
          cursor={{ fill: c.line, opacity: 0.4 }}
        />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Bar dataKey="budget" name="Budget" fill={c.line} radius={[0, 3, 3, 0]} maxBarSize={14} />
        <Bar dataKey="spent" name="Spent" radius={[0, 3, 3, 0]} maxBarSize={14}>
          {data.map((d) => (
            <Cell key={d.name} fill={d.over ? c.danger : c.accent} />
          ))}
        </Bar>
      </BarChart>
    </ChartFrame>
  );
}
