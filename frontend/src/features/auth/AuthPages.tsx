import { useState, type ReactNode } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Link, useLocation, useNavigate } from 'react-router';
import { ApiError } from '@/api/client';
import { authApi } from '@/api/endpoints';
import { Button } from '@/components/ui/Button';
import { Field, Input } from '@/components/ui/Field';
import { ErrorState } from '@/components/ui/States';
import { useAuth } from './AuthProvider';

const loginSchema = z.object({
  email: z.string().trim().email('Enter a valid email address'),
  password: z.string().min(1, 'Enter your password'),
});

export const registerSchema = z
  .object({
    display_name: z.string().trim().max(80).optional(),
    email: z.string().trim().email('Enter a valid email address'),
    password: z
      .string()
      .min(10, 'Use at least 10 characters')
      .max(128)
      .regex(/[A-Za-z]/, 'Include at least one letter')
      .regex(/\d/, 'Include at least one digit'),
    confirm: z.string(),
  })
  .refine((v) => v.password === v.confirm, {
    path: ['confirm'],
    message: 'Passwords do not match',
  });

function AuthShell({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <main className="grid min-h-dvh lg:grid-cols-[1fr_minmax(420px,520px)]">
      <aside className="hidden flex-col justify-between bg-[#1d2a44] p-10 text-[#e8ecf4] lg:flex">
        <p className="text-lg font-semibold">Ledger</p>
        <div className="max-w-md">
          <p className="text-3xl leading-snug font-semibold">
            Know what came in, what went out, and what is left for the month.
          </p>
          <div aria-hidden className="mt-8 flex h-3 overflow-hidden rounded-full">
            <span className="w-[62%] bg-[#2e9c86]" />
            <span className="w-[38%] bg-[#c2557a]" />
          </div>
        </div>
        <p className="text-sm text-[#b2bacb]">A budgeting and tracking tool. Not financial advice.</p>
      </aside>
      <section className="flex items-center justify-center px-4 py-12">
        <div className="w-full max-w-sm">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          <p className="mt-1 mb-6 text-sm text-ink-2">{subtitle}</p>
          {children}
        </div>
      </section>
    </main>
  );
}

export function LoginPage() {
  const { setSession } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [error, setError] = useState<unknown>(null);
  const form = useForm<z.infer<typeof loginSchema>>({ resolver: zodResolver(loginSchema) });
  const { errors, isSubmitting } = form.formState;

  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    try {
      const session = await authApi.login(values.email, values.password);
      setSession(session);
      const from = (location.state as { from?: string } | null)?.from ?? '/';
      navigate(from, { replace: true });
    } catch (err) {
      setError(err);
    }
  });

  return (
    <AuthShell title="Sign in" subtitle="Welcome back. Pick up where you left off.">
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        {Boolean(error) && <ErrorState error={error} />}
        <Field label="Email" error={errors.email?.message}>
          {(p) => <Input type="email" autoComplete="email" {...p} {...form.register('email')} />}
        </Field>
        <Field label="Password" error={errors.password?.message}>
          {(p) => (
            <Input
              type="password"
              autoComplete="current-password"
              {...p}
              {...form.register('password')}
            />
          )}
        </Field>
        <Button type="submit" variant="primary" loading={isSubmitting}>
          Sign in
        </Button>
        <p className="text-sm text-ink-2">
          New here?{' '}
          <Link to="/register" className="font-medium text-accent underline-offset-2 hover:underline">
            Create an account
          </Link>
        </p>
      </form>
    </AuthShell>
  );
}

export function RegisterPage() {
  const { setSession } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<unknown>(null);
  const form = useForm<z.infer<typeof registerSchema>>({ resolver: zodResolver(registerSchema) });
  const { errors, isSubmitting } = form.formState;

  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    try {
      const session = await authApi.register(
        values.email,
        values.password,
        values.display_name || undefined,
      );
      setSession(session);
      navigate('/', { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.status === 422) {
        const fields = err.fieldErrors();
        for (const [name, message] of Object.entries(fields)) {
          if (name === 'email' || name === 'password') form.setError(name, { message });
        }
      }
      setError(err);
    }
  });

  return (
    <AuthShell title="Create your account" subtitle="Your data stays private to your account.">
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        {Boolean(error) && <ErrorState error={error} />}
        <Field label="Name (optional)" error={errors.display_name?.message}>
          {(p) => <Input autoComplete="name" {...p} {...form.register('display_name')} />}
        </Field>
        <Field label="Email" error={errors.email?.message}>
          {(p) => <Input type="email" autoComplete="email" {...p} {...form.register('email')} />}
        </Field>
        <Field
          label="Password"
          error={errors.password?.message}
          hint="At least 10 characters with a letter and a digit."
        >
          {(p) => (
            <Input type="password" autoComplete="new-password" {...p} {...form.register('password')} />
          )}
        </Field>
        <Field label="Confirm password" error={errors.confirm?.message}>
          {(p) => (
            <Input type="password" autoComplete="new-password" {...p} {...form.register('confirm')} />
          )}
        </Field>
        <Button type="submit" variant="primary" loading={isSubmitting}>
          Create account
        </Button>
        <p className="text-sm text-ink-2">
          Already have an account?{' '}
          <Link to="/login" className="font-medium text-accent underline-offset-2 hover:underline">
            Sign in
          </Link>
        </p>
      </form>
    </AuthShell>
  );
}
