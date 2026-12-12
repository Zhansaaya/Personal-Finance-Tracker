import { useQuery } from '@tanstack/react-query';
import { categoriesApi } from '@/api/endpoints';
import { qk } from '@/api/queryKeys';

export function useCategories() {
  return useQuery({ queryKey: qk.categories, queryFn: categoriesApi.list, staleTime: 60_000 });
}
