import { useEffect, useRef, useState } from 'react';
import { DayPicker } from 'react-day-picker';
import { CalendarDays } from 'lucide-react';
import { formatDate, isISODate, parseISODate, toISODate } from '@/lib/dates';
import { cn } from '@/lib/cn';
import { controlClass } from './Field';

interface DatePickerProps {
  id?: string;
  value: string | null;
  onChange: (value: string | null) => void;
  locale?: string;
  allowClear?: boolean;
  'aria-invalid'?: boolean;
  'aria-describedby'?: string;
  placeholder?: string;
}

/**
 * Text input (type YYYY-MM-DD directly) plus a calendar popover from react-day-picker.
 * Values are plain calendar dates, so nothing shifts across time zones.
 */
export function DatePicker({
  id,
  value,
  onChange,
  locale,
  allowClear,
  placeholder = 'YYYY-MM-DD',
  ...aria
}: DatePickerProps) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(value ?? '');
  const wrapper = useRef<HTMLDivElement>(null);

  useEffect(() => setDraft(value ?? ''), [value]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (wrapper.current && !wrapper.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const commitDraft = () => {
    if (draft === '' && allowClear) onChange(null);
    else if (isISODate(draft)) onChange(draft);
    else setDraft(value ?? '');
  };

  return (
    <div ref={wrapper} className="relative">
      <div className="flex">
        <input
          id={id}
          value={draft}
          inputMode="numeric"
          placeholder={placeholder}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commitDraft}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              commitDraft();
            }
          }}
          className={cn(controlClass, 'h-10 rounded-r-none')}
          {...aria}
        />
        <button
          type="button"
          aria-label={value ? `Choose date, currently ${formatDate(value, locale)}` : 'Choose date'}
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className="inline-flex h-10 items-center rounded-r-md border border-l-0 border-line bg-surface-2 px-2.5 text-ink-2 hover:text-ink"
        >
          <CalendarDays className="size-4" aria-hidden />
        </button>
      </div>
      {open && (
        <div className="absolute z-30 mt-1 rounded-lg border border-line bg-surface p-3 shadow-xl">
          <DayPicker
            mode="single"
            weekStartsOn={1}
            selected={value ? parseISODate(value) : undefined}
            defaultMonth={value ? parseISODate(value) : undefined}
            onSelect={(d) => {
              if (d) onChange(toISODate(d));
              else if (allowClear) onChange(null);
              setOpen(false);
            }}
          />
        </div>
      )}
    </div>
  );
}
