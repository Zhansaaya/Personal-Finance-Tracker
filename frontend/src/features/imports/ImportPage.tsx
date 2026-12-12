import { useMemo, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, FileUp } from 'lucide-react';
import { importsApi } from '@/api/endpoints';
import { invalidateFinancialData, qk } from '@/api/queryKeys';
import type {
  AmountMode,
  DateFormat,
  ImportJob,
  ImportMapping,
  ImportPreview,
  ImportValidation,
} from '@/api/types';
import { Button } from '@/components/ui/Button';
import { Card, CardHeader, PageHeader } from '@/components/ui/Card';
import { Select } from '@/components/ui/Field';
import { Badge } from '@/components/ui/Misc';
import { ErrorState } from '@/components/ui/States';
import { useCategories } from '@/features/categories/useCategories';
import { formatDate } from '@/lib/dates';

const MAX_BYTES = 2 * 1024 * 1024;
const STEPS = ['Upload', 'Map columns', 'Review', 'Done'] as const;

export function guessDateFormat(sample: string | undefined): DateFormat {
  if (!sample) return 'YYYY-MM-DD';
  if (/^\d{4}-\d{2}-\d{2}$/.test(sample)) return 'YYYY-MM-DD';
  if (/^\d{4}\/\d{2}\/\d{2}$/.test(sample)) return 'YYYY/MM/DD';
  if (/^\d{2}\.\d{2}\.\d{4}$/.test(sample)) return 'DD.MM.YYYY';
  if (/^\d{2}\/\d{2}\/\d{4}$/.test(sample)) return 'DD/MM/YYYY';
  return 'YYYY-MM-DD';
}

export function guessDecimal(sample: string | undefined): '.' | ',' {
  if (!sample) return '.';
  return /,\d{1,2}\)?$/.test(sample.trim()) ? ',' : '.';
}

function ColumnSelect({
  label,
  value,
  headers,
  onChange,
  required,
}: {
  label: string;
  value: string | null | undefined;
  headers: string[];
  onChange: (v: string | null) => void;
  required?: boolean;
}) {
  return (
    <label className="flex flex-col gap-1.5 text-sm">
      <span className="font-medium text-ink-2">
        {label}
        {required ? '' : ' (optional)'}
      </span>
      <Select value={value ?? ''} onChange={(e) => onChange(e.target.value || null)}>
        <option value="">{required ? 'Choose a column' : 'Not in file'}</option>
        {headers.map((h) => (
          <option key={h} value={h}>
            {h}
          </option>
        ))}
      </Select>
    </label>
  );
}

