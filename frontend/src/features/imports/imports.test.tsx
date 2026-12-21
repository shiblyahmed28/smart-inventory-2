import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import type { ImportJob } from '@/api/imports';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import { ImportsPage } from './ImportsPage';

const SLOW = { timeout: 8000 };
const entities = [
  {
    key: 'ITEM',
    label_en: 'Items',
    label_bn: 'পণ্য',
    columns: [
      { key: 'sku', en: 'SKU', bn: 'এসকেইউ', kind: 'code', required: false, example: '' },
      { key: 'name_en', en: 'Name', bn: 'নাম', kind: 'text', required: true, example: '' },
    ],
  },
];
const job: ImportJob = {
  id: 'j1',
  entity: 'ITEM',
  mode: 'ALL_OR_NOTHING',
  status: 'VALIDATED',
  file_name: 'items.xlsx',
  file_hash: 'abc',
  columns: ['sku', 'name_en'],
  row_count: 2,
  created_count: 1,
  updated_count: 0,
  unchanged_count: 0,
  error_count: 1,
  warnings: [],
  failure: '',
  validated_at: '2026-07-01T04:00:00Z',
  committed_at: null,
  created_at: '2026-07-01T04:00:00Z',
  created_by_name: 'Rahim',
};
const rows = [
  {
    id: 'r1',
    row_number: 2,
    data: { sku: 'A-1', name_en: 'Paper' },
    outcome: 'CREATE',
    errors: [],
    record_id: null,
  },
  {
    id: 'r2',
    row_number: 3,
    data: { sku: '', name_en: '' },
    outcome: 'ERROR',
    errors: [
      {
        column: 'name_en',
        code: 'required',
        message_en: 'Enter the English name.',
        message_bn: 'ইংরেজি নামটি দিন।',
      },
    ],
    record_id: null,
  },
];

function serve(jobs: unknown[] = [], detail: ImportJob = job) {
  serveMe(meFixture({ permissions: [perm('imports.job.run')] }));
  server.use(
    http.get('*/api/v1/import-entities/', () => HttpResponse.json(entities)),
    http.get('*/api/v1/import-jobs/', () => HttpResponse.json(page(jobs))),
    http.get('*/api/v1/import-jobs/j1/', () => HttpResponse.json(detail)),
    http.get('*/api/v1/import-jobs/j1/rows/', () => HttpResponse.json(page(rows))),
  );
}

