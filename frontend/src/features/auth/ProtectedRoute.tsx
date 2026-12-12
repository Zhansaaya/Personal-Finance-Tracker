import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router';
import { ErrorState, Spinner } from '@/components/ui/States';
import { useAuth } from './AuthProvider';

/**
 * Client-side gate for a better experience only. Every API endpoint enforces
 * authentication and ownership on the server regardless of this component.
 */
export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { status, error } = useAuth();
  const location = useLocation();
  if (status === 'loading') {
    return (
      <div className="grid min-h-dvh place-items-center">
        <Spinner label="Checking your session" />
      </div>
    );
  }
  if (status === 'error') {
    return (
      <div className="mx-auto max-w-md p-6">
        <ErrorState error={error} onRetry={() => window.location.reload()} />
      </div>
    );
  }
  if (status === 'anonymous') {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <>{children}</>;
}

export function PublicOnlyRoute({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  if (status === 'authenticated') return <Navigate to="/" replace />;
  return <>{children}</>;
}