export function ImportPage() {
  const client = useQueryClient();
  const categories = useCategories();
  const fileInput = useRef<HTMLInputElement>(null);
  const [step, setStep] = useState(0);
  const [encoding, setEncoding] = useState('auto');
  const [fileError, setFileError] = useState<string | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [mapping, setMapping] = useState<ImportMapping | null>(null);
  const [validation, setValidation] = useState<ImportValidation | null>(null);
  const [includeDupes, setIncludeDupes] = useState<Set<number>>(new Set());
  const [result, setResult] = useState<ImportJob | null>(null);
  const [filter, setFilter] = useState<'all' | 'invalid' | 'duplicate'>('all');
  const history = useQuery({ queryKey: qk.imports, queryFn: importsApi.list });

  const upload = useMutation({
    mutationFn: (file: File) => importsApi.preview(file, encoding),
    onSuccess: (p) => {
      setPreview(p);
      const s = p.suggested_mapping;
      const dateIdx = s.date_column ? p.headers.indexOf(s.date_column) : -1;
      const amountIdx = s.amount_column ? p.headers.indexOf(s.amount_column) : -1;
      setMapping({
        date_column: s.date_column ?? '',
        amount_column: s.amount_column ?? '',
        date_format: guessDateFormat(p.sample_rows[0]?.[dateIdx]),
        decimal_separator: guessDecimal(p.sample_rows[0]?.[amountIdx]),
        amount_mode: s.type_column ? 'type_column' : 'signed',
        type_column: s.type_column,
        category_column: s.category_column,
        description_column: s.description_column,
        payee_column: s.payee_column,
        notes_column: s.notes_column,
        currency_column: s.currency_column,
        default_expense_category_id: null,
        default_income_category_id: null,
      });
      setStep(1);
    },
  });
  const validate = useMutation({
    mutationFn: () => importsApi.validate(preview!.id, mapping!),
    onSuccess: (v) => {
      setValidation(v);
      setIncludeDupes(new Set());
      setStep(2);
    },
  });
  const commit = useMutation({
    mutationFn: () => importsApi.commit(preview!.id, [...includeDupes]),
    onSuccess: async (job) => {
      setResult(job);
      setStep(3);
      await invalidateFinancialData(client);
    },
  });

  const onFile = (file: File | undefined) => {
    setFileError(null);
    if (!file) return;
    if (!/\.(csv|txt)$/i.test(file.name)) return setFileError('Choose a .csv file.');
    if (file.size > MAX_BYTES) return setFileError('The file is larger than 2 MB. Split it into smaller files.');
    upload.mutate(file);
  };

  const reset = () => {
    setStep(0);
    setPreview(null);
    setMapping(null);
    setValidation(null);
    setResult(null);
    upload.reset();
    validate.reset();
    commit.reset();
    if (fileInput.current) fileInput.current.value = '';
  };

  const set = <K extends keyof ImportMapping>(key: K, value: ImportMapping[K]) =>
    setMapping((m) => (m ? { ...m, [key]: value } : m));

  const rows = useMemo(
    () => (validation?.rows ?? []).filter((r) => filter === 'all' || r.status === filter),
    [validation, filter],
  );
  const importCount = validation ? validation.valid_count + includeDupes.size : 0;
  const expenseCats = (categories.data ?? []).filter((c) => c.kind === 'expense' && c.is_active);
  const incomeCats = (categories.data ?? []).filter((c) => c.kind === 'income' && c.is_active);

  return (
    <>
      <PageHeader
        title="Import from CSV"
        description="Bring in transactions from a bank or spreadsheet export. Nothing is saved until you confirm, invalid rows are never imported, and the same file can only be imported once."
      />
      <ol className="mb-5 flex flex-wrap gap-2 text-sm" aria-label="Import steps">
        {STEPS.map((s, i) => (
          <li
            key={s}
            aria-current={i === step ? 'step' : undefined}
            className={`rounded-full px-3 py-1 ${i === step ? 'bg-accent text-accent-ink' : i < step ? 'bg-surface-2 text-ink' : 'text-ink-3'}`}
          >
            {i + 1}. {s}
          </li>
        ))}
      </ol>

      {step === 0 && (
        <Card>
          <CardHeader title="Choose a file" description="CSV up to 2 MB and 5 000 rows. Comma, semicolon or tab separated; UTF-8 or Windows-1251." />
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink-2">Encoding</span>
              <Select value={encoding} onChange={(e) => setEncoding(e.target.value)} className="w-48">
                <option value="auto">Detect automatically</option>
                <option value="utf-8">UTF-8</option>
                <option value="cp1251">Windows-1251 (Cyrillic)</option>
                <option value="latin-1">Latin-1</option>
              </Select>
            </label>
            <input
              ref={fileInput}
              type="file"
              accept=".csv,text/csv"
              className="sr-only"
              id="csv-file"
              onChange={(e) => onFile(e.target.files?.[0])}
            />
            <label htmlFor="csv-file" className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-md bg-accent px-4 text-sm font-medium text-accent-ink">
              <FileUp className="size-4" aria-hidden /> {upload.isPending ? 'Reading…' : 'Choose CSV file'}
            </label>
          </div>
          {fileError && <p role="alert" className="mt-3 text-sm text-danger">{fileError}</p>}
          {upload.isError && <div className="mt-3"><ErrorState error={upload.error} /></div>}
        </Card>
      )}

      {step === 1 && preview && mapping && (
        <Card>
          <CardHeader
            title={`Map columns — ${preview.filename}`}
            description={`${preview.total_rows} rows · ${preview.encoding} · separator “${preview.delimiter === '\t' ? 'tab' : preview.delimiter}”`}
          />
          {preview.already_imported && (
            <p role="alert" className="mb-4 rounded-md bg-warn-soft px-3 py-2 text-sm text-warn">
              This exact file was imported before. You can review it, but importing it again is blocked to prevent duplicates.
            </p>
          )}
          <div className="mb-5 overflow-x-auto rounded-lg border border-line">
            <table className="w-full text-xs">
              <caption className="sr-only">First rows of the file</caption>
              <thead className="bg-surface-2 text-left">
                <tr>{preview.headers.map((h) => <th key={h} scope="col" className="px-3 py-2 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody>
                {preview.sample_rows.slice(0, 5).map((r, i) => (
                  <tr key={i} className="border-t border-line">
                    {preview.headers.map((h, j) => <td key={h} className="px-3 py-1.5 whitespace-nowrap">{r[j] ?? ''}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <ColumnSelect label="Date" required value={mapping.date_column} headers={preview.headers} onChange={(v) => set('date_column', v ?? '')} />
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink-2">Date format</span>
              <Select value={mapping.date_format} onChange={(e) => set('date_format', e.target.value as DateFormat)}>
                {(['YYYY-MM-DD', 'DD.MM.YYYY', 'DD/MM/YYYY', 'MM/DD/YYYY', 'YYYY/MM/DD'] as const).map((f) => <option key={f}>{f}</option>)}
              </Select>
            </label>
            <ColumnSelect label="Amount" required value={mapping.amount_column} headers={preview.headers} onChange={(v) => set('amount_column', v ?? '')} />
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink-2">Decimal separator</span>
              <Select value={mapping.decimal_separator} onChange={(e) => set('decimal_separator', e.target.value as '.' | ',')}>
                <option value=".">Dot (1,234.56)</option>
                <option value=",">Comma (1 234,56)</option>
              </Select>
            </label>
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink-2">Income or expense is decided by</span>
              <Select value={mapping.amount_mode} onChange={(e) => set('amount_mode', e.target.value as AmountMode)}>
                <option value="signed">Sign of the amount (negative = expense)</option>
                <option value="type_column">A type column</option>
                <option value="all_expense">Everything is an expense</option>
                <option value="all_income">Everything is income</option>
              </Select>
            </label>
            {mapping.amount_mode === 'type_column' && (
              <ColumnSelect label="Type column" required value={mapping.type_column} headers={preview.headers} onChange={(v) => set('type_column', v)} />
            )}
            <ColumnSelect label="Category" value={mapping.category_column} headers={preview.headers} onChange={(v) => set('category_column', v)} />
            <ColumnSelect label="Description" value={mapping.description_column} headers={preview.headers} onChange={(v) => set('description_column', v)} />
            <ColumnSelect label="Payee" value={mapping.payee_column} headers={preview.headers} onChange={(v) => set('payee_column', v)} />
            <ColumnSelect label="Notes" value={mapping.notes_column} headers={preview.headers} onChange={(v) => set('notes_column', v)} />
            <ColumnSelect label="Currency" value={mapping.currency_column} headers={preview.headers} onChange={(v) => set('currency_column', v)} />
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink-2">Expenses with no matching category go to</span>
              <Select value={mapping.default_expense_category_id ?? ''} onChange={(e) => set('default_expense_category_id', e.target.value || null)}>
                <option value="">Reject the row</option>
                {expenseCats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </Select>
            </label>
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink-2">Income with no matching category goes to</span>
              <Select value={mapping.default_income_category_id ?? ''} onChange={(e) => set('default_income_category_id', e.target.value || null)}>
                <option value="">Reject the row</option>
                {incomeCats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </Select>
            </label>
          </div>
          {validate.isError && <div className="mt-4"><ErrorState error={validate.error} /></div>}
          <div className="mt-5 flex justify-between gap-2">
            <Button onClick={reset}>Start over</Button>
            <Button variant="primary" loading={validate.isPending} disabled={!mapping.date_column || !mapping.amount_column} onClick={() => validate.mutate()}>
              Check rows
            </Button>
          </div>
        </Card>
      )}

      {step === 2 && validation && (
        <Card>
          <CardHeader title="Review before importing" description="Invalid rows are skipped. Likely duplicates are skipped unless you tick them." />
          <div className="mb-4 flex flex-wrap gap-2" role="status">
            <Badge tone="income">{validation.valid_count} ready</Badge>
            <Badge tone="danger">{validation.invalid_count} invalid</Badge>
            <Badge tone="warn">{validation.duplicate_count} likely duplicates</Badge>
          </div>
          <div className="mb-3 flex gap-1" role="group" aria-label="Show rows">
            {(['all', 'invalid', 'duplicate'] as const).map((f) => (
              <Button key={f} size="sm" variant={filter === f ? 'primary' : 'ghost'} aria-pressed={filter === f} onClick={() => setFilter(f)}>
                {f === 'all' ? 'All rows' : f === 'invalid' ? 'Invalid' : 'Duplicates'}
              </Button>
            ))}
          </div>
          <div className="max-h-[420px] overflow-auto rounded-lg border border-line">
            <table className="w-full text-sm">
              <caption className="sr-only">Validation results</caption>
              <thead className="sticky top-0 bg-surface-2 text-left text-xs text-ink-3">
                <tr>
                  <th scope="col" className="px-3 py-2">Row</th>
                  <th scope="col" className="px-3 py-2">Status</th>
                  <th scope="col" className="px-3 py-2">Date</th>
                  <th scope="col" className="px-3 py-2">Details</th>
                  <th scope="col" className="px-3 py-2 text-right">Amount</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.row_number} className="border-t border-line align-top">
                    <td className="px-3 py-2 text-ink-3">{r.row_number}</td>
                    <td className="px-3 py-2">
                      {r.status === 'valid' && <Badge tone="income">Ready</Badge>}
                      {r.status === 'invalid' && <Badge tone="danger">Invalid</Badge>}
                      {r.status === 'duplicate' && (
                        <label className="inline-flex items-center gap-1.5">
                          <input
                            type="checkbox"
                            checked={includeDupes.has(r.row_number)}
                            onChange={(e) =>
                              setIncludeDupes((s) => {
                                const next = new Set(s);
                                if (e.target.checked) next.add(r.row_number);
                                else next.delete(r.row_number);
                                return next;
                              })
                            }
                          />
                          <span className="text-xs">Import anyway</span>
                        </label>
                      )}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      {r.values?.transaction_date ? formatDate(r.values.transaction_date) : r.raw.join(' · ').slice(0, 24)}
                    </td>
                    <td className="px-3 py-2">
                      {r.values && (
                        <span>
                          {r.values.description ?? r.values.payee ?? '—'}{' '}
                          <span className="text-ink-3">· {r.values.category_name}</span>
                        </span>
                      )}
                      {[...r.errors, ...r.warnings].map((m) => (
                        <p key={m} className={r.errors.includes(m) ? 'text-xs text-danger' : 'text-xs text-warn'}>
                          {m}
                        </p>
                      ))}
                    </td>
                    <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">
                      {r.values ? `${r.values.type === 'income' ? '+' : '−'}${r.values.amount}` : ''}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {commit.isError && <div className="mt-4"><ErrorState error={commit.error} /></div>}
          <div className="mt-5 flex flex-wrap justify-between gap-2">
            <Button onClick={() => setStep(1)}>Back to mapping</Button>
            <Button variant="primary" loading={commit.isPending} disabled={importCount === 0 || preview?.already_imported} onClick={() => commit.mutate()}>
              Import {importCount} transaction{importCount === 1 ? '' : 's'}
            </Button>
          </div>
        </Card>
      )}

      {step === 3 && result && (
        <Card>
          <div className="flex items-start gap-3">
            <CheckCircle2 className="mt-0.5 size-6 text-income" aria-hidden />
            <div>
              <h2 className="text-lg font-semibold">Import complete</h2>
              <p className="mt-1 text-sm text-ink-2">
                {result.imported_count} imported · {result.skipped_duplicate_count} duplicates skipped · {result.rejected_count} invalid rows rejected
              </p>
              <Button className="mt-4" onClick={reset}>Import another file</Button>
            </div>
          </div>
        </Card>
      )}

      {history.data && history.data.length > 0 && (
        <Card className="mt-6">
          <CardHeader title="Previous imports" />
          <ul className="divide-y divide-line text-sm">
            {history.data.map((j) => (
              <li key={j.id} className="flex flex-wrap justify-between gap-2 py-2">
                <span className="font-medium">{j.filename}</span>
                <span className="text-ink-3">
                  {j.status === 'committed' ? `${j.imported_count} imported, ${j.rejected_count} rejected` : `Not imported (${j.status})`}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}
