import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Copy, Download, Pencil, Plus, Trash2 } from 'lucide-react';
import { downloadFile } from '@/api/client';
import { budgetsApi } from '@/api/endpoints';
import { invalidateFinancialData, qk } from '@/api/queryKeys';
import type { BudgetLine } from '@/api/types';
import { BudgetVsActualChart } from '@/components/charts/Charts';
import { Button } from '@/components/ui/Button';
import { Card, CardHeader, PageHeader } from '@/components/ui/Card';
import { ConfirmDialog, Dialog } from '@/components/ui/Dialog';
import { Field, Input, Select } from '@/components/ui/Field';
import { BudgetStatusBadge, CategoryDot, ProgressBar } from '@/components/ui/Misc';
import { EmptyState, ErrorState, Skeleton, errorMessage } from '@/components/ui/States';
import { useToast } from '@/components/ui/Toast';
import { useUser } from '@/features/auth/AuthProvider';
import { useCategories } from '@/features/categories/useCategories';
import { formatMonth, monthKey, shiftMonth, todayInTimeZone } from '@/lib/dates';
import { formatMoney, formatPercent, normaliseAmountInput } from '@/lib/money';

const budgetSchema = z.object({
  category_id: z.string(),
  amount: z
    .string()
    .trim()
    .refine((v) => normaliseAmountInput(v) !== null, 'Use a number with up to 2 decimals'),
  warn_threshold_pct: z.coerce.number().int().min(1, 'Between 1 and 100').max(100, 'Between 1 and 100'),
});
type BudgetValues = z.infer<typeof budgetSchema>;

