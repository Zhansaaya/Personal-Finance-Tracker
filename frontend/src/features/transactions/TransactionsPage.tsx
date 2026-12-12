import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, Pencil, Plus, Search, Trash2 } from 'lucide-react';
import { downloadFile } from '@/api/client';
import { transactionsApi } from '@/api/endpoints';
import { invalidateFinancialData, qk } from '@/api/queryKeys';
import type { Transaction, TransactionQuery, TxType } from '@/api/types';
import { PeriodPicker, usePeriod } from '@/components/PeriodPicker';
import { Button } from '@/components/ui/Button';
import { PageHeader } from '@/components/ui/Card';
import { ConfirmDialog } from '@/components/ui/Dialog';
import { Input, Select } from '@/components/ui/Field';
import { Amount, Badge, CategoryDot, Pagination } from '@/components/ui/Misc';
import { EmptyState, ErrorState, Skeleton, errorMessage } from '@/components/ui/States';
import { useToast } from '@/components/ui/Toast';
import { useUser } from '@/features/auth/AuthProvider';
import { useCategories } from '@/features/categories/useCategories';
import { formatDate } from '@/lib/dates';
import { normaliseAmountInput } from '@/lib/money';
import { TransactionForm } from './TransactionForm';

const PAGE_SIZE = 25;

