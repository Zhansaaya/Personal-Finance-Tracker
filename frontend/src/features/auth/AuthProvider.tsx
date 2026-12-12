import { createContext, useContext, useEffect, useMemo, type ReactNode } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, setUnauthorizedHandler } from '@/api/client';
import { authApi } from '@/api/endpoints';
import { qk } from '@/api/queryKeys';
import type { SessionInfo, User } from '@/api/types';

interface AuthState {
  user: User | null;
  status: 'loading' | 'authenticated' | 'anonymous' | 'error';
  error: unknown;
  setSession: (session: SessionInfo) => void;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const session = useQuery({
    queryKey: qk.session,
    queryFn: async () => {
      try {
        return await authApi.session();
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) return null;
        throw err;
      }
    },
    staleTime: 5 * 60_000,
    retry: false,
  });

  useEffect(() => {
    // Any 401 from the API means the session ended: drop cached financial data.
    setUnauthorizedHandler(() => {
      client.clear();
      client.setQueryData(qk.session, null);
    });
    return () => setUnauthorizedHandler(null);
  }, [client]);

  const value = useMemo<AuthState>(() => {
    const user = session.data?.user ?? null;
    let status: AuthState['status'] = 'loading';
    if (session.isError) status = 'error';
    else if (session.isSuccess) status = user ? 'authenticated' : 'anonymous';
    return {
      user,
      status,
      error: session.error,
      setSession: (s) => client.setQueryData(qk.session, s),
      signOut: async () => {
        try {
          await authApi.logout();
        } finally {
          client.clear();
          client.setQueryData(qk.session, null);
        }
      },
    };
  }, [session.data, session.isError, session.isSuccess, session.error, client]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}

/** The signed-in user; only call inside protected routes. */
export function useUser(): User {
  const { user } = useAuth();
  if (!user) throw new Error('useUser called without a signed-in user');
  return user;
}
