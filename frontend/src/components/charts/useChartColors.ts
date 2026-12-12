import { useEffect, useState } from 'react';

export interface ChartColors {
  income: string;
  expense: string;
  accent: string;
  ink: string;
  ink3: string;
  line: string;
  surface: string;
  warn: string;
  danger: string;
}

const FALLBACK: ChartColors = {
  income: '#1f8a74',
  expense: '#b0466c',
  accent: '#2f5bd3',
  ink: '#1d2a44',
  ink3: '#7a849a',
  line: '#dde2ea',
  surface: '#ffffff',
  warn: '#b7791f',
  danger: '#c0392b',
};

function read(): ChartColors {
  if (typeof window === 'undefined') return FALLBACK;
  const css = getComputedStyle(document.documentElement);
  const get = (name: string, fallback: string) => css.getPropertyValue(name).trim() || fallback;
  return {
    income: get('--income', FALLBACK.income),
    expense: get('--expense', FALLBACK.expense),
    accent: get('--accent', FALLBACK.accent),
    ink: get('--ink', FALLBACK.ink),
    ink3: get('--ink-3', FALLBACK.ink3),
    line: get('--line', FALLBACK.line),
    surface: get('--surface', FALLBACK.surface),
    warn: get('--warn', FALLBACK.warn),
    danger: get('--danger', FALLBACK.danger),
  };
}

/** Resolved theme colours for SVG charts; updates when the theme class changes. */
export function useChartColors(): ChartColors {
  const [colors, setColors] = useState<ChartColors>(read);
  useEffect(() => {
    const observer = new MutationObserver(() => setColors(read()));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
    return () => observer.disconnect();
  }, []);
  return colors;
}
