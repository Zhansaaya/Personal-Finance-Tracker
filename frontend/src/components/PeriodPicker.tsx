import { useMemo, useState } from 'react';
import { useSearchParams } from 'react-router';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { useUser } from '@/features/auth/AuthProvider';
import {
  formatRange,
  isFullMonth,
  isISODate,
  monthKey,
  rangeForMonth,
  shiftMonth,
  todayInTimeZone,
  type DateRange,
} from '@/lib/dates';
import { Button } from './ui/Button';
import { DatePicker } from './ui/DatePicker';

/**
 * The reporting period lives in the URL (?start=…&end=…), so a filtered view can be
 * bookmarked or shared and survives a reload. Default: the current calendar month in
 * the user's time zone — the same default the API uses.
 */
export function usePeriod(): [DateRange, (range: DateRange) => void] {
  const user = useUser();
  const [params, setParams] = useSearchParams();
  const start = params.get('start');
  const end = params.get('end');
  const range = useMemo<DateRange>(() => {
    if (start && end && isISODate(start) && isISODate(end) && start <= end) return { start, end };
    return rangeForMonth(monthKey(todayInTimeZone(user.timezone)));
  }, [start, end, user.timezone]);
  const setRange = (next: DateRange) => {
    const copy = new URLSearchParams(params);
    copy.set('start', next.start);
    copy.set('end', next.end);
    copy.delete('page');
    setParams(copy, { replace: true });
  };
  return [range, setRange];
}

export function PeriodPicker({ range, onChange }: { range: DateRange; onChange: (r: DateRange) => void }) {
  const user = useUser();
  const [custom, setCustom] = useState(!isFullMonth(range));
  const [draft, setDraft] = useState<DateRange>(range);
  const month = monthKey(range.start);
  const step = (delta: number) => onChange(rangeForMonth(shiftMonth(month, delta)));
  const thisMonth = monthKey(todayInTimeZone(user.timezone));

  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="flex items-center rounded-md border border-line bg-surface">
        <Button variant="ghost" size="sm" aria-label="Previous month" onClick={() => step(-1)}>
          <ChevronLeft className="size-4" aria-hidden />
        </Button>
        <span className="min-w-36 px-2 text-center text-sm font-medium" aria-live="polite">
          {formatRange(range, user.locale)}
        </span>
        <Button variant="ghost" size="sm" aria-label="Next month" onClick={() => step(1)}>
          <ChevronRight className="size-4" aria-hidden />
        </Button>
      </div>
      {month !== thisMonth || !isFullMonth(range) ? (
        <Button size="sm" onClick={() => onChange(rangeForMonth(thisMonth))}>
          This month
        </Button>
      ) : null}
      <Button size="sm" variant="ghost" aria-expanded={custom} onClick={() => setCustom((c) => !c)}>
        Custom range
      </Button>
      {custom && (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (draft.start <= draft.end) onChange(draft);
          }}
        >
          <div className="w-40">
            <DatePicker
              value={draft.start}
              locale={user.locale}
              onChange={(v) => v && setDraft((d) => ({ ...d, start: v }))}
              aria-describedby={undefined}
            />
          </div>
          <span className="pb-2 text-ink-3">to</span>
          <div className="w-40">
            <DatePicker
              value={draft.end}
              locale={user.locale}
              onChange={(v) => v && setDraft((d) => ({ ...d, end: v }))}
            />
          </div>
          <Button type="submit" size="sm" variant="primary" disabled={draft.start > draft.end}>
            Apply
          </Button>
        </form>
      )}
    </div>
  );
}
