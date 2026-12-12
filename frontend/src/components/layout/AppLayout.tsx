import { useEffect, useState } from 'react';
import { NavLink, Outlet } from 'react-router';
import {
  ArrowLeftRight,
  BarChart3,
  FileUp,
  LayoutDashboard,
  LogOut,
  Moon,
  PiggyBank,
  Repeat,
  Settings,
  Sun,
  Tags,
} from 'lucide-react';
import { useAuth } from '@/features/auth/AuthProvider';
import { cn } from '@/lib/cn';

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/transactions', label: 'Transactions', icon: ArrowLeftRight },
  { to: '/budgets', label: 'Budgets', icon: PiggyBank },
  { to: '/recurring', label: 'Recurring', icon: Repeat },
  { to: '/reports', label: 'Reports', icon: BarChart3 },
  { to: '/categories', label: 'Categories', icon: Tags },
  { to: '/import', label: 'Import', icon: FileUp },
  { to: '/settings', label: 'Settings', icon: Settings },
];
const MOBILE_NAV = NAV.slice(0, 5);

function readTheme(): 'light' | 'dark' {
  try {
    const saved = localStorage.getItem('pft-theme');
    if (saved === 'light' || saved === 'dark') return saved;
  } catch {
    /* storage unavailable */
  }
  return document.documentElement.classList.contains('dark') ? 'dark' : 'light';
}

export function ThemeToggle() {
  const [theme, setTheme] = useState<'light' | 'dark'>(readTheme);
  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
    try {
      localStorage.setItem('pft-theme', theme);
    } catch {
      /* ignore */
    }
  }, [theme]);
  const next = theme === 'dark' ? 'light' : 'dark';
  return (
    <button
      type="button"
      onClick={() => setTheme(next)}
      aria-label={`Switch to ${next} theme`}
      className="inline-flex size-9 items-center justify-center rounded-md text-ink-2 hover:bg-surface-2 hover:text-ink"
    >
      {theme === 'dark' ? <Sun className="size-4" aria-hidden /> : <Moon className="size-4" aria-hidden />}
    </button>
  );
}

export function AppLayout() {
  const { user, signOut } = useAuth();
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[232px_1fr]">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:bg-surface focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <aside className="sticky top-0 hidden h-dvh flex-col border-r border-line bg-surface px-3 py-5 lg:flex">
        <div className="mb-6 flex items-center gap-2 px-2">
          <span aria-hidden className="flex h-5 w-6 flex-col justify-between">
            <span className="h-1 w-full rounded-full bg-income" />
            <span className="h-1 w-2/3 rounded-full bg-expense" />
            <span className="h-1 w-5/6 rounded-full bg-ink-3" />
          </span>
          <span className="text-lg font-semibold tracking-tight">Ledger</span>
        </div>
        <nav aria-label="Main" className="flex flex-1 flex-col gap-0.5">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cn(
                  'flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors',
                  isActive ? 'bg-surface-2 text-ink' : 'text-ink-2 hover:bg-surface-2 hover:text-ink',
                )
              }
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-4 border-t border-line px-2 pt-4">
          <p className="truncate text-sm font-medium">{user?.display_name || user?.email}</p>
          <p className="truncate text-xs text-ink-3">{user?.email}</p>
          <div className="mt-3 flex items-center justify-between">
            <ThemeToggle />
            <button
              type="button"
              onClick={() => void signOut()}
              className="inline-flex items-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-ink-2 hover:bg-surface-2 hover:text-ink"
            >
              <LogOut className="size-4" aria-hidden /> Sign out
            </button>
          </div>
        </div>
      </aside>

      <header className="sticky top-0 z-20 flex items-center justify-between border-b border-line bg-surface/95 px-4 py-3 backdrop-blur lg:hidden">
        <span className="font-semibold">Ledger</span>
        <div className="flex items-center gap-1">
          <ThemeToggle />
          <NavLink to="/settings" aria-label="Settings" className="inline-flex size-9 items-center justify-center rounded-md text-ink-2">
            <Settings className="size-4" aria-hidden />
          </NavLink>
          <button
            type="button"
            aria-label="Sign out"
            onClick={() => void signOut()}
            className="inline-flex size-9 items-center justify-center rounded-md text-ink-2"
          >
            <LogOut className="size-4" aria-hidden />
          </button>
        </div>
      </header>

      <main id="main" className="mx-auto w-full max-w-6xl px-4 pt-6 pb-28 sm:px-6 lg:px-10 lg:pt-10 lg:pb-12">
        <Outlet />
      </main>

      <nav
        aria-label="Main mobile"
        className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-5 border-t border-line bg-surface lg:hidden"
      >
        {MOBILE_NAV.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              cn(
                'flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium',
                isActive ? 'text-accent' : 'text-ink-3',
              )
            }
          >
            <Icon className="size-5" aria-hidden />
            {label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
