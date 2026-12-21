import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import i18n from '@/i18n';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import MasterSettingsPage from './MasterSettingsPage';
import ModulesPage from './ModulesPage';
import NumberSeriesPage from './NumberSeriesPage';
import TerminologyPage from './TerminologyPage';
import { applyTerminology } from './terminology';

const setting = (over = {}) => ({
  key: 'files.max_upload_mb',
  module: 'files',
  type: 'int',
  name_en: 'Largest attachment (MB)',
  name_bn: 'সবচেয়ে বড় সংযুক্তি (এমবি)',
  help_en: '',
  help_bn: '',
  levels: ['ORGANIZATION', 'SYSTEM'],
  choices: [],
  minimum: 1,
  maximum: 100,
  is_secret: false,
  has_value: true,
  value: 25,
  default: 25,
  source: 'DEFAULT',
  ...over,
});

const admin = () =>
  serveMe(
    meFixture({
      permissions: ['settings.config.view', 'settings.config.manage'].map((c) => perm(c)),
    }),
  );

describe('MasterSettingsPage', () => {
  it('saves at organization level and then shows the new source', async () => {
    admin();
    let current = setting();
    const sent: unknown[] = [];
    server.use(
      http.get('*/api/v1/settings/', () => HttpResponse.json([current])),
      http.put('*/api/v1/settings/files.max_upload_mb/', async ({ request }) => {
        const body = (await request.json()) as { value: number | null };
        sent.push(body);
        current =
          body.value === null ? setting() : setting({ value: body.value, source: 'ORGANIZATION' });
        return HttpResponse.json(current);
      }),
    );
    renderApp(<MasterSettingsPage />);
    const u = userEvent.setup();
    expect(await screen.findByText('Product default')).toBeInTheDocument();
    const field = await screen.findByRole('spinbutton', { name: 'Largest attachment (MB)' });
    await u.clear(field);
    await u.type(field, '40');
    await u.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('Set at Organization')).toBeInTheDocument();
    expect(sent).toEqual([{ level: 'ORGANIZATION', value: 40 }]);

    await u.click(screen.getByRole('button', { name: 'Reset to inherited' }));
    expect(await screen.findByText('Product default')).toBeInTheDocument();
    expect(sent[1]).toEqual({ level: 'ORGANIZATION', value: null });
  });

  it('is read only without the manage permission', async () => {
    serveMe(meFixture({ permissions: [perm('settings.config.view')] }));
    server.use(http.get('*/api/v1/settings/', () => HttpResponse.json([setting()])));
    renderApp(<MasterSettingsPage />);
    expect(await screen.findByRole('spinbutton')).toBeDisabled();
  });

  it('a secret is write-only: the field starts empty and only says that a value is saved', async () => {
    admin();
    server.use(
      http.get('*/api/v1/settings/', () =>
        HttpResponse.json([
          setting({
            key: 'x.api_key',
            type: 'text',
            name_en: 'API key',
            is_secret: true,
            value: null,
          }),
        ]),
      ),
    );
    renderApp(<MasterSettingsPage />);
    const field = await screen.findByLabelText('API key');
    expect(field).toHaveAttribute('type', 'password');
    expect(field).toHaveValue('');
    await waitFor(() => expect(field).toHaveAttribute('placeholder', 'Saved. Type to replace it.'));
  });

  it('only the super admin may choose the system level', async () => {
    admin();
    server.use(http.get('*/api/v1/settings/', () => HttpResponse.json([setting()])));
    renderApp(<MasterSettingsPage />);
    await screen.findByText('Product default');
    expect(screen.queryByText('Whole system')).not.toBeInTheDocument();
  });

  it('shows an error state with a retry', async () => {
    admin();
    server.use(http.get('*/api/v1/settings/', () => new HttpResponse(null, { status: 500 })));
    renderApp(<MasterSettingsPage />);
    expect(await screen.findByText('The settings could not be loaded')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /retry|try again/i })).toBeInTheDocument();
  });
});

