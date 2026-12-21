import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { ApprovalTimeline } from '@/components/ApprovalTimeline';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import ChainsPage from './ChainsPage';
import InboxPage from './InboxPage';

const SLOW = { timeout: 8000 };
const get = (path: string, body: object, status = 200) =>
  http.get(`*/api/v1/${path}`, () => HttpResponse.json(body, { status }));

const approval = (over = {}) => ({
  id: 'a1',
  document_type: 'adjustment',
  document_id: 'd1',
  document_number: 'ADJ-2026-000001',
  document_version: 2,
  warehouse: 'w1',
  warehouse_code: 'WH-A',
  requester: 'u9',
  requester_name: 'Nazrul Islam',
  status: 'PENDING',
  current_step: 1,
  step_count: 2,
  created_at: '2026-12-01T04:00:00Z',
  link: '/adjustments/d1',
  workflow_name: { en: 'Two steps', bn: '' },
  mine: true,
  waiting_on: ['u2'],
  steps: [
    { order: 1, mode: 'ANY_ONE', needed: 1, approvers: [{ id: 'u1', name: 'Kamal Uddin' }] },
    { order: 2, mode: 'ANY_ONE', needed: 1, approvers: [{ id: 'u2', name: 'Sumi Akter' }] },
  ],
  actions: [
    {
      id: 'x1',
      step: 0,
      actor: 'u1',
      actor_name: 'Kamal Uddin',
      action: 'APPROVE',
      comment: 'Counted it',
      delegated_to_name: null,
      at: '2026-12-01T05:00:00Z',
    },
  ],
  ...over,
});

const timeline = (isDraft = true) => (
  <ApprovalTimeline
    documentType="adjustment"
    documentId="d1"
    warehouse="w1"
    version={2}
    isDraft={isDraft}
    submitPermission="inventory.adjustment.post"
  />
);

beforeEach(() => serveMe(meFixture({ permissions: [perm('inventory.adjustment.post')] })));

describe('ApprovalTimeline', () => {
  it('shows who answered, who is next, and takes an answer with a reason', async () => {
    let sent: unknown;
    server.use(
      get('approvals/document/', { needs_approval: true, results: [approval()] }),
      http.post('*/api/v1/approvals/a1/act/', async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(approval({ status: 'RETURNED', mine: false }));
      }),
    );
    renderApp(timeline());
    expect(await screen.findByText(/Approved by Kamal Uddin/, {}, SLOW)).toBeInTheDocument();
    expect(screen.getByText(/Sumi Akter/)).toHaveTextContent('Waiting for: Sumi Akter');
    expect(screen.queryByRole('button', { name: 'Ask for approval' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Return for changes' }));
    const confirm = screen.getAllByRole('button', { name: 'Return for changes' }).at(-1)!;
    expect(confirm).toBeDisabled(); // a reason is required
    await userEvent.type(screen.getByLabelText('Reason (required)'), 'Recount');
    await userEvent.click(confirm);
    await waitFor(() => expect(sent).toEqual({ action: 'RETURN', comment: 'Recount' }), SLOW);
  });

  it('offers to ask when the draft needs approval, and asks', async () => {
    let asked = false;
    server.use(
      get('approvals/document/', { needs_approval: true, results: [] }),
      http.post('*/api/v1/approvals/', () => {
        asked = true;
        return HttpResponse.json(approval(), { status: 201 });
      }),
    );
    renderApp(timeline());
    await userEvent.click(await screen.findByRole('button', { name: 'Ask for approval' }, SLOW));
    await waitFor(() => expect(asked).toBe(true), SLOW);
  });

  it('shows nothing when no approval is needed, and an error with a retry', async () => {
    server.use(get('approvals/document/', { needs_approval: false, results: [] }));
    const first = renderApp(timeline());
    await waitFor(() => expect(screen.queryByRole('status')).not.toBeInTheDocument(), SLOW);
    expect(screen.queryByText('Approvals')).not.toBeInTheDocument();
    first.unmount();
    server.use(get('approvals/document/', {}, 500));
    renderApp(timeline());
    expect(await screen.findByText('Approvals could not be loaded.', {}, SLOW)).toBeInTheDocument();
  });
});

describe('InboxPage', () => {
  it('lists what waits, with its document and answer buttons', async () => {
    server.use(get('approvals/inbox/', page([approval()])));
    renderApp(<InboxPage />);
    const link = await screen.findByRole('link', { name: 'ADJ-2026-000001' }, SLOW);
    expect(link).toHaveAttribute('href', '/adjustments/d1');
    expect(screen.getByText('2 of 2')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Approve' })).toBeInTheDocument();
  });

  it('says when nothing waits', async () => {
    server.use(get('approvals/inbox/', page([])));
    renderApp(<InboxPage />);
    expect(await screen.findByText('Nothing waits for you', {}, SLOW)).toBeInTheDocument();
  });
});

describe('ChainsPage', () => {
  it('creates a chain and shows who would approve a sample', async () => {
    let made: Record<string, unknown> | undefined;
    server.use(
      get('approval-workflows/', page([])),
      get('roles/', page([])),
      get('users/', page([])),
      get('categories/tree/', []),
      get('org-units/tree/', []),
      get('warehouses/', page([{ id: 'w1', code: 'WH-A', name_en: 'Central', is_active: true }])),
      http.post('*/api/v1/approval-workflows/', async ({ request }) => {
        made = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({}, { status: 201 });
      }),
      http.post('*/api/v1/approval-workflows/preview/', () =>
        HttpResponse.json({ workflow: null, auto_approved: false, steps: [] }),
      ),
    );
    renderApp(<ChainsPage />);
    await userEvent.click(await screen.findByRole('button', { name: 'New chain' }, SLOW));
    await userEvent.type(screen.getByLabelText('Name (English)'), 'Big ones');
    await userEvent.click(screen.getByLabelText('Everyone who may approve this document'));
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(made).toBeDefined(), SLOW);
    expect(made).toMatchObject({
      document_type: 'adjustment',
      name_en: 'Big ones',
      conditions: {},
      steps: [{ mode: 'ANY_ONE', min_approvals: 1, permission_holders: true, users: [] }],
    });
    await userEvent.click(screen.getByLabelText('Warehouse'));
    await userEvent.click(await screen.findByTitle(/Central/, {}, SLOW));
    await userEvent.click(screen.getByRole('button', { name: 'Show approvers' }));
    expect(await screen.findByText(/asking for approval would be refused/, {}, SLOW)).toBeVisible();
  });
});
