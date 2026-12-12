import { useEffect, useState } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ApiError } from '@/api/client';
import { transactionsApi } from '@/api/endpoints';
import { invalidateFinancialData } from '@/api/queryKeys';
import type { Transaction, TxType } from '@/api/types';
import { Button } from '@/components/ui/Button';
import { DatePicker } from '@/components/ui/DatePicker';
import { Dialog } from '@/components/ui/Dialog';
import { Field, Input, Select, Textarea } from '@/components/ui/Field';
import { ErrorState } from '@/components/ui/States';
import { useToast } from '@/components/ui/Toast';
import { useUser } from '@/features/auth/AuthProvider';
import { useCategories } from '@/features/categories/useCategories';
import { todayInTimeZone } from '@/lib/dates';
import { cn } from '@/lib/cn';
import { toPayload, transactionFormSchema, type TransactionFormValues } from './schema';

interface Props {
  open: boolean;
  onClose: () => void;
  transaction?: Transaction | null;
  defaultType?: TxType;
}

export function TransactionForm({ open, onClose, transaction, defaultType = 'expense' }: Props) {
  const user = useUser();
  const client = useQueryClient();
  const { notify } = useToast();
  const categories = useCategories();
  const [serverError, setServerError] = useState<unknown>(null);
  const editing = Boolean(transaction);

  const form = useForm<TransactionFormValues>({
    resolver: zodResolver(transactionFormSchema),
    defaultValues: blank(defaultType, todayInTimeZone(user.timezone)),
  });
  const { errors, isSubmitting } = form.formState;
  const type = form.watch('type');

  useEffect(() => {
    if (!open) return;
    setServerError(null);
    form.reset(
      transaction
        ? {
            type: transaction.type,
            amount: transaction.amount,
            category_id: transaction.category.id,
            transaction_date: transaction.transaction_date,
            description: transaction.description ?? '',
            payee: transaction.payee ?? '',
            notes: transaction.notes ?? '',
          }
        : blank(defaultType, todayInTimeZone(user.timezone)),
    );
  }, [open, transaction, defaultType, user.timezone, form]);

  const mutation = useMutation({
    mutationFn: (values: TransactionFormValues) =>
      transaction
        ? transactionsApi.update(transaction.id, toPayload(values))
        : transactionsApi.create(toPayload(values)),
    onSuccess: async () => {
      await invalidateFinancialData(client);
      notify(editing ? 'Transaction updated' : 'Transaction added');
      onClose();
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 422) {
        for (const [field, message] of Object.entries(err.fieldErrors())) {
          if (field in transactionFormSchema.shape) {
            form.setError(field as keyof TransactionFormValues, { message });
          }
        }
      }
      setServerError(err);
    },
  });

  const options = (categories.data ?? []).filter(
    (c) => c.kind === type && (c.is_active || c.id === transaction?.category.id),
  );

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={editing ? 'Edit transaction' : 'Add transaction'}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="primary"
            type="submit"
            form="transaction-form"
            loading={isSubmitting || mutation.isPending}
          >
            {editing ? 'Save changes' : 'Add transaction'}
          </Button>
        </>
      }
    >
      <form
        id="transaction-form"
        noValidate
        onSubmit={form.handleSubmit((v) => mutation.mutateAsync(v).catch(() => undefined))}
        className="grid gap-4 sm:grid-cols-2"
      >
        {Boolean(serverError) && (
          <div className="sm:col-span-2">
            <ErrorState error={serverError} />
          </div>
        )}
        <fieldset className="sm:col-span-2">
          <legend className="mb-1.5 text-sm font-medium text-ink-2">Type</legend>
          <div className="inline-flex rounded-md border border-line p-0.5" role="radiogroup">
            {(['expense', 'income'] as const).map((t) => (
              <label
                key={t}
                className={cn(
                  'cursor-pointer rounded px-4 py-1.5 text-sm font-medium has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent',
                  type === t
                    ? t === 'income'
                      ? 'bg-income-soft text-income'
                      : 'bg-expense-soft text-expense'
                    : 'text-ink-2',
                )}
              >
                <input
                  type="radio"
                  value={t}
                  className="sr-only"
                  {...form.register('type', {
                    onChange: () => form.setValue('category_id', ''),
                  })}
                />
                {t === 'expense' ? 'Expense' : 'Income'}
              </label>
            ))}
          </div>
        </fieldset>

        <Field label={`Amount (${user.base_currency})`} error={errors.amount?.message}>
          {(p) => (
            <Input inputMode="decimal" autoComplete="off" placeholder="0.00" {...p} {...form.register('amount')} />
          )}
        </Field>
        <Field label="Date" error={errors.transaction_date?.message}>
          {(p) => (
            <Controller
              control={form.control}
              name="transaction_date"
              render={({ field }) => (
                <DatePicker
                  {...p}
                  value={field.value}
                  locale={user.locale}
                  onChange={(v) => field.onChange(v ?? '')}
                />
              )}
            />
          )}
        </Field>
        <Field label="Category" error={errors.category_id?.message} className="sm:col-span-2">
          {(p) => (
            <Select {...p} {...form.register('category_id')}>
              <option value="">Choose a category</option>
              {options.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                  {!c.is_active ? ' (inactive)' : ''}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Description" error={errors.description?.message}>
          {(p) => <Input placeholder="e.g. Weekly groceries" {...p} {...form.register('description')} />}
        </Field>
        <Field label={type === 'income' ? 'Payer' : 'Payee'} error={errors.payee?.message}>
          {(p) => <Input placeholder="Optional" {...p} {...form.register('payee')} />}
        </Field>
        <Field label="Notes" error={errors.notes?.message} className="sm:col-span-2">
          {(p) => <Textarea placeholder="Optional" {...p} {...form.register('notes')} />}
        </Field>
      </form>
    </Dialog>
  );
}

function blank(type: TxType, today: string): TransactionFormValues {
  return {
    type,
    amount: '',
    category_id: '',
    transaction_date: today,
    description: '',
    payee: '',
    notes: '',
  };
}
