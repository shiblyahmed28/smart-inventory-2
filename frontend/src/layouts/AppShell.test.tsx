import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { Route, Routes } from 'react-router';
import { server } from '@/test/server';
import { renderApp } from '@/test/render';
import { AppShell } from './AppShell';

const signOut = vi.fn();
vi.mock('@/auth/AuthProvider', () => ({
  useAuth: () => ({
    signOut,
    user: { profile: { name: 'Fallback Name' } },
    status: 'authenticated',
  }),
}));

const me = {
  id: '1',
  username: 'alice',
  email: 'a@x.test',
  display_name: 'Alice Akter',
  is_active: true,
  is_super_admin: false,
  last_login_at: null,
  profile: { designation: '', phone: '', photo_path: '', org_unit: null },
  preferences: {
    language: 'en',
    theme: 'classic',
    primary_color: '',
    background_color: '',
    text_color: '',
    density: 'comfortable',
    saved_filters: {},
    dashboard_layout_id: '',
  },
  organizations: [],
  // the Inventory group of the menu needs something to show
  permissions: [
    { code: 'inventory.stock.view', everything: true, warehouse_ids: [], org_unit_ids: [] },
  ],
  permissions_organization: null,
};

function shell() {
  server.use(
    http.get('*/api/v1/me/', () => HttpResponse.json(me)),
    http.patch('*/api/v1/me/preferences/', async ({ request }) =>
      HttpResponse.json({ ...me.preferences, ...((await request.json()) as object) }),
    ),
  );
  return renderApp(
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<p>page body</p>} />
      </Route>
    </Routes>,
  );
}

describe('AppShell', () => {
  it('has the mockup structure: sidebar with grouped menu, theme switcher at its bottom, header controls', async () => {
    shell();
    const sidebar = screen.getByRole('complementary', { name: /main navigation/i });
    expect(await within(sidebar).findByText('Inventory')).toBeInTheDocument();
    expect(within(sidebar).getByRole('link', { name: /dashboard/i })).toBeInTheDocument();
    const themeBox = sidebar.querySelector('.theme-box');
    expect(themeBox).not.toBeNull();
    expect(sidebar.lastElementChild).toBe(themeBox); // pinned at the bottom
    expect(
      within(themeBox as HTMLElement).getAllByRole('button', { pressed: undefined }).length,
    ).toBeGreaterThanOrEqual(4);
    expect(screen.getByRole('combobox')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Notifications' })).toBeInTheDocument();
    expect(await screen.findByText('Alice Akter')).toBeInTheDocument();
  });

  it('switches the theme: data-theme, CSS variables, localStorage, and survives a remount', async () => {
    const user = userEvent.setup();
    const { unmount } = shell();
    const root = document.documentElement;
    expect(root.dataset.theme).toBe('classic');
    expect(root.style.getPropertyValue('--color-primary')).toBe('#1F4E79');
    const seen = new Set<string>();
    for (const [id, label, primary] of [
      ['light', 'Light', '#1677FF'],
      ['dark', 'Dark', '#4096FF'],
      ['green', 'Green', '#2E7D32'],
      ['classic', 'Classic', '#1F4E79'],
    ] as const) {
      await user.click(screen.getByRole('button', { name: label }));
      expect(root.dataset.theme).toBe(id);
      expect(root.style.getPropertyValue('--color-primary')).toBe(primary);
      expect(screen.getByRole('button', { name: label })).toHaveAttribute('aria-pressed', 'true');
      seen.add(root.style.getPropertyValue('--color-bg'));
    }
    expect(seen.size).toBeGreaterThanOrEqual(3);
    await user.click(screen.getByRole('button', { name: 'Dark' }));
    expect(window.localStorage.getItem('si-theme')).toBe('dark');
    unmount();
    root.removeAttribute('style');
    shell(); // "reload"
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(document.documentElement.style.getPropertyValue('--color-bg')).toBe('#121417');
  });

  it('toggles the language and the visible strings change', async () => {
    const user = userEvent.setup();
    shell();
    expect(await screen.findByText('Inventory')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'বাং' }));
    expect(await screen.findByText('ইনভেন্টরি')).toBeInTheDocument();
    expect(screen.queryByText('Inventory')).not.toBeInTheDocument();
    expect(document.documentElement.lang).toBe('bn');
    expect(window.localStorage.getItem('si-lang')).toBe('bn');
    expect(screen.getByRole('link', { name: /ড্যাশবোর্ড/ })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'EN' }));
    expect(await screen.findByText('Inventory')).toBeInTheDocument();
  });

  it('opens and closes the menu drawer with the menu button (mobile)', async () => {
    const user = userEvent.setup();
    const { container } = shell();
    const shellEl = container.querySelector('.shell') as HTMLElement;
    expect(shellEl).not.toHaveClass('nav-open');
    await user.click(screen.getByRole('button', { name: 'Menu' }));
    expect(shellEl).toHaveClass('nav-open');
    await user.click(screen.getByRole('link', { name: /dashboard/i }));
    expect(shellEl).not.toHaveClass('nav-open');
  });

  it('rejects a brand colour with too little contrast and accepts a good one', async () => {
    const user = userEvent.setup();
    shell();
    await user.click(screen.getByRole('button', { name: /customize colours/i }));
    const input = await screen.findByRole('textbox', { name: /primary colour/i });
    await user.clear(input);
    await user.type(input, '#FFEB3B');
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
    expect(screen.getByRole('status')).toHaveTextContent(/too light|not valid/i);
    await user.clear(input);
    await user.type(input, '#0B6E4F');
    await waitFor(() => expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled());
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(document.documentElement.style.getPropertyValue('--color-primary')).toBe('#0B6E4F'),
    );
  });

  it('signs out from the user menu', async () => {
    const user = userEvent.setup();
    shell();
    await user.click(screen.getByTestId('user-menu'));
    await user.click(await screen.findByText('Sign out'));
    expect(signOut).toHaveBeenCalled();
  });
});
