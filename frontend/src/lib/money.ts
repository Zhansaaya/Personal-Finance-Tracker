/**
 * Money helpers for the UI.
 *
 * The API sends every amount as a decimal string with two fraction digits
 * ("1250.50"). The backend is authoritative for all totals; the browser never sums
 * money. Converting to Number happens only for display formatting and chart geometry,
 * which is exact for values up to 15 significant digits (the API caps amounts at
 * 999 999 999 999.99).
 */

const AMOUNT_RE = /^\d{1,12}(\.\d{1,2})?$/;

/** Normalise user input such as "1 250,5" to the canonical "1250.50", or null. */
export function normaliseAmountInput(raw: string): string | null {
  const compact = raw.replace(/[\s  ]/g, '');
  if (!compact) return null;
  let text = compact;
  const lastComma = text.lastIndexOf(',');
  const lastDot = text.lastIndexOf('.');
  if (lastComma !== -1 && lastDot !== -1) {
    // Both present: the later one is the decimal separator.
    const decimal = lastComma > lastDot ? ',' : '.';
    const thousands = decimal === ',' ? '.' : ',';
    text = text.split(thousands).join('').replace(decimal, '.');
  } else if (lastComma !== -1) {
    text = text.replace(',', '.');
  }
  if (!AMOUNT_RE.test(text)) return null;
  const [whole = '0', fraction = ''] = text.split('.');
  return `${String(BigInt(whole))}.${fraction.padEnd(2, '0')}`;
}

export function isPositiveAmount(canonical: string | null): boolean {
  return canonical !== null && /[1-9]/.test(canonical);
}

const formatters = new Map<string, Intl.NumberFormat>();

function formatter(currency: string, locale: string, compact: boolean): Intl.NumberFormat {
  const key = `${locale}|${currency}|${compact}`;
  let f = formatters.get(key);
  if (!f) {
    f = new Intl.NumberFormat(locale, {
      style: 'currency',
      currency,
      currencyDisplay: 'narrowSymbol',
      ...(compact
        ? { notation: 'compact', maximumFractionDigits: 1 }
        : { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
    });
    formatters.set(key, f);
  }
  return f;
}

export function formatMoney(
  amount: string | number,
  currency: string,
  locale = 'ru-KZ',
  options: { compact?: boolean; signed?: boolean } = {},
): string {
  const value = typeof amount === 'number' ? amount : Number(amount);
  if (!Number.isFinite(value)) return '—';
  const text = formatter(currency, locale, options.compact ?? false).format(Math.abs(value));
  if (value < 0) return `−${text}`;
  if (options.signed && value > 0) return `+${text}`;
  return text;
}

/** For charts only. */
export function toChartNumber(amount: string): number {
  return Number(amount);
}

export function formatPercent(value: string | null, locale = 'ru-KZ'): string {
  if (value === null) return 'n/a';
  return `${new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(Number(value))}%`;
}

export function signOf(amount: string): -1 | 0 | 1 {
  if (/^-/.test(amount)) return -1;
  return /[1-9]/.test(amount) ? 1 : 0;
}
