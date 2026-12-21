import { HttpResponse, http } from 'msw';
import type { Me, MePermission } from '@/api/me';
import { server } from './server';

export const perm = (code: string, over: Partial<MePermission> = {}): MePermission => ({
  code,
  name_en: code,
  name_bn: code,
  is_sensitive: false,
  everything: true,
  org_unit_ids: [],
  warehouse_ids: [],
  ...over,
});

export const ORG_A = {
  id: 'org-a',
  code: 'ORG-A',
  name_en: 'Alpha Ltd',
  name_bn: 'আলফা',
  brand_color: '',
  is_default: true,
};
export const ORG_B = {
  id: 'org-b',
  code: 'ORG-B',
  name_en: 'Beta Ltd',
  name_bn: 'বিটা',
  brand_color: '',
  is_default: false,
};

export function meFixture(over: Partial<Me> = {}): Me {
  return {
    id: 'u1',
    username: 'alice',
    email: 'alice@x.test',
    display_name: 'Alice Akter',
    is_active: true,
    is_super_admin: false,
    last_login_at: null,
    profile: { designation: 'Store keeper', phone: '', photo_path: '', org_unit: null },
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
    organizations: [ORG_A, ORG_B],
    permissions: [],
    permissions_organization: 'org-a',
    ...over,
  };
}

/** Serves /me/ (and accepts preference saves) for a page test. */
export function serveMe(me: Me) {
  server.use(
    http.get('*/api/v1/me/', () => HttpResponse.json(me)),
    http.patch('*/api/v1/me/preferences/', async ({ request }) =>
      HttpResponse.json({ ...me.preferences, ...((await request.json()) as object) }),
    ),
  );
}

export const page = <T>(results: T[]) => ({
  count: results.length,
  next: null,
  previous: null,
  results,
});
