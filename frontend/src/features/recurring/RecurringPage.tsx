import { useEffect, useState } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Pause, Pencil, Play, Plus, RefreshCw, Square, Trash2 } from 'lucide-react';
import { recurringApi } from '@/api/endpoints';
import { invalidateFinancialData, qk } from '@/api/queryKeys';
import type { Frequency, RecurringRule, TxType } from '@/api/types';
import { Button } from '@/components/ui/Button';
import { Card, CardHeader, PageHeader } from '@/components/ui/Card';
import { ConfirmDialog, Dialog } from '@/components/ui/Dialog';
import { DatePicker } from '@/components/ui/DatePicker';
import { Field, Input, Select } from '@/components/ui/Field';
import { Amount, Badge, CategoryDot } from '@/components/ui/Misc';
import { EmptyState, ErrorState, Skeleton, errorMessage } from '@/components/ui/States';
import { useToast } from '@/components/ui/Toast';
import { useUser } from '@/features/auth/AuthProvider';
import { useCategories } from '@/features/categories/useCategories';
import { formatDate, isISODate, todayInTimeZone } from '@/lib/dates';
import { isPositiveAmount, normaliseAmountInput } from '@/lib/money';

const FREQ_LABEL: Record<Frequency, [string, string]> = {
  daily: ['day', 'days'],
  weekly: ['week', 'weeks'],
  monthly: ['month', 'months'],
  yearly: ['year', 'years'],
};

export function describeSchedule(frequency: Frequency, interval: number): string {
  const [one, many] = FREQ_LABEL[frequency];
  return interval === 1 ? `Every ${one}` : `Every ${interval} ${many}`;
}

const ruleSchema = z
  .object({
    type: z.enum(['income', 'expense']),
    amount: z
      .string()
      .trim()
      .refine((v) => isPositiveAmount(normaliseAmountInput(v)), 'Enter an amount greater than zero'),
    category_id: z.string().min(1, 'Choose a category'),
    description: z.string().trim().max(255),
    frequency: z.enum(['daily', 'weekly', 'monthly', 'yearly']),
    interval_count: z.coerce.number().int().min(1).max(365),
    start_date: z.string().refine(isISODate, 'Choose a start date'),
    end_date: z.string().refine((v) => v === '' || isISODate(v), 'Choose a valid date'),
  })
  .refine((v) => v.end_date === '' || v.end_date >= v.start_date, {
    path: ['end_date'],
    message: 'End date must be on or after the start date',
  });
type RuleValues = z.infer<typeof ruleSchema>;