describe('ImportsPage', () => {
  it('shows the empty history and the upload form with its steps', async () => {
    serve();
    renderApp(<ImportsPage />);
    expect(await screen.findByText('No imports yet.', {}, SLOW)).toBeInTheDocument();
    expect(screen.getByText('Upload')).toBeInTheDocument();
    expect(
      await screen.findByText('Drop an Excel (.xlsx) or CSV file here, or click to choose'),
    ).toBeInTheDocument();
    // nothing can be sent before a kind and a file are chosen
    expect(screen.getByRole('button', { name: 'Upload and check' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Download the Excel template' })).toBeDisabled();
  });

  it('shows a failed history load with a retry', async () => {
    serveMe(meFixture({ permissions: [perm('imports.job.run')] }));
    server.use(
      http.get('*/api/v1/import-entities/', () => HttpResponse.json(entities)),
      http.get('*/api/v1/import-jobs/', () => new HttpResponse(null, { status: 500 })),
    );
    renderApp(<ImportsPage />);
    expect(await screen.findByRole('button', { name: 'Try again' }, SLOW)).toBeInTheDocument();
  });

  it('uploads a file with an idempotency key and shows the check with its errors', async () => {
    serve();
    // jsdom cannot send a multipart body through MSW, so the POST alone is answered at fetch
    const realFetch = window.fetch.bind(window);
    const spy = vi
      .spyOn(window, 'fetch')
      .mockImplementation((input, init) =>
        init?.method === 'POST'
          ? Promise.resolve(Response.json(job, { status: 201 }))
          : realFetch(input, init),
      );
    try {
      const user = userEvent.setup();
      renderApp(<ImportsPage />);
      await user.click(
        await screen.findByRole('combobox', { name: 'What do you want to import?' }, SLOW),
      );
      await user.click(
        await screen.findByText('Items', { selector: '.ant-select-item-option-content' }),
      );
      const input = document.querySelector('input[type=file]') as HTMLInputElement;
      await user.upload(input, new File(['x'], 'items.xlsx'));
      await user.click(screen.getByRole('button', { name: 'Upload and check' }));
      // the preview: the row problem, and the commit that is blocked by errors
      expect(await screen.findByText(/Enter the English name\./, {}, SLOW)).toBeInTheDocument();
      const post = spy.mock.calls.find(([, init]) => init?.method === 'POST');
      const form = post?.[1]?.body as FormData;
      expect([form.get('entity'), form.get('mode')]).toEqual(['ITEM', 'ALL_OR_NOTHING']);
      expect((form.get('file') as File).name).toBe('items.xlsx');
      expect((post?.[1]?.headers as Headers).get('Idempotency-Key')).toMatch(/[0-9a-f-]{36}/);
      expect(screen.getByText(/Some rows have errors/)).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Import now' })).toBeDisabled();
      expect(screen.getByRole('button', { name: 'Download the error file' })).toBeEnabled();
    } finally {
      spy.mockRestore();
    }
  });

  it('commits a clean check and shows the result when it is done', async () => {
    const clean = { ...job, error_count: 0, row_count: 1 };
    serve([clean], clean);
    let committed = false;
    server.use(
      http.post('*/api/v1/import-jobs/j1/commit/', ({ request }) => {
        committed = request.headers.get('Idempotency-Key') !== null;
        server.use(
          http.get('*/api/v1/import-jobs/j1/', () =>
            HttpResponse.json({ ...clean, status: 'COMPLETED' }),
          ),
        );
        return HttpResponse.json({ ...clean, status: 'COMMITTING' }, { status: 202 });
      }),
    );
    const user = userEvent.setup();
    renderApp(<ImportsPage />);
    await user.click(await screen.findByRole('button', { name: 'Open' }, SLOW));
    const button = await screen.findByRole('button', { name: 'Import now' }, SLOW);
    expect(button).toBeEnabled();
    await user.click(button);
    await waitFor(() => expect(committed).toBe(true), SLOW);
    expect(
      await screen.findByText('The import is finished.', {}, { timeout: 10000 }),
    ).toBeInTheDocument();
  });

  it('warns when the same file was imported before', async () => {
    const warned = {
      ...job,
      error_count: 0,
      warnings: [
        {
          code: 'already_imported',
          message_en: 'This exact file was already imported.',
          message_bn: 'এই ফাইলটি আগেই ইম্পোর্ট করা হয়েছে।',
        },
      ],
    };
    serve([warned], warned);
    const user = userEvent.setup();
    renderApp(<ImportsPage />);
    await user.click(await screen.findByRole('button', { name: 'Open' }, SLOW));
    expect(
      await screen.findByText('This exact file was already imported.', {}, SLOW),
    ).toBeInTheDocument();
  });

  it('shows the rows of the finished check, not the waiting ones read while it was running', async () => {
    let status: 'VALIDATING' | 'VALIDATED' = 'VALIDATING';
    serve([job], job);
    server.use(
      http.get('*/api/v1/import-jobs/j1/', () => HttpResponse.json({ ...job, status })),
      http.get('*/api/v1/import-jobs/j1/rows/', () =>
        HttpResponse.json(
          page(
            rows.map((r) => ({ ...r, outcome: status === 'VALIDATING' ? 'PENDING' : r.outcome })),
          ),
        ),
      ),
    );
    const user = userEvent.setup();
    renderApp(<ImportsPage />);
    await user.click(await screen.findByRole('button', { name: 'Open' }, SLOW));
    expect(
      await screen.findByText('Checking the file. Nothing is saved yet.', {}, SLOW),
    ).toBeInTheDocument();
    expect(screen.queryByText('Waiting')).not.toBeInTheDocument();
    status = 'VALIDATED';
    expect(
      await screen.findByText('New', { selector: '.ant-tag' }, { timeout: 8000 }),
    ).toBeInTheDocument();
    expect(screen.queryByText('Waiting')).not.toBeInTheDocument();
  });
});
