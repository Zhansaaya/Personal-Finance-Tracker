import type { ReactElement } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { vi } from 'vitest';
import type { Category, SessionInfo, User } from '@/api/types';
import { ToastProvider } from '@/components/ui/Toast';
import { AuthProvider } from '@/features/auth/AuthProvider';

export const testUser: User = {
  id: 'u1',
  email: 'alice@example.com',
  display_name: 'Alice',
  base_currency: 'KZT',
  timezone: 'Asia/Almaty',
  locale: 'en-US',
  created_at: '2026-01-01T00:00:00Z',
};

export const session: SessionInfo = { user: testUser, csrf_token: 'csrf', expires_at: '2099-01-01T00:00:00Z' };

export const categories: Category[] = [
  { id: 'c-food', name: 'Food and groceries', kind: 'expense', color: '#16a34a', icon: null, is_active: true },
  { id: 'c-transport', name: 'Transport', kind: 'expense', color: '#0891b2', icon: null, is_active: true },
  { id: 'c-old', name: 'Old category', kind: 'expense', color: null, icon: null, is_active: false },
  { id: 'c-salary', name: 'Salary', kind: 'income', color: '#059669', icon: null, is_active: true },
];

type Handler = (url: URL, init: RequestInit) => { status?: number; body?: unknown } | undefined;

/**
 * Stub fetch with a list of handlers. Each call is recorded; unmatched requests fail
 * the test with a 599 so missing mocks are obvious.
 */
export function mockApi(handlers: Record<string, Handler | { status?: number; body?: unknown }>) {
  const calls: Array<{ method: string; url: URL; body: unknown }> = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), 'http://localhost');
    const method = (init.method ?? 'GET').toUpperCase();
    const body = typeof init.body === 'string' ? JSON.parse(init.body) : init.body;
    calls.push({ method, url, body });
    const key = `${method} ${url.pathname}`;
    const entry = handlers[key];
    const result = typeof entry === 'function' ? entry(url, init) : entry;
    if (!result) {
      return new Response(JSON.stringify({ error: { code: 'unmocked', message: `Unmocked ${key}`, details: null } }), {
        status: 599,
        headers: { 'Content-Type': 'application/json' },
      });
    }
    const status = result.status ?? 200;
    return new Response(status === 204 ? null : JSON.stringify(result.body ?? {}), {
      status,
      headers: { 'Content-Type': 'application/json' },
    });
  });
  vi.stubGlobal('fetch', fetchMock);
  return { calls, fetchMock };
}

export function renderApp(
  ui: ReactElement,
  { route = '/', path = '*', authenticated = true }: { route?: string; path?: string; authenticated?: boolean } = {},
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  client.setQueryData(['session'], authenticated ? session : null);
  return {
    client,
    ...render(
      <QueryClientProvider client={client}>
        <ToastProvider>
          <MemoryRouter initialEntries={[route]}>
            <AuthProvider>
              <Routes>
                <Route path={path} element={ui} />
                <Route path="/login" element={<p>Login screen</p>} />
              </Routes>
            </AuthProvider>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>,
    ),
  };
}
