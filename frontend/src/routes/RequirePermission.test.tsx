import { screen } from '@testing-library/react';
import { Route, Routes } from 'react-router';
import { meFixture, perm, serveMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { RequirePermission } from './RequirePermission';

const page = (
  <Routes>
    <Route element={<RequirePermission anyOf={['rbac.role.view']} />}>
      <Route path="/admin/roles" element={<p>role editor</p>} />
    </Route>
  </Routes>
);

// BUG-001: a user without the permission who opens an admin URL saw an API error, not a "not allowed" page.
describe('RequirePermission', () => {
  it('shows a Not allowed page to a user without the permission', async () => {
    serveMe(meFixture({ permissions: [perm('users.user.view')] }));
    renderApp(page, '/admin/roles');
    expect(await screen.findByText('You are not allowed to open this page')).toBeInTheDocument();
    expect(screen.queryByText('role editor')).not.toBeInTheDocument();
  });

  it('shows the page to a user who holds the permission', async () => {
    serveMe(meFixture({ permissions: [perm('rbac.role.view')] }));
    renderApp(page, '/admin/roles');
    expect(await screen.findByText('role editor')).toBeInTheDocument();
  });

  it('shows the page to a super admin', async () => {
    serveMe(meFixture({ is_super_admin: true }));
    renderApp(page, '/admin/roles');
    expect(await screen.findByText('role editor')).toBeInTheDocument();
  });
});