function BudgetDialog({
  open,
  onClose,
  month,
  editing,
  usedCategoryIds,
  hasOverall,
}: {
  open: boolean;
  onClose: () => void;
  month: string;
  editing: BudgetLine | null;
  usedCategoryIds: Set<string>;
  hasOverall: boolean;
}) {
  const user = useUser();
  const client = useQueryClient();
  const { notify } = useToast();
  const categories = useCategories();
  const [error, setError] = useState<unknown>(null);
  const form = useForm<BudgetValues>({
    resolver: zodResolver(budgetSchema),
    defaultValues: { category_id: '', amount: '', warn_threshold_pct: 80 },
  });
  useEffect(() => {
    if (!open) return;
    setError(null);
    form.reset({
      category_id: editing?.category?.id ?? (hasOverall ? '' : 'overall'),
      amount: editing?.amount ?? '',
      warn_threshold_pct: editing?.warn_threshold_pct ?? 80,
    });
  }, [open, editing, hasOverall, form]);

  const save = useMutation({
    mutationFn: async (v: BudgetValues) => {
      const amount = normaliseAmountInput(v.amount) ?? '0.00';
      if (editing) {
        return budgetsApi.update(editing.id, { amount, warn_threshold_pct: v.warn_threshold_pct });
      }
      return budgetsApi.create({
        month,
        category_id: v.category_id === 'overall' ? null : v.category_id,
        amount,
        warn_threshold_pct: v.warn_threshold_pct,
      });
    },
    onSuccess: async () => {
      await invalidateFinancialData(client);
      notify(editing ? 'Budget updated' : 'Budget created');
      onClose();
    },
    onError: setError,
  });

  const options = (categories.data ?? []).filter(
    (c) => c.kind === 'expense' && c.is_active && !usedCategoryIds.has(c.id),
  );
  const { errors } = form.formState;

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={editing ? 'Edit budget' : 'New budget'}
      description={formatMonth(month, user.locale)}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" form="budget-form" loading={save.isPending}>
            {editing ? 'Save changes' : 'Create budget'}
          </Button>
        </>
      }
    >
      <form
        id="budget-form"
        noValidate
        className="flex flex-col gap-4"
        onSubmit={form.handleSubmit((v) => {
          if (!editing && !v.category_id) {
            form.setError('category_id', { message: 'Choose what this budget covers' });
            return;
          }
          save.mutate(v);
        })}
      >
        {Boolean(error) && <ErrorState error={error} />}
        {!editing && (
          <Field label="Applies to" error={errors.category_id?.message}>
            {(p) => (
              <Select {...p} {...form.register('category_id')}>
                <option value="">Choose…</option>
                {!hasOverall && <option value="overall">All spending (overall budget)</option>}
                {options.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}
        <Field label={`Monthly limit (${user.base_currency})`} error={errors.amount?.message}>
          {(p) => <Input inputMode="decimal" placeholder="0.00" {...p} {...form.register('amount')} />}
        </Field>
        <Field
          label="Warn me at (% of limit)"
          error={errors.warn_threshold_pct?.message}
          hint="The budget shows “Nearing limit” from this point."
        >
          {(p) => <Input type="number" min={1} max={100} {...p} {...form.register('warn_threshold_pct')} />}
        </Field>
      </form>
    </Dialog>
  );
}

export function BudgetsPage() {
  const user = useUser();
  const client = useQueryClient();
  const { notify } = useToast();
  const [params, setParams] = useSearchParams();
  const current = monthKey(todayInTimeZone(user.timezone));
  const month = /^\d{4}-\d{2}$/.test(params.get('month') ?? '') ? (params.get('month') as string) : current;
  const setMonth = (m: string) => setParams({ month: m }, { replace: true });

  const report = useQuery({ queryKey: [...qk.budgets, month], queryFn: () => budgetsApi.month(month) });
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<BudgetLine | null>(null);
  const [deleting, setDeleting] = useState<BudgetLine | null>(null);

  const remove = useMutation({
    mutationFn: (id: string) => budgetsApi.remove(id),
    onSuccess: async () => {
      await invalidateFinancialData(client);
      notify('Budget deleted');
      setDeleting(null);
    },
    onError: (e) => notify(errorMessage(e), 'error'),
  });
  const copy = useMutation({
    mutationFn: () => budgetsApi.copy(shiftMonth(month, -1), month),
    onSuccess: async () => {
      await invalidateFinancialData(client);
      notify('Copied budgets from the previous month');
    },
    onError: (e) => notify(errorMessage(e), 'error'),
  });

  const lines = report.data ? [...(report.data.overall ? [report.data.overall] : []), ...report.data.categories] : [];
  const warnings = lines.filter((l) => l.status !== 'within');

  return (
    <>
      <PageHeader
        title="Budgets"
        description="Monthly limits for all spending or individual categories. Only expenses count; income never reduces a budget."
        actions={
          <>
            <Button onClick={() => void downloadFile('/exports/budget-report.csv', { month }).catch((e) => notify(errorMessage(e), 'error'))}>
              <Download className="size-4" aria-hidden /> Export
            </Button>
            <Button variant="primary" onClick={() => { setEditing(null); setDialogOpen(true); }}>
              <Plus className="size-4" aria-hidden /> New budget
            </Button>
          </>
        }
      />
      <div className="mb-5 flex flex-wrap items-center gap-2">
        <div className="flex items-center rounded-md border border-line bg-surface">
          <Button variant="ghost" size="sm" aria-label="Previous month" onClick={() => setMonth(shiftMonth(month, -1))}>
            <ChevronLeft className="size-4" aria-hidden />
          </Button>
          <span className="min-w-36 px-2 text-center text-sm font-medium" aria-live="polite">
            {formatMonth(month, user.locale)}
          </span>
          <Button variant="ghost" size="sm" aria-label="Next month" onClick={() => setMonth(shiftMonth(month, 1))}>
            <ChevronRight className="size-4" aria-hidden />
          </Button>
        </div>
        {month !== current && (
          <Button size="sm" onClick={() => setMonth(current)}>
            This month
          </Button>
        )}
      </div>

      {report.isError ? (
        <ErrorState error={report.error} onRetry={() => void report.refetch()} />
      ) : report.isPending ? (
        <Skeleton className="h-64" />
      ) : lines.length === 0 ? (
        <EmptyState
          title={`No budgets for ${formatMonth(month, user.locale)}`}
          description="Create an overall limit, set limits per category, or copy last month’s budgets."
          action={
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" onClick={() => { setEditing(null); setDialogOpen(true); }}>
                <Plus className="size-4" aria-hidden /> New budget
              </Button>
              <Button onClick={() => copy.mutate()} loading={copy.isPending}>
                <Copy className="size-4" aria-hidden /> Copy from {formatMonth(shiftMonth(month, -1), user.locale)}
              </Button>
            </div>
          }
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-5">
          {warnings.length > 0 && (
            <div role="status" className="rounded-lg border border-warn/40 bg-warn-soft px-4 py-3 text-sm lg:col-span-5">
              {warnings.map((w) => (
                <p key={w.id}>
                  <strong>{w.category?.name ?? 'Overall budget'}</strong>{' '}
                  {w.status === 'exceeded'
                    ? `is over its limit by ${formatMoney(w.remaining.replace('-', ''), w.currency, user.locale)}.`
                    : `has used ${formatPercent(w.percent_used, user.locale)} of its limit.`}
                </p>
              ))}
            </div>
          )}
          <Card className="lg:col-span-3">
            <CardHeader
              title="Limits"
              description={`Spent this month: ${formatMoney(report.data.total_spent, report.data.currency, user.locale)} · Not covered by a category budget: ${formatMoney(report.data.unbudgeted_spending, report.data.currency, user.locale)}`}
            />
            <ul className="flex flex-col divide-y divide-line">
              {lines.map((l) => (
                <li key={l.id} className="py-4 first:pt-0">
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                    <span className="flex items-center gap-2 font-medium">
                      {l.category && <CategoryDot color={l.category.color} />}
                      {l.category?.name ?? 'Overall (all spending)'}
                    </span>
                    <span className="flex items-center gap-1">
                      <BudgetStatusBadge status={l.status} />
                      <Button variant="ghost" size="sm" aria-label={`Edit ${l.category?.name ?? 'overall'} budget`} onClick={() => { setEditing(l); setDialogOpen(true); }}>
                        <Pencil className="size-4" aria-hidden />
                      </Button>
                      <Button variant="ghost" size="sm" aria-label={`Delete ${l.category?.name ?? 'overall'} budget`} onClick={() => setDeleting(l)}>
                        <Trash2 className="size-4" aria-hidden />
                      </Button>
                    </span>
                  </div>
                  <ProgressBar percent={l.percent_used} status={l.status} threshold={l.warn_threshold_pct} label={`${l.category?.name ?? 'Overall'} budget`} />
                  <div className="mt-1.5 flex flex-wrap justify-between gap-2 text-xs text-ink-3 tabular-nums">
                    <span>
                      {formatMoney(l.spent, l.currency, user.locale)} of {formatMoney(l.amount, l.currency, user.locale)}
                      {l.percent_used !== null && ` · ${formatPercent(l.percent_used, user.locale)}`}
                    </span>
                    <span className={l.status === 'exceeded' ? 'text-danger' : undefined}>
                      {l.status === 'exceeded' ? 'Over by ' : 'Left: '}
                      {formatMoney(l.remaining.replace('-', ''), l.currency, user.locale)}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          </Card>
          <Card className="lg:col-span-2">
            <CardHeader title="Budget vs actual" />
            <BudgetVsActualChart lines={lines} currency={report.data.currency} locale={user.locale} />
          </Card>
        </div>
      )}

      <BudgetDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        month={month}
        editing={editing}
        hasOverall={Boolean(report.data?.overall)}
        usedCategoryIds={new Set(report.data?.categories.map((c) => c.category?.id ?? '') ?? [])}
      />
      <ConfirmDialog
        open={Boolean(deleting)}
        title="Delete this budget?"
        message="The limit is removed for this month only. Your transactions are not affected."
        confirmLabel="Delete budget"
        busy={remove.isPending}
        onCancel={() => setDeleting(null)}
        onConfirm={() => deleting && remove.mutate(deleting.id)}
      />
    </>
  );
}

