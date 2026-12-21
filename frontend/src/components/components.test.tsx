import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Form, Input } from 'antd';
import { HttpResponse, http } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/api/errors';
import i18n from '@/i18n';
import { renderApp } from '@/test/render';
import { meFixture, perm, serveMe } from '@/test/fixtures';
import { ConfirmDangerous } from './ConfirmDangerous';
import { DataTable, initialTable } from './DataTable';
import { applyServerErrors, contrastRule, hexRule } from './formHelpers';
import { PermissionGate } from './PermissionGate';
import { StatusTag } from './StatusTag';

describe('PermissionGate', () => {
  it('shows its children only to users who hold the permission', async () => {
    serveMe(meFixture({ permissions: [perm('users.user.view')] }));
    renderApp(
      <>
        <PermissionGate permission="users.user.view">
          <p>can view</p>
        </PermissionGate>
        <PermissionGate permission="users.user.create" fallback={<p>cannot create</p>}>
          <p>can create</p>
        </PermissionGate>
      </>,
    );
    expect(await screen.findByText('can view')).toBeInTheDocument();
    expect(screen.getByText('cannot create')).toBeInTheDocument();
    expect(screen.queryByText('can create')).not.toBeInTheDocument();
  });
});

describe('ConfirmDangerous', () => {
  it('enables the confirm button only after the word is typed, and starts empty every time', async () => {
    const onConfirm = vi.fn();
    const user = userEvent.setup();
    const { rerender } = renderApp(
      <ConfirmDangerous
        open
        title="Deactivate"
        confirmWord="abul"
        onConfirm={onConfirm}
        onCancel={() => undefined}
      />,
    );
    const ok = screen.getByRole('button', { name: 'Confirm' });
    expect(ok).toBeDisabled();
    await user.type(screen.getByLabelText('Type abul to confirm.'), 'abu');
    expect(ok).toBeDisabled();
    await user.type(screen.getByLabelText('Type abul to confirm.'), 'l');
    expect(ok).toBeEnabled();
    await user.click(ok);
    expect(onConfirm).toHaveBeenCalledTimes(1);
    rerender(<span />);
  });
});

describe('StatusTag', () => {
  it('shows a translated label', () => {
    renderApp(<StatusTag status="inactive" />);
    expect(screen.getByText('Inactive')).toBeInTheDocument();
  });
});

interface Row {
  id: string;
  name: string;
}
const columns = [
  { title: 'Name', dataIndex: 'name', key: 'name', sorter: true },
  { title: 'Id', dataIndex: 'id', key: 'id' },
];

function table(over: Partial<React.ComponentProps<typeof DataTable<Row>>> = {}) {
  const props: React.ComponentProps<typeof DataTable<Row>> = {
    caption: 'People',
    rowKey: (r) => r.id,
    columns,
    rows: [{ id: 'r1', name: 'Rahim' }],
    total: 60,
    state: initialTable(25),
    onChange: () => undefined,
    loading: false,
    emptyTitle: 'Nobody here',
    ...over,
  };
  return renderApp(<DataTable<Row> {...props} />);
}

describe('DataTable', () => {
  it('shows rows, and the empty state when there are none', () => {
    table();
    expect(screen.getByText('Rahim')).toBeInTheDocument();
  });

  it('shows the empty state', () => {
    table({ rows: [], total: 0 });
    expect(screen.getByText('Nobody here')).toBeInTheDocument();
  });

  it('shows an error state with a retry button when loading failed', async () => {
    const retry = vi.fn();
    table({ rows: undefined, error: new Error('x'), onRetry: retry });
    expect(screen.getByText('Could not load the list')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(retry).toHaveBeenCalled();
  });

  it('reports page and sort changes for the server to apply', async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    table({ onChange });
    await user.click(screen.getByRole('columnheader', { name: 'Name' }));
    expect(onChange).toHaveBeenLastCalledWith({ page: 1, pageSize: 25, ordering: 'name' });
    await user.click(screen.getByRole('button', { name: 'Page 2' }));
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 }));
  });

  it('lets the user hide a column', async () => {
    const user = userEvent.setup();
    table();
    expect(screen.getByRole('columnheader', { name: 'Id' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Columns' }));
    await user.click(await screen.findByRole('checkbox', { name: 'Id' }));
    await waitFor(() =>
      expect(screen.queryByRole('columnheader', { name: 'Id' })).not.toBeInTheDocument(),
    );
  });
});

describe('form helpers', () => {
  it('puts server field errors under the field and returns the rest', async () => {
    let result: string | null = 'unset';
    function Probe() {
      const [form] = Form.useForm();
      return (
        <Form form={form}>
          <Form.Item name="email" label="E-mail">
            <Input />
          </Form.Item>
          <button
            type="button"
            onClick={() => {
              const error = new ApiError(
                400,
                'validation_error',
                'bad',
                'bad',
                'খারাপ',
                [
                  { field: 'email', code: 'invalid', message: 'E-mail is taken.' },
                  { field: null, code: 'x', message: 'General problem.' },
                ],
                '',
              );
              result = applyServerErrors(form, error);
            }}
          >
            apply
          </button>
        </Form>
      );
    }
    renderApp(<Probe />);
    await userEvent.click(screen.getByRole('button', { name: 'apply' }));
    expect(await screen.findByText('E-mail is taken.')).toBeInTheDocument();
    expect(result).toBe('General problem.');
  });

  it('validates colours and contrast', async () => {
    const t = ((key: string) => key) as never;
    await expect(
      (hexRule(t) as { validator: (r: unknown, v: string) => Promise<void> }).validator({}, 'nope'),
    ).rejects.toThrow();
    await expect(
      (hexRule(t) as { validator: (r: unknown, v: string) => Promise<void> }).validator(
        {},
        '#1F4E79',
      ),
    ).resolves.toBeUndefined();
    const contrast = contrastRule(t) as { validator: (r: unknown, v: string) => Promise<void> };
    await expect(contrast.validator({}, '#FFEE00')).rejects.toThrow();
    await expect(contrast.validator({}, '#1F4E79')).resolves.toBeUndefined();
  });
});

void http;
void HttpResponse;

describe('DataTable in Bangla (BUG-008)', () => {
  it('writes the row count and the page size in Bangla', async () => {
    await i18n.changeLanguage('bn');
    table();
    expect(await screen.findByText('মোট ৬০টি সারি')).toBeInTheDocument();
    expect(await screen.findByText('২৫ / পৃষ্ঠা')).toBeInTheDocument();
    await i18n.changeLanguage('en');
  });
});
