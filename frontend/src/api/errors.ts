import i18n from '@/i18n';

/** The error envelope of docs/API.md §2. */
export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
    message_en?: string;
    message_bn?: string;
    details?: { field: string | null; code: string; message: string }[];
    request_id?: string;
  };
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly messageEn: string,
    readonly messageBn: string,
    readonly details: NonNullable<ErrorEnvelope['error']['details']>,
    readonly requestId: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }

  /** Message in the language the user sees now (server sends both). */
  localized(language: string = i18n.language): string {
    return (language === 'bn' ? this.messageBn : this.messageEn) || this.message;
  }
}

function isEnvelope(body: unknown): body is ErrorEnvelope {
  return typeof body === 'object' && body !== null && 'error' in body;
}

export function parseErrorResponse(status: number, body: unknown): ApiError {
  if (isEnvelope(body)) {
    const e = body.error;
    return new ApiError(
      status,
      e.code,
      e.message,
      e.message_en ?? e.message,
      e.message_bn ?? e.message,
      e.details ?? [],
      e.request_id ?? '',
    );
  }
  const fallback = i18n.t('errors:unknown');
  return new ApiError(status, 'unknown', fallback, fallback, fallback, [], '');
}

export function networkError(): ApiError {
  const message = i18n.t('errors:network');
  return new ApiError(0, 'network', message, message, message, [], '');
}

/** Text for a notification: the server's message in the user's language, else our own translation. */
export function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    return (
      error.localized() ||
      i18n.t(`errors:${error.code}`, { defaultValue: i18n.t('errors:unknown') })
    );
  }
  return i18n.t('errors:unknown');
}
