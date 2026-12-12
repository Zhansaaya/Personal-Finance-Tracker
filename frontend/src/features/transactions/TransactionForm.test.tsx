import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { categories, mockApi, renderApp } from '@/test/utils';
import { TransactionForm } from './TransactionForm';
import { transactionFormSchema, toPayload } from './schema';

describe('transaction form schema', () => {
  const base = {
    type: 'expense' as const,
    amount: '10',
    category_id: 'c-food',
    transaction_date: '2026-10-01',
    description: '',
    payee: '',
    notes: '',
  };

  it('normalises the amount and blanks to null', () => {
    const parsed = transactionFormSchema.parse({ ...base, amount: '1 250,5', description: '  Market ' });
    expect(toPayload(parsed)).toMatchObject({ amount: '1250.50', description: 'Market', payee: null });
  });

  it.each(['0', '-3', 'abc', '1.234', ''])('rejects amount %s', (amount) => {
    expect(transactionFormSchema.safeParse({ ...base, amount }).success).toBe(false);
  });

  it('rejects impossible dates', () => {
    expect(transactionFormSchema.safeParse({ ...base, transaction_date: '2026-02-30' }).success).toBe(false);
  });
});

describe('<TransactionForm />', () => {
  it('shows validation errors and does not call the API', async () => {
    const { calls } = mockApi({ 'GET /api/v1/categories': { body: categories } });
    renderApp(<TransactionForm open onClose={() => {}} />);
    await userEvent.click(screen.getByRole('button', { name: 'Add transaction' }));
    expect(await screen.findByText('Enter an amount')).toBeInTheDocument();
    expect(screen.getByText('Select a category')).toBeInTheDocument();
    expect(calls.filter((c) => c.method === 'POST')).toHaveLength(0);
  });

  it('offers only active categories of the chosen type and submits a clean payload', async () => {
    const { calls } = mockApi({
      'GET /api/v1/categories': { body: categories },
      'POST /api/v1/transactions': { status: 201, body: { id: 't1' } },
    });
    let closed = false;
    renderApp(<TransactionForm open onClose={() => (closed = true)} />);
    const select = await screen.findByLabelText('Category');
    await waitFor(() => expect(screen.getByRole('option', { name: 'Transport' })).toBeInTheDocument());
    expect(screen.queryByRole('option', { name: /Old category/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('option', { name: 'Salary' })).not.toBeInTheDocument();

    await userEvent.type(screen.getByLabelText('Amount (KZT)'), '1 500,25');
    await userEvent.selectOptions(select, 'c-transport');
    await userEvent.type(screen.getByLabelText('Description'), 'Taxi');
    await userEvent.click(screen.getByRole('button', { name: 'Add transaction' }));

    await waitFor(() => expect(closed).toBe(true));
    const post = calls.find((c) => c.method === 'POST');
    expect(post?.body).toMatchObject({
      type: 'expense',
      amount: '1500.25',
      category_id: 'c-transport',
      description: 'Taxi',
      payee: null,
    });
  });

  it('shows the server error when the API rejects the request', async () => {
    mockApi({
      'GET /api/v1/categories': { body: categories },
      'POST /api/v1/transactions': {
        status: 400,
        body: { error: { code: 'category_inactive', message: "Category 'Transport' is inactive", details: null } },
      },
    });
    renderApp(<TransactionForm open onClose={() => {}} />);
    await waitFor(() => expect(screen.getByRole('option', { name: 'Transport' })).toBeInTheDocument());
    await userEvent.type(screen.getByLabelText('Amount (KZT)'), '10');
    await userEvent.selectOptions(screen.getByLabelText('Category'), 'c-transport');
    await userEvent.click(screen.getByRole('button', { name: 'Add transaction' }));
    expect(await screen.findByText("Category 'Transport' is inactive")).toBeInTheDocument();
  });
});
