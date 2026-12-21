import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo } from 'react';
import { apiBlob, apiFetch, apiUpload } from './client';
import type { Attachment } from './files';
import { useActiveOrganizationId } from './organization';

/** An object URL of the active organization's logo, or null when it has none. */
export function useOrganizationLogo(): string | null {
  const org = useActiveOrganizationId();
  const { data } = useQuery({
    queryKey: ['organization-logo', org],
    queryFn: () => apiBlob('/api/v1/organization-logo/'),
    staleTime: 5 * 60_000,
    meta: { silent: true },
  });
  const url = useMemo(() => (data ? URL.createObjectURL(data) : null), [data]);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );
  return url;
}

export function useLogoActions(organizationId: string) {
  const client = useQueryClient();
  const done = () => {
    void client.invalidateQueries({ queryKey: ['organization-logo'] });
    void client.invalidateQueries({ queryKey: ['attachments'] });
  };
  return {
    choose: useMutation({
      mutationFn: async (file: File) => {
        const form = new FormData();
        form.append('owner_type', 'organizations.organization');
        form.append('owner_id', organizationId);
        form.append('file', file);
        const attachment = await apiUpload<Attachment>('/api/v1/attachments/', form);
        await apiFetch<null>('/api/v1/organization-logo/', {
          method: 'PUT',
          body: { attachment: attachment.id },
        });
      },
      meta: { silent: true }, // the card shows the reason
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: () => apiFetch<null>('/api/v1/organization-logo/', { method: 'DELETE' }),
      onSuccess: done,
    }),
  };
}
