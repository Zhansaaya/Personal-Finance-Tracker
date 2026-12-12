import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { categoriesApi } from '@/api/endpoints';
import { invalidateFinancialData, qk } from '@/api/queryKeys';
import type { Category, TxType } from '@/api/types';
import { Button } from '@/components/ui/Button';
import { Card, CardHeader, PageHeader } from '@/components/ui/Card';
import { Input, Select } from '@/components/ui/Field';
import { Badge, CategoryDot } from '@/components/ui/Misc';
import { ErrorState, Skeleton, errorMessage } from '@/components/ui/States';
import { useToast } from '@/components/ui/Toast';
import { useCategories } from './useCategories';

const PALETTE = ['#16a34a', '#0891b2', '#7c3aed', '#ca8a04', '#db2777', '#dc2626', '#2563eb', '#ea580c', '#4f46e5', '#64748b'];

function CategoryRow({ category }: { category: Category }) {
  const client = useQueryClient();
  const { notify } = useToast();
  const [name, setName] = useState(category.name);
  const update = useMutation({
    mutationFn: (patch: Partial<Pick<Category, 'name' | 'color' | 'is_active'>>) =>
      categoriesApi.update(category.id, patch),
    onSuccess: async (_c, patch) => {
      await client.invalidateQueries({ queryKey: qk.categories });
      await invalidateFinancialData(client);
      if (patch.is_active !== undefined) notify(patch.is_active ? 'Category reactivated' : 'Category deactivated');
      else notify('Category saved');
    },
    onError: (e) => {
      setName(category.name);
      notify(errorMessage(e), 'error');
    },
  });

  return (
    <li className="flex flex-wrap items-center gap-3 py-2.5">
      <label className="relative inline-flex">
        <span className="sr-only">Colour for {category.name}</span>
        <CategoryDot color={category.color} />
        <input
          type="color"
          value={category.color ?? '#64748b'}
          onChange={(e) => update.mutate({ color: e.target.value })}
          className="absolute inset-0 size-full cursor-pointer opacity-0"
        />
      </label>
      <form
        className="min-w-0 flex-1"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim() && name.trim() !== category.name) update.mutate({ name: name.trim() });
        }}
      >
        <label className="sr-only" htmlFor={`cat-${category.id}`}>
          Category name
        </label>
        <Input
          id={`cat-${category.id}`}
          value={name}
          maxLength={60}
          onChange={(e) => setName(e.target.value)}
          onBlur={() => name.trim() && name.trim() !== category.name && update.mutate({ name: name.trim() })}
          className={category.is_active ? 'h-9' : 'h-9 text-ink-3 line-through'}
        />
      </form>
      {!category.is_active && <Badge>Inactive</Badge>}
      <Button size="sm" variant="ghost" onClick={() => update.mutate({ is_active: !category.is_active })}>
        {category.is_active ? 'Deactivate' : 'Reactivate'}
      </Button>
    </li>
  );
}

export function CategoriesPage() {
  const client = useQueryClient();
  const { notify } = useToast();
  const categories = useCategories();
  const [name, setName] = useState('');
  const [kind, setKind] = useState<TxType>('expense');
  const create = useMutation({
    mutationFn: () =>
      categoriesApi.create({ name: name.trim(), kind, color: PALETTE[Math.floor(Math.random() * PALETTE.length)] }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: qk.categories });
      notify('Category added');
      setName('');
    },
    onError: (e) => notify(errorMessage(e), 'error'),
  });

  return (
    <>
      <PageHeader
        title="Categories"
        description="Categories are never deleted. Deactivating one hides it from new transactions while past transactions keep it."
      />
      <Card className="mb-4">
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim()) create.mutate();
          }}
        >
          <label className="min-w-48 flex-1">
            <span className="mb-1.5 block text-sm font-medium text-ink-2">New category</span>
            <Input value={name} maxLength={60} placeholder="e.g. Pets" onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="w-36">
            <span className="mb-1.5 block text-sm font-medium text-ink-2">Type</span>
            <Select value={kind} onChange={(e) => setKind(e.target.value as TxType)}>
              <option value="expense">Expense</option>
              <option value="income">Income</option>
            </Select>
          </label>
          <Button type="submit" variant="primary" loading={create.isPending} disabled={!name.trim()}>
            <Plus className="size-4" aria-hidden /> Add
          </Button>
        </form>
      </Card>
      {categories.isError ? (
        <ErrorState error={categories.error} onRetry={() => void categories.refetch()} />
      ) : categories.isPending ? (
        <Skeleton className="h-64" />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {(['expense', 'income'] as const).map((k) => (
            <Card key={k}>
              <CardHeader title={k === 'expense' ? 'Expense categories' : 'Income categories'} />
              <ul className="divide-y divide-line">
                {categories.data
                  .filter((c) => c.kind === k)
                  .map((c) => (
                    <CategoryRow key={`${c.id}-${c.name}-${c.is_active}`} category={c} />
                  ))}
              </ul>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