function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export function TransactionsPage() {
  const user = useUser();
  const client = useQueryClient();
  const { notify } = useToast();
  const categories = useCategories();
  const [range, setRange] = usePeriod();
  const [params, setParams] = useSearchParams();

  const type = (params.get('type') as TxType | null) ?? undefined;
  const categoryId = params.get('category') ?? '';
  const sort = (params.get('sort') as TransactionQuery['sort']) ?? 'date';
  const order = (params.get('order') as TransactionQuery['order']) ?? 'desc';
  const page = Math.max(1, Number(params.get('page') ?? 1) || 1);
  const [searchText, setSearchText] = useState(params.get('q') ?? '');
  const [minText, setMinText] = useState(params.get('min') ?? '');
  const [maxText, setMaxText] = useState(params.get('max') ?? '');
  const search = useDebounced(searchText.trim());
  const minAmount = normaliseAmountInput(useDebounced(minText)) ?? undefined;
  const maxAmount = normaliseAmountInput(useDebounced(maxText)) ?? undefined;

  const setParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== 'page') next.delete('page');
    setParams(next, { replace: true });
  };

  useEffect(() => {
    const next = new URLSearchParams(params);
    const sync = (key: string, value: string | undefined) =>
      value ? next.set(key, value) : next.delete(key);
    sync('q', search || undefined);
    sync('min', minAmount);
    sync('max', maxAmount);
    if (next.toString() !== params.toString()) {
      next.delete('page');
      setParams(next, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search, minAmount, maxAmount]);

  const query: TransactionQuery = useMemo(
    () => ({
      start: range.start,
      end: range.end,
      type,
      category_id: categoryId ? [categoryId] : undefined,
      search: search || undefined,
      min_amount: minAmount,
      max_amount: maxAmount,
      sort,
      order,
      page,
      page_size: PAGE_SIZE,
    }),
    [range, type, categoryId, search, minAmount, maxAmount, sort, order, page],
  );

  const list = useQuery({
    queryKey: [...qk.transactions, query],
    queryFn: () => transactionsApi.list(query),
    placeholderData: keepPreviousData,
  });

  const [editing, setEditing] = useState<Transaction | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [deleting, setDeleting] = useState<Transaction | null>(null);

  const remove = useMutation({
    mutationFn: (id: string) => transactionsApi.remove(id),
    onSuccess: async () => {
      await invalidateFinancialData(client);
      notify('Transaction deleted');
      setDeleting(null);
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  const exportCsv = async () => {
    try {
      const name = await downloadFile('/exports/transactions.csv', {
        start: range.start,
        end: range.end,
        type,
        category_id: categoryId ? [categoryId] : undefined,
        search: search || undefined,
        min_amount: minAmount,
        max_amount: maxAmount,
      });
      notify(`Exported ${name}`);
    } catch (err) {
      notify(errorMessage(err), 'error');
    }
  };

  const toggleSort = (field: 'date' | 'amount') => {
    const next = new URLSearchParams(params);
    if (sort === field) next.set('order', order === 'desc' ? 'asc' : 'desc');
    else {
      next.set('sort', field);
      next.set('order', 'desc');
    }
    next.delete('page');
    setParams(next, { replace: true });
  };
  const ariaSort = (field: string) =>
    sort === field ? (order === 'asc' ? 'ascending' : 'descending') : 'none';

  const filtersActive = Boolean(type || categoryId || search || minAmount || maxAmount);

  return (
    <>
      <PageHeader
        title="Transactions"
        description="Every income and expense you have recorded."
        actions={
          <>
            <Button onClick={exportCsv}>
              <Download className="size-4" aria-hidden /> Export CSV
            </Button>
            <Button
              variant="primary"
              onClick={() => {
                setEditing(null);
                setFormOpen(true);
              }}
            >
              <Plus className="size-4" aria-hidden /> Add transaction
            </Button>
          </>
        }
      />

      <div className="mb-4 flex flex-col gap-3">
        <PeriodPicker range={range} onChange={setRange} />
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1.4fr_1fr_1fr]">
          <label className="relative">
            <span className="sr-only">Search description, payee or notes</span>
            <Search className="pointer-events-none absolute top-3 left-3 size-4 text-ink-3" aria-hidden />
            <Input
              type="search"
              placeholder="Search description, payee, notes"
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              className="pl-9"
            />
          </label>
          <label>
            <span className="sr-only">Type</span>
            <Select value={type ?? ''} onChange={(e) => setParam('type', e.target.value || null)}>
              <option value="">All types</option>
              <option value="expense">Expenses</option>
              <option value="income">Income</option>
            </Select>
          </label>
          <label>
            <span className="sr-only">Category</span>
            <Select value={categoryId} onChange={(e) => setParam('category', e.target.value || null)}>
              <option value="">All categories</option>
              {(categories.data ?? [])
                .filter((c) => !type || c.kind === type)
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                    {c.is_active ? '' : ' (inactive)'}
                  </option>
                ))}
            </Select>
          </label>
          <label>
            <span className="sr-only">Minimum amount</span>
            <Input inputMode="decimal" placeholder="Min amount" value={minText} onChange={(e) => setMinText(e.target.value)} />
          </label>
          <label>
            <span className="sr-only">Maximum amount</span>
            <Input inputMode="decimal" placeholder="Max amount" value={maxText} onChange={(e) => setMaxText(e.target.value)} />
          </label>
        </div>
      </div>

      {list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.isPending ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} className="h-12 w-full" />
          ))}
        </div>
      ) : list.data.items.length === 0 ? (
        <EmptyState
          title={filtersActive ? 'No transactions match these filters' : 'No transactions in this period'}
          description={
            filtersActive
              ? 'Try a wider date range or clear some filters.'
              : 'Add your first income or expense, or import a CSV from your bank.'
          }
          action={
            <Button variant="primary" onClick={() => setFormOpen(true)}>
              <Plus className="size-4" aria-hidden /> Add transaction
            </Button>
          }
        />
      ) : (
        <div className="overflow-hidden rounded-xl border border-line bg-surface">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm">
              <caption className="sr-only">Transactions</caption>
              <thead className="border-b border-line bg-surface-2/60 text-left text-xs text-ink-3">
                <tr>
                  <th scope="col" aria-sort={ariaSort('date')} className="px-4 py-2.5 font-medium">
                    <button type="button" onClick={() => toggleSort('date')} className="hover:text-ink">
                      Date
                    </button>
                  </th>
                  <th scope="col" className="px-4 py-2.5 font-medium">Description</th>
                  <th scope="col" className="px-4 py-2.5 font-medium">Category</th>
                  <th scope="col" aria-sort={ariaSort('amount')} className="px-4 py-2.5 text-right font-medium">
                    <button type="button" onClick={() => toggleSort('amount')} className="hover:text-ink">
                      Amount
                    </button>
                  </th>
                  <th scope="col" className="w-24 px-4 py-2.5">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody className={list.isPlaceholderData ? 'opacity-60' : undefined}>
                {list.data.items.map((t) => (
                  <tr key={t.id} className="border-b border-line last:border-0 hover:bg-surface-2/50">
                    <td className="px-4 py-3 whitespace-nowrap text-ink-2">
                      {formatDate(t.transaction_date, user.locale)}
                    </td>
                    <td className="px-4 py-3">
                      <p className="font-medium text-ink">{t.description || t.payee || '—'}</p>
                      {t.description && t.payee && <p className="text-xs text-ink-3">{t.payee}</p>}
                      <div className="mt-0.5 flex gap-1">
                        {t.recurring_rule_id && <Badge tone="accent">Recurring</Badge>}
                        {t.import_job_id && <Badge>Imported</Badge>}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <span className="inline-flex items-center gap-2">
                        <CategoryDot color={t.category.color} />
                        {t.category.name}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right font-medium whitespace-nowrap">
                      <Amount value={t.amount} currency={t.currency} locale={user.locale} type={t.type} />
                    </td>
                    <td className="px-2 py-3 text-right whitespace-nowrap">
                      <Button
                        variant="ghost"
                        size="sm"
                        aria-label={`Edit ${t.description ?? 'transaction'}`}
                        onClick={() => {
                          setEditing(t);
                          setFormOpen(true);
                        }}
                      >
                        <Pencil className="size-4" aria-hidden />
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        aria-label={`Delete ${t.description ?? 'transaction'}`}
                        onClick={() => setDeleting(t)}
                      >
                        <Trash2 className="size-4" aria-hidden />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="border-t border-line px-4 py-3">
            <Pagination
              page={page}
              pageSize={PAGE_SIZE}
              total={list.data.total}
              onPage={(p) => setParam('page', String(p))}
            />
          </div>
        </div>
      )}

      <TransactionForm open={formOpen} onClose={() => setFormOpen(false)} transaction={editing} />
      <ConfirmDialog
        open={Boolean(deleting)}
        title="Delete this transaction?"
        message={
          deleting && (
            <>
              <strong className="text-ink">{deleting.description || deleting.category.name}</strong> on{' '}
              {formatDate(deleting.transaction_date, user.locale)} will be removed and every summary
              and budget will be recalculated. This cannot be undone.
            </>
          )
        }
        confirmLabel="Delete transaction"
        busy={remove.isPending}
        onCancel={() => setDeleting(null)}
        onConfirm={() => deleting && remove.mutate(deleting.id)}
      />
    </>
  );
}
