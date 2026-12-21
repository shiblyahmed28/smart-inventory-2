import { useQuery } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useActiveOrganizationId } from './organization';

export interface MeOrganization {
  id: string;
  code: string;
  name_en: string;
  name_bn: string;
  brand_color: string;
  is_default: boolean;
}

export interface MePreferences {
  language: 'en' | 'bn';
  theme: 'classic' | 'light' | 'dark' | 'green';
  primary_color: string;
  background_color: string;
  text_color: string;
  density: 'comfortable' | 'compact';
  saved_filters: Record<string, unknown>;
  dashboard_layout_id: string;
}

export interface MeProfile {
  designation: string;
  phone: string;
  photo_path: string;
  org_unit: string | null;
}

/** One permission the user holds in `permissions_organization`, with its scope (what `effective_scope` returns). */
export interface MePermission {
  code: string;
  name_en: string;
  name_bn: string;
  is_sensitive: boolean;
  everything: boolean;
  org_unit_ids: string[];
  warehouse_ids: string[];
}

export interface Me {
  id: string;
  username: string;
  email: string;
  display_name: string;
  is_active: boolean;
  is_super_admin: boolean;
  last_login_at: string | null;
  profile: MeProfile;
  preferences: MePreferences;
  organizations: MeOrganization[];
  permissions: MePermission[];
  permissions_organization: string | null;
}

export const fetchMe = () => apiFetch<Me>('/api/v1/me/');

/** The signed-in user's own record. Pages show their own error state, so no global toast. */
export function useMe() {
  const organization = useActiveOrganizationId(); // permissions are per organization, so the record is too
  return useQuery({ queryKey: ['me', organization], queryFn: fetchMe, meta: { silent: true } });
}
