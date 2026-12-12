import type { QueryClient } from '@tanstack/react-query';

export const qk = {
  session: ['session'] as const,
  categories: ['categories'] as const,
  transactions: ['transactions'] as const,
  dashboard: ['dashboard'] as const,
  reports: ['reports'] as const,
  budgets: ['budgets'] as const,
  recurring: ['recurring'] as const,
  imports: ['imports'] as const,
};

/**
 * Any change to transactions, budgets or recurring rules can move every summary,
 * chart and budget figure, so all derived data is refetched from the server.
 */
export function invalidateFinancialData(client: QueryClient): Promise<unknown> {
  return Promise.all(
    [qk.transactions, qk.dashboard, qk.reports, qk.budgets, qk.recurring, qk.imports].map(
      (queryKey) => client.invalidateQueries({ queryKey }),
    ),
  );
}
