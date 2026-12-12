import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { authApi } from '@/api/endpoints';
import { qk } from '@/api/queryKeys';
import type { SessionInfo } from '@/api/types';
import { Button } from '@/components/ui/Button';
import { Card, CardHeader, PageHeader } from '@/components/ui/Card';
import { Field, Input, Select } from '@/components/ui/Field';
import { ErrorState } from '@/components/ui/States';
import { useToast } from '@/components/ui/Toast';
import { useUser } from '@/features/auth/AuthProvider';
import { ThemeToggle } from '@/components/layout/AppLayout';
import { formatMoney } from '@/lib/money';

const LOCALES = [
  ['ru-KZ', 'Русский (Казахстан)'],
  ['kk-KZ', 'Қазақша'],
  ['ru-RU', 'Русский'],
  ['uz-UZ', 'Oʻzbekcha'],
  ['en-US', 'English (US)'],
  ['en-GB', 'English (UK)'],
] as const;
const CURRENCIES = ['KZT', 'UZS', 'RUB', 'USD', 'EUR', 'KGS'];

function timeZones(): string[] {
  try {
    const intl = Intl as unknown as { supportedValuesOf?: (key: string) => string[] };
    return intl.supportedValuesOf?.('timeZone') ?? [];
  } catch {
    return [];
  }
}

export function SettingsPage() {
  const user = useUser();
  const client = useQueryClient();
  const { notify } = useToast();
  const [displayName, setDisplayName] = useState(user.display_name ?? '');
  const [timezone, setTimezone] = useState(user.timezone);
  const [locale, setLocale] = useState(user.locale);
  const [currency, setCurrency] = useState(user.base_currency);
  const zones = timeZones();

  const save = useMutation({
    mutationFn: () =>
      authApi.updateMe({
        display_name: displayName.trim() || null,
        timezone,
        locale,
        ...(currency !== user.base_currency ? { base_currency: currency } : {}),
      }),
    onSuccess: async (updated) => {
      client.setQueryData<SessionInfo | null>(qk.session, (s) => (s ? { ...s, user: updated } : s));
      await client.invalidateQueries();
      notify('Settings saved');
    },
  });

  return (
    <>
      <PageHeader title="Settings" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Profile and preferences" />
          <form
            className="flex flex-col gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate();
            }}
          >
            {save.isError && <ErrorState error={save.error} />}
            <Field label="Email">{(p) => <Input {...p} value={user.email} disabled readOnly />}</Field>
            <Field label="Display name">
              {(p) => <Input {...p} value={displayName} maxLength={80} onChange={(e) => setDisplayName(e.target.value)} />}
            </Field>
            <Field label="Time zone" hint="Decides what “today” and “this month” mean for reports and recurring items.">
              {(p) =>
                zones.length ? (
                  <Select {...p} value={timezone} onChange={(e) => setTimezone(e.target.value)}>
                    {zones.map((z) => (
                      <option key={z} value={z}>
                        {z}
                      </option>
                    ))}
                  </Select>
                ) : (
                  <Input {...p} value={timezone} onChange={(e) => setTimezone(e.target.value)} />
                )
              }
            </Field>
            <Field label="Number and date format" hint={`Example: ${formatMoney('1234567.5', currency, locale)}`}>
              {(p) => (
                <Select {...p} value={locale} onChange={(e) => setLocale(e.target.value)}>
                  {LOCALES.map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field
              label="Base currency"
              hint="All amounts are stored and reported in this currency. It can only be changed before you record any data, because amounts are never converted without real exchange rates."
            >
              {(p) => (
                <Select {...p} value={currency} onChange={(e) => setCurrency(e.target.value)}>
                  {CURRENCIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <div>
              <Button type="submit" variant="primary" loading={save.isPending}>
                Save settings
              </Button>
            </div>
          </form>
        </Card>
        <Card>
          <CardHeader title="Appearance" />
          <div className="flex items-center gap-3 text-sm text-ink-2">
            <ThemeToggle /> Switch between light and dark theme.
          </div>
          <CardHeader title="Privacy" />
          <ul className="list-disc space-y-1 pl-5 text-sm text-ink-2">
            <li>Your session is kept in a secure, HTTP-only cookie and expires automatically.</li>
            <li>Only you can see your transactions, budgets, imports and exports.</li>
            <li>This app never asks for bank credentials and does not give financial advice.</li>
          </ul>
        </Card>
      </div>
    </>
  );
}
