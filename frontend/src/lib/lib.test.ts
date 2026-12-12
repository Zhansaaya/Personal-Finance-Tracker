import { describe, expect, it } from 'vitest';
import {
  daysBetweenInclusive,
  formatRange,
  isFullMonth,
  isISODate,
  parseISODate,
  rangeForMonth,
  shiftMonth,
  toISODate,
  todayInTimeZone,
} from './dates';
import { formatMoney, isPositiveAmount, normaliseAmountInput, signOf } from './money';

describe('normaliseAmountInput', () => {
  it.each([
    ['1250.5', '1250.50'],
    ['1 250,50', '1250.50'],
    ['1.250,50', '1250.50'],
    ['1,250.50', '1250.50'],
    ['0012', '12.00'],
    ['0.01', '0.01'],
  ])('%s -> %s', (raw, expected) => {
    expect(normaliseAmountInput(raw)).toBe(expected);
  });

  it.each(['', 'abc', '-5', '10.005', '1e3', '12.3.4', '1234567890123'])('rejects %s', (raw) => {
    expect(normaliseAmountInput(raw)).toBeNull();
  });

  it('knows zero is not a positive amount', () => {
    expect(isPositiveAmount(normaliseAmountInput('0'))).toBe(false);
    expect(isPositiveAmount(normaliseAmountInput('0.01'))).toBe(true);
  });
});

describe('formatMoney', () => {
  it('formats exact two-decimal strings with the currency', () => {
    expect(formatMoney('1250.50', 'USD', 'en-US')).toBe('$1,250.50');
    expect(formatMoney('-20.00', 'USD', 'en-US')).toBe('−$20.00');
    expect(formatMoney('5.00', 'USD', 'en-US', { signed: true })).toBe('+$5.00');
    expect(formatMoney('999999999999.99', 'USD', 'en-US')).toBe('$999,999,999,999.99');
    expect(formatMoney('not a number', 'USD', 'en-US')).toBe('—');
  });

  it('reports sign without parsing to float', () => {
    expect(signOf('-0.01')).toBe(-1);
    expect(signOf('0.00')).toBe(0);
    expect(signOf('12.00')).toBe(1);
  });
});

describe('calendar dates', () => {
  it('round-trips without time zone shifts', () => {
    expect(toISODate(parseISODate('2026-03-01'))).toBe('2026-03-01');
    expect(isISODate('2026-02-29')).toBe(false);
    expect(isISODate('2028-02-29')).toBe(true);
    expect(isISODate('2026-13-01')).toBe(false);
  });

  it('handles month ranges and boundaries', () => {
    expect(rangeForMonth('2026-02')).toEqual({ start: '2026-02-01', end: '2026-02-28' });
    expect(rangeForMonth('2028-02').end).toBe('2028-02-29');
    expect(shiftMonth('2026-01', -1)).toBe('2025-12');
    expect(shiftMonth('2026-12', 1)).toBe('2027-01');
    expect(isFullMonth({ start: '2026-10-01', end: '2026-10-31' })).toBe(true);
    expect(isFullMonth({ start: '2026-10-01', end: '2026-10-30' })).toBe(false);
    expect(daysBetweenInclusive({ start: '2026-10-01', end: '2026-10-31' })).toBe(31);
    expect(formatRange({ start: '2026-10-01', end: '2026-10-31' }, 'en-US')).toBe('October 2026');
  });

  it("uses the user's time zone for today", () => {
    const instant = new Date('2026-10-31T20:30:00Z');
    expect(todayInTimeZone('UTC', instant)).toBe('2026-10-31');
    expect(todayInTimeZone('Asia/Almaty', instant)).toBe('2026-11-01');
    expect(todayInTimeZone('America/New_York', instant)).toBe('2026-10-31');
  });
});