describe('ModulesPage', () => {
  it('turns a module off for the organization', async () => {
    admin();
    let sent: unknown = null;
    server.use(
      http.get('*/api/v1/feature-flags/', () =>
        HttpResponse.json([
          { key: 'rfid', name_en: 'RFID', name_bn: 'আরএফআইডি', enabled: true, source: 'DEFAULT' },
        ]),
      ),
      http.put('*/api/v1/feature-flags/rfid/', async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({});
      }),
    );
    renderApp(<ModulesPage />);
    const toggle = await screen.findByRole('switch', { name: 'RFID' });
    await waitFor(() => expect(toggle).toBeEnabled());
    await userEvent.setup().click(toggle);
    await waitFor(() => expect(sent).toEqual({ level: 'ORGANIZATION', enabled: false }));
  });
});

describe('NumberSeriesPage', () => {
  it('lists the series and shows the empty state when there are none', async () => {
    admin();
    server.use(http.get('*/api/v1/number-series/', () => HttpResponse.json(page([]))));
    renderApp(<NumberSeriesPage />);
    expect(await screen.findByText('No number series yet')).toBeInTheDocument();
  });

  it('creates a series', async () => {
    admin();
    let sent: unknown = null;
    server.use(
      http.get('*/api/v1/number-series/', () => HttpResponse.json(page([]))),
      http.post('*/api/v1/number-series/', async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({}, { status: 201 });
      }),
    );
    renderApp(<NumberSeriesPage />);
    const u = userEvent.setup();
    await u.click(await screen.findByRole('button', { name: 'New series' }));
    const dialog = await screen.findByRole('dialog');
    await u.type(within(dialog).getByLabelText('Document type'), 'requisition');
    await u.type(within(dialog).getByLabelText('Prefix'), 'REQ');
    await u.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(sent).toEqual({
        doc_type: 'requisition',
        prefix: 'REQ',
        pattern: '{PREFIX}-{YYYY}-{SEQ:6}',
        reset: 'FISCAL_YEAR',
        digits: 'latin',
      }),
    );
  });
});

describe('TerminologyPage', () => {
  it('lists the organization’s wording', async () => {
    admin();
    server.use(
      http.get('*/api/v1/terminology/', () =>
        HttpResponse.json([
          { id: 't1', key: 'menu:item.warehouses', text_en: 'Stores', text_bn: 'ভান্ডার' },
        ]),
      ),
    );
    renderApp(<TerminologyPage />);
    expect(await screen.findByText('Stores')).toBeInTheDocument();
    expect(screen.getByText('menu:item.warehouses')).toBeInTheDocument();
  });
});

describe('applyTerminology', () => {
  afterEach(() => applyTerminology(i18n, []));

  it('replaces an existing label in both languages and puts it back afterwards', () => {
    const term = { id: 't1', key: 'menu:item.warehouses', text_en: 'Stores', text_bn: 'ভান্ডার' };
    applyTerminology(i18n, [term]);
    expect(i18n.getFixedT('en')('menu:item.warehouses')).toBe('Stores');
    expect(i18n.getFixedT('bn')('menu:item.warehouses')).toBe('ভান্ডার');
    applyTerminology(i18n, []);
    expect(i18n.getFixedT('en')('menu:item.warehouses')).toBe('Warehouses');
    expect(i18n.getFixedT('bn')('menu:item.warehouses')).toBe('গুদাম');
  });

  it('leaves a language alone when the override has no text for it, and ignores unknown labels', () => {
    applyTerminology(i18n, [
      { id: 't1', key: 'menu:item.warehouses', text_en: 'Stores', text_bn: '' },
      { id: 't2', key: 'menu:item.nope', text_en: 'X', text_bn: 'X' },
    ]);
    expect(i18n.getFixedT('bn')('menu:item.warehouses')).toBe('গুদাম');
    expect(i18n.exists('menu:item.nope')).toBe(false);
  });
});
