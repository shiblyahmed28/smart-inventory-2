import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch, apiUpload } from './client';
import { useActiveOrganizationId } from './organization';
import type { Page } from './paged';

export interface Attachment {
  id: string;
  original_name: string;
  content_type: string;
  size: number;
  created_at: string;
}

export function useAttachments(ownerType: string, ownerId: string, enabled: boolean) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['attachments', org, ownerType, ownerId],
    queryFn: () =>
      apiFetch<Page<Attachment>>('/api/v1/attachments/', {
        query: { owner_type: ownerType, owner_id: ownerId, page_size: 200 },
      }),
    enabled,
    meta: { silent: true },
  });
}

export function useUploadAttachment(ownerType: string, ownerId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append('owner_type', ownerType);
      form.append('owner_id', ownerId);
      form.append('file', file);
      return apiUpload<Attachment>('/api/v1/attachments/', form);
    },
    meta: { silent: true }, // the list shows the reason next to the button
    onSuccess: () => void client.invalidateQueries({ queryKey: ['attachments'] }),
  });
}

/** A short-lived link the browser can open without a bearer token. */
export const attachmentDownloadUrl = (id: string) =>
  apiFetch<{ url: string; expires_in: number }>(`/api/v1/attachments/${id}/download-url/`);
