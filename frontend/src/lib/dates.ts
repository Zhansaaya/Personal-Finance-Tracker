/**
 * Calendar-date helpers. Transactions use plain "YYYY-MM-DD" dates. We never pass
 * such strings to `new Date(string)` (which parses them as UTC midnight and can shift
 * the day in western time zones); dates are built from local components instead.
 */

export interface DateRange {
  start: string;
  end: string;
}

const pad = (n: number) => String(n).padStart(2, '0');

export function toISODate(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function parseISODate(value: string): Date {
  const [y, m, d] = value.split('-').map(Number);
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1);
}

export function isISODate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  return toISODate(parseISODate(value)) === value;
}

export function daysInMonth(year: number, month: number): number {
  return new Date(year, month, 0).getDate();
}

export function monthRange(year: number, month: number): DateRange {
  return {
    start: `${year}-${pad(month)}-01`,
    end: `${year}-${pad(month)}-${pad(daysInMonth(year, month))}`,
  };
}

export function monthKey(dateStr: string): string {
  return dateStr.slice(0, 7);
}

export function shiftMonth(monthStr: string, delta: number): string {
  const [y, m] = monthStr.split('-').map(Number);
  const total = (y ?? 1970) * 12 + ((m ?? 1) - 1) + delta;
  return `${Math.floor(total / 12)}-${pad((total % 12) + 1)}`;
}

export function rangeForMonth(monthStr: string): DateRange {
  const [y, m] = monthStr.split('-').map(Number);
  return monthRange(y ?? 1970, m ?? 1);
}

export function isFullMonth(range: DateRange): boolean {
  return rangeForMonth(monthKey(range.start)).end === range.end && range.start.endsWith('-01');
}

export function todayISO(now: Date = new Date()): string {
  return toISODate(now);
}

export function formatDate(value: string, locale = 'ru-KZ', withYear = true): string {
  return new Intl.DateTimeFormat(locale, {
    day: 'numeric',
    month: 'short',
    ...(withYear ? { year: 'numeric' } : {}),
  }).format(parseISODate(value));
}

export function formatMonth(monthStr: string, locale = 'en-US'): string {
  return new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric' }).format(
    parseISODate(`${monthStr}-01`),
  );
}

export function formatRange(range: DateRange, locale = 'ru-KZ'): string {
  if (isFullMonth(range)) return formatMonth(monthKey(range.start), locale);
  return `${formatDate(range.start, locale)} – ${formatDate(range.end, locale)}`;
}

/** Today's calendar date in an IANA time zone (the user's preference, not the browser's). */
export function todayInTimeZone(timeZone: string, now: Date = new Date()): string {
  try {
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).formatToParts(now);
    const get = (type: string) => parts.find((p) => p.type === type)?.value ?? '';
    return `${get('year')}-${get('month')}-${get('day')}`;
  } catch {
    return toISODate(now);
  }
}

export function daysBetweenInclusive(range: DateRange): number {
  const ms = parseISODate(range.end).getTime() - parseISODate(range.start).getTime();
  return Math.round(ms / 86_400_000) + 1;
}
