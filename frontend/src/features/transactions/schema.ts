import { z } from 'zod';
import { isPositiveAmount, normaliseAmountInput } from '@/lib/money';
import { isISODate } from '@/lib/dates';

export const transactionFormSchema = z.object({
  type: z.enum(['income', 'expense']),
  amount: z
    .string()
    .trim()
    .min(1, 'Enter an amount')
    .refine((v) => normaliseAmountInput(v) !== null, 'Use a number with up to 2 decimals, e.g. 1250.50')
    .refine((v) => isPositiveAmount(normaliseAmountInput(v)), 'Amount must be greater than zero'),
  category_id: z.string().min(1, 'Select a category'),
  transaction_date: z.string().refine(isISODate, 'Choose a valid date'),
  description: z.string().trim().max(255, 'Keep it under 255 characters'),
  payee: z.string().trim().max(120, 'Keep it under 120 characters'),
  notes: z.string().trim().max(2000, 'Keep it under 2000 characters'),
});

export type TransactionFormValues = z.infer<typeof transactionFormSchema>;

export function toPayload(values: TransactionFormValues) {
  return {
    type: values.type,
    amount: normaliseAmountInput(values.amount) as string,
    category_id: values.category_id,
    transaction_date: values.transaction_date,
    description: values.description || null,
    payee: values.payee || null,
    notes: values.notes || null,
  };
}
