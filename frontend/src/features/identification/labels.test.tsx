import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { labelTargets } from '@/features/inventory/documents/lines';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import { BarcodesTab } from './BarcodesTab';
import LabelsPage from './LabelsPage';
import { PrintLabelsButton } from './PrintLabelsButton';

const SLOW = { timeout: 8000 };
const template = {
  id: 't1',
  version: 1,
  code: 'SMALL',
  name_en: 'Small label',
  name_bn: 'ছোট লেবেল',
  layout: 'SINGLE',
  width_mm: '50.00',
  height_mm: '25.00',
  columns: 1,
  rows: 1,
  symbology: 'CODE128',
  language: 'both',
  fields: ['name', 'value'],
  is_active: true,
};

function serve(codes: string[], templates: object[] = [template]) {
  serveMe(meFixture({ permissions: codes.map((c) => perm(c)) }));
  server.use(
    http.get('*/api/v1/label-templates/', () => HttpResponse.json(page(templates))),
    http.get('*/api/v1/identifiers/', () =>
      HttpResponse.json(
        page([
          { id: 'b1', value: 'ITM-1', is_internal: true },
          { id: 'b2', value: '890103', is_internal: false },
        ]),
      ),
    ),
  );
}

describe('labels', () => {
  it('prints what was picked with the first template', async () => {
    serve(['identification.label.print']);
    let sent: unknown;
    server.use(
      http.post('*/api/v1/labels/print/', async ({ request }) => {
        sent = await request.json();
        return new HttpResponse('%PDF', { headers: { 'Content-Type': 'application/pdf' } });
      }),
    );
    URL.createObjectURL = () => 'blob:x';
    URL.revokeObjectURL = () => undefined;
    renderApp(<PrintLabelsButton targets={[{ type: 'ITEM', id: 'i1' }]} />, '/items');
    await userEvent.click(await screen.findByRole('button', { name: 'Print labels' }, SLOW));
    expect(await screen.findByText('Small label', {}, SLOW)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Download' }));
    await waitFor(
      () =>
        expect(sent).toEqual({
          template: 't1',
          format: 'PDF',
          copies: 1,
          targets: [{ type: 'ITEM', id: 'i1' }],
        }),
      SLOW,
    );
  });

  it('shows templates, and editing only to those who manage them', async () => {
    serve(['identification.label.print']);
    const first = renderApp(<LabelsPage />, '/labels');
    expect(await screen.findByText('SMALL', {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'New template' })).not.toBeInTheDocument();
    first.unmount();
    serve(['identification.label.print', 'identification.template.manage'], []);
    renderApp(<LabelsPage />, '/labels');
    expect(await screen.findByText('No templates', {}, SLOW)).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'New template' }, SLOW)).toBeInTheDocument();
  });

  it('lets an added barcode be removed, never the internal one', async () => {
    serve(['identification.identifier.manage']);
    renderApp(<BarcodesTab itemId="i1" />, '/items/i1');
    expect(await screen.findByText('890103', {}, SLOW)).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Remove' })).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'Add barcode' })).toBeInTheDocument();
  });

  it('prints the unit, else the lot, else the item, each once', () => {
    expect(
      labelTargets([
        { item: 'i1', lot: null, unit: 'u1' },
        { item: 'i2', lot: 'l1', unit: null },
        { item: 'i3', lot: null, unit: null },
        { item: 'i3', lot: null, unit: null },
      ]),
    ).toEqual([
      { type: 'UNIT', id: 'u1' },
      { type: 'LOT', id: 'l1' },
      { type: 'ITEM', id: 'i3' },
    ]);
  });
});