function RuleDialog({ open, onClose, rule }: { open: boolean; onClose: () => void; rule: RecurringRule | null }) {
  const user = useUser();
  const client = useQueryClient();
  const { notify } = useToast();
  const categories = useCategories();
  const [error, setError] = useState<unknown>(null);
  const form = useForm<RuleValues>({ resolver: zodResolver(ruleSchema) });
  const type = form.watch('type');

  useEffect(() => {
    if (!open) return;
    setError(null);
    form.reset(
      rule
        ? {
            type: rule.type,
            amount: rule.amount,
            category_id: rule.category.id,
            description: rule.description ?? '',
            frequency: rule.frequency,
            interval_count: rule.interval_count,
            start_date: rule.start_date,
            end_date: rule.end_date ?? '',
          }
        : {
            type: 'expense',
            amount: '',
            category_id: '',
            description: '',
            frequency: 'monthly',
            interval_count: 1,
            start_date: todayInTimeZone(user.timezone),
            end_date: '',
          },
    );
  }, [open, rule, user.timezone, form]);

  const save = useMutation({
    mutationFn: (v: RuleValues) => {
      const base = {
        amount: normaliseAmountInput(v.amount) as string,
        category_id: v.category_id,
        description: v.description || null,
        frequency: v.frequency,
        interval_count: v.interval_count,
        start_date: v.start_date,
      };
      if (rule) {
        return recurringApi.update(rule.id, {
          ...base,
          ...(v.end_date ? { end_date: v.end_date } : { clear_end_date: true }),
        });
      }
      return recurringApi.create({ ...base, type: v.type as TxType, end_date: v.end_date || null });
    },
    onSuccess: async () => {
      await invalidateFinancialData(client);
      notify(rule ? 'Recurring item updated' : 'Recurring item created');
      onClose();
    },
    onError: setError,
  });
  const { errors } = form.formState;
  const options = (categories.data ?? []).filter(
    (c) => c.kind === type && (c.is_active || c.id === rule?.category.id),
  );

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={rule ? 'Edit recurring item' : 'New recurring item'}
      description={
        rule
          ? 'Changes apply to future occurrences only. Transactions already created stay as they are.'
          : 'Nothing is back-dated: the first transaction is created on the first scheduled date from today.'
      }
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" form="rule-form" loading={save.isPending}>
            {rule ? 'Save changes' : 'Create recurring item'}
          </Button>
        </>
      }
    >
      <form id="rule-form" noValidate className="grid gap-4 sm:grid-cols-2" onSubmit={form.handleSubmit((v) => save.mutate(v))}>
        {Boolean(error) && (
          <div className="sm:col-span-2">
            <ErrorState error={error} />
          </div>
        )}
        {rule ? (
          <div className="flex flex-col gap-1.5">
            <span className="text-sm font-medium text-ink-2">Type</span>
            <span className="flex h-10 items-center text-sm">
              {rule.type === 'income' ? 'Income' : 'Expense'} (cannot be changed)
            </span>
          </div>
        ) : (
          <Field label="Type">
            {(p) => (
              <Select {...p} {...form.register('type', { onChange: () => form.setValue('category_id', '') })}>
                <option value="expense">Expense</option>
                <option value="income">Income</option>
              </Select>
            )}
          </Field>
        )}
        <Field label={`Amount (${user.base_currency})`} error={errors.amount?.message}>
          {(p) => <Input inputMode="decimal" {...p} {...form.register('amount')} />}
        </Field>
        <Field label="Category" error={errors.category_id?.message}>
          {(p) => (
            <Select {...p} {...form.register('category_id')}>
              <option value="">Choose a category</option>
              {options.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Description" error={errors.description?.message}>
          {(p) => <Input placeholder="e.g. Rent" {...p} {...form.register('description')} />}
        </Field>
        <Field label="Repeats">
          {(p) => (
            <Select {...p} {...form.register('frequency')}>
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
              <option value="yearly">Yearly</option>
            </Select>
          )}
        </Field>
        <Field label="Every" hint="1 = every period, 2 = every other period" error={errors.interval_count?.message}>
          {(p) => <Input type="number" min={1} max={365} {...p} {...form.register('interval_count')} />}
        </Field>
        <Field label="Start date" error={errors.start_date?.message} hint="Monthly items on the 29th–31st fall on the last day of shorter months.">
          {(p) => (
            <Controller
              control={form.control}
              name="start_date"
              render={({ field }) => <DatePicker {...p} value={field.value} locale={user.locale} onChange={(v) => field.onChange(v ?? '')} />}
            />
          )}
        </Field>
        <Field label="End date (optional)" error={errors.end_date?.message}>
          {(p) => (
            <Controller
              control={form.control}
              name="end_date"
              render={({ field }) => (
                <DatePicker {...p} allowClear value={field.value || null} locale={user.locale} onChange={(v) => field.onChange(v ?? '')} />
              )}
            />
          )}
        </Field>
      </form>
    </Dialog>
  );
}

const STATUS_TONE = { active: 'income', paused: 'warn', ended: 'neutral' } as const;

export function RecurringPage() {
  const user = useUser();
  const client = useQueryClient();
  const { notify } = useToast();
  const rules = useQuery({ queryKey: qk.recurring, queryFn: recurringApi.list });
  const upcoming = useQuery({ queryKey: [...qk.recurring, 'upcoming'], queryFn: () => recurringApi.upcoming(60) });
  const [dialog, setDialog] = useState<{ open: boolean; rule: RecurringRule | null }>({ open: false, rule: null });
  const [deleting, setDeleting] = useState<RecurringRule | null>(null);

  const act = useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'pause' | 'resume' | 'cancel' | 'delete' }) =>
      action === 'delete' ? recurringApi.remove(id) : recurringApi[action](id),
    onSuccess: async (_d, vars) => {
      await invalidateFinancialData(client);
      notify({ pause: 'Paused', resume: 'Resumed', cancel: 'Stopped future occurrences', delete: 'Deleted' }[vars.action]);
      setDeleting(null);
    },
    onError: (e) => notify(errorMessage(e), 'error'),
  });
  const process = useMutation({
    mutationFn: recurringApi.processNow,
    onSuccess: async (r) => {
      await invalidateFinancialData(client);
      notify(r.generated ? `Created ${r.generated} due transaction${r.generated === 1 ? '' : 's'}` : 'Nothing was due');
    },
    onError: (e) => notify(errorMessage(e), 'error'),
  });

  return (
    <>
      <PageHeader
        title="Recurring"
        description="Rent, salary, subscriptions and other repeating items. Due items are created automatically by the scheduler; you can also run it now. Running it twice never creates duplicates."
        actions={
          <>
            <Button onClick={() => process.mutate()} loading={process.isPending}>
              <RefreshCw className="size-4" aria-hidden /> Create due now
            </Button>
            <Button variant="primary" onClick={() => setDialog({ open: true, rule: null })}>
              <Plus className="size-4" aria-hidden /> New recurring item
            </Button>
          </>
        }
      />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          {rules.isError ? (
            <ErrorState error={rules.error} onRetry={() => void rules.refetch()} />
          ) : rules.isPending ? (
            <Skeleton className="h-48" />
          ) : rules.data.length === 0 ? (
            <EmptyState
              title="No recurring items yet"
              description="Add things that repeat on a schedule so they appear in “Coming up” and get recorded automatically."
              action={
                <Button variant="primary" onClick={() => setDialog({ open: true, rule: null })}>
                  <Plus className="size-4" aria-hidden /> New recurring item
                </Button>
              }
            />
          ) : (
            <ul className="flex flex-col gap-3">
              {rules.data.map((r) => (
                <li key={r.id} className="rounded-xl border border-line bg-surface p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="flex items-center gap-2 font-medium">
                        <CategoryDot color={r.category.color} />
                        {r.description || r.category.name}
                        <Badge tone={STATUS_TONE[r.status]}>{r.status}</Badge>
                      </p>
                      <p className="mt-1 text-sm text-ink-2">
                        {describeSchedule(r.frequency, r.interval_count)} from {formatDate(r.start_date, user.locale)}
                        {r.end_date ? ` until ${formatDate(r.end_date, user.locale)}` : ''}
                      </p>
                      <p className="text-sm text-ink-3">
                        {r.next_occurrence ? `Next: ${formatDate(r.next_occurrence, user.locale)}` : 'No further occurrences'}
                      </p>
                    </div>
                    <Amount value={r.amount} currency={r.currency} locale={user.locale} type={r.type} className="text-lg font-semibold" />
                  </div>
                  <div className="mt-3 flex flex-wrap gap-1">
                    {r.status !== 'ended' && (
                      <Button size="sm" variant="ghost" onClick={() => setDialog({ open: true, rule: r })}>
                        <Pencil className="size-4" aria-hidden /> Edit
                      </Button>
                    )}
                    {r.status === 'active' && (
                      <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: r.id, action: 'pause' })}>
                        <Pause className="size-4" aria-hidden /> Pause
                      </Button>
                    )}
                    {r.status === 'paused' && (
                      <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: r.id, action: 'resume' })}>
                        <Play className="size-4" aria-hidden /> Resume
                      </Button>
                    )}
                    {r.status !== 'ended' && (
                      <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: r.id, action: 'cancel' })}>
                        <Square className="size-4" aria-hidden /> Stop future
                      </Button>
                    )}
                    <Button size="sm" variant="ghost" onClick={() => setDeleting(r)}>
                      <Trash2 className="size-4" aria-hidden /> Delete
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
        <Card>
          <CardHeader title="Coming up" description="Next 60 days" />
          {upcoming.isPending ? (
            <Skeleton className="h-32" />
          ) : upcoming.isError ? (
            <ErrorState error={upcoming.error} />
          ) : upcoming.data.length === 0 ? (
            <p className="text-sm text-ink-2">Nothing scheduled.</p>
          ) : (
            <ul className="flex flex-col divide-y divide-line">
              {upcoming.data.map((u) => (
                <li key={`${u.rule_id}-${u.date}`} className="flex justify-between gap-2 py-2 text-sm">
                  <span>
                    <span className="block font-medium">{u.description || u.category.name}</span>
                    <span className="text-xs text-ink-3">{formatDate(u.date, user.locale)}</span>
                  </span>
                  <Amount value={u.amount} currency={u.currency} locale={user.locale} type={u.type} />
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <RuleDialog open={dialog.open} rule={dialog.rule} onClose={() => setDialog({ open: false, rule: null })} />
      <ConfirmDialog
        open={Boolean(deleting)}
        title="Delete this recurring item?"
        message="Future occurrences stop. Transactions it already created are kept."
        confirmLabel="Delete"
        busy={act.isPending}
        onCancel={() => setDeleting(null)}
        onConfirm={() => deleting && act.mutate({ id: deleting.id, action: 'delete' })}
      />
    </>
  );
}
