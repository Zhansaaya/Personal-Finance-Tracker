import type { ReactNode } from 'react';
import { ArrowDownRight, ArrowUpRight, Minus } from 'lucide-react';
import type { BudgetStatus, Change, TxType } from '@/api/types';
import { cn } from '@/lib/cn';
import { formatMoney, formatPercent } from '@/lib/money';

export function Badge({
  tone = 'neutral',
  children,
}: {
  tone?: 'neutral' | 'income' | 'expense' | 'warn' | 'danger' | 'accent';
  children: ReactNode;
}) {
  const tones = {
    neutral: 'bg-surface-2 text-ink-2',
    income: 'bg-income-soft text-income',
    expense: 'bg-expense-soft text-expense',
    warn: 'bg-warn-soft text-warn',
    danger: 'bg-danger/10 text-danger',
    accent: 'bg-accent/10 text-accent',
  } as const;
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium',
        tones[tone],
      )}
    >
      {children}
    </span>
  );
}

export function CategoryDot({ color }: { color: string | null }) {
  return (
    <span
      aria-hidden
      className="inline-block size-2.5 shrink-0 rounded-full"
      style={{ background: color ?? 'var(--ink-3)' }}
    />
  );
}

export function Amount({
  value,
  currency,
  locale,
  type,
  className,
}: {
  value: string;
  currency: string;
  locale?: string;
  type?: TxType;
  className?: string;
}) {
  const sign = type === 'income' ? '+' : type === 'expense' ? '−' : '';
  return (
    <span
      className={cn(
        'tabular-nums',
        type === 'income' && 'text-income',
        type === 'expense' && 'text-ink',
        className,
      )}
    >
      {sign}
      {formatMoney(value, currency, locale)}
    </span>
  );
}

const statusCopy: Record<BudgetStatus, { label: string; tone: 'income' | 'warn' | 'danger' }> = {
  within: { label: 'Within budget', tone: 'income' },
  nearing: { label: 'Nearing limit', tone: 'warn' },
  exceeded: { label: 'Over budget', tone: 'danger' },
};

export function BudgetStatusBadge({ status }: { status: BudgetStatus }) {
  const s = statusCopy[status];
  return <Badge tone={s.tone}>{s.label}</Badge>;
}

export function ProgressBar({
  percent,
  status,
  threshold,
  label,
}: {
  percent: string | null;
  status: BudgetStatus;
  threshold?: number;
  label: string;
}) {
  const value = percent === null ? (status === 'exceeded' ? 100 : 0) : Number(percent);
  const width = Math.min(100, Math.max(0, value));
  const color =
    status === 'exceeded' ? 'bg-danger' : status === 'nearing' ? 'bg-warn' : 'bg-income';
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(width)}
      aria-valuetext={percent === null ? 'No limit set' : `${percent}% used`}
      className="relative h-2 w-full overflow-hidden rounded-full bg-surface-2"
    >
      <div className={cn('h-full rounded-full', color)} style={{ width: `${width}%` }} />
      {threshold !== undefined && threshold < 100 && (
        <div
          aria-hidden
          className="absolute inset-y-0 w-px bg-ink-3/60"
          style={{ left: `${threshold}%` }}
        />
      )}
    </div>
  );
}

/**
 * Shows a period-over-period change. ``goodWhen`` tells whether an increase is
 * favourable (income, net) or unfavourable (spending).
 */
export function ChangeIndicator({
  change,
  currency,
  locale,
  goodWhen,
  hasPrevious,
}: {
  change: Change;
  currency: string;
  locale?: string;
  goodWhen: 'up' | 'down';
  hasPrevious: boolean;
}) {
  if (!hasPrevious) {
    return <span className="text-xs text-ink-3">No data for the previous period</span>;
  }
  const Icon =
    change.direction === 'up' ? ArrowUpRight : change.direction === 'down' ? ArrowDownRight : Minus;
  const good = change.direction === 'flat' ? null : change.direction === goodWhen;
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 text-xs font-medium',
        good === null ? 'text-ink-3' : good ? 'text-income' : 'text-expense',
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {formatMoney(change.absolute, currency, locale, { signed: true })}
      <span className="text-ink-3">
        ({change.percent === null ? 'no baseline' : formatPercent(change.percent, locale)})
      </span>
    </span>
  );
}

export function Pagination({
  page,
  pageSize,
  total,
  onPage,
}: {
  page: number;
  pageSize: number;
  total: number;
  onPage: (page: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  return (
    <nav aria-label="Pagination" className="flex items-center justify-between gap-3 text-sm">
      <span className="text-ink-3">
        {from}–{to} of {total}
      </span>
      <div className="flex gap-2">
        <button
          type="button"
          className="rounded-md border border-line px-3 py-1.5 disabled:opacity-40"
          onClick={() => onPage(page - 1)}
          disabled={page <= 1}
        >
          Previous
        </button>
        <button
          type="button"
          className="rounded-md border border-line px-3 py-1.5 disabled:opacity-40"
          onClick={() => onPage(page + 1)}
          disabled={page >= pages}
        >
          Next
        </button>
      </div>
    </nav>
  );
}
