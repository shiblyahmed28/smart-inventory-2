import type { FormInstance, Rule } from 'antd/es/form';
import type { TFunction } from 'i18next';
import { ApiError } from '@/api/errors';
import { contrastRatio } from '@/theme/contrast';

/**
 * Puts the server's field errors under the matching form fields (in the user's language) and returns the ones
 * that belong to no field, so the form can show them in an alert.
 */
export function applyServerErrors(form: FormInstance, error: unknown): string | null {
  if (!(error instanceof ApiError)) return null;
  const orphans: string[] = [];
  const fields: { name: string | string[]; errors: string[] }[] = [];
  for (const d of error.details) {
    // `custom_fields.ram` is the field `ram` inside the form value `custom_fields`
    const name = d.field?.includes('.') ? d.field.split('.') : d.field;
    if (name && form.getFieldInstance(name) !== undefined)
      fields.push({ name, errors: [d.message] });
    else orphans.push(d.message);
  }
  if (fields.length) form.setFields(fields);
  if (!fields.length || orphans.length) return orphans[0] ?? error.localized();
  return null;
}

export const required = (t: TFunction): Rule => ({
  required: true,
  whitespace: true,
  message: t('form.required', { ns: 'common' }),
});
export const emailRule = (t: TFunction): Rule => ({
  type: 'email',
  message: t('form.email', { ns: 'common' }),
});
export const hexRule = (t: TFunction): Rule => ({
  validator: (_, value: string | undefined) =>
    !value || /^#[0-9a-fA-F]{6}$/.test(value)
      ? Promise.resolve()
      : Promise.reject(new Error(t('form.hex', { ns: 'common' }))),
});
export const contrastRule = (t: TFunction, min = 4.5): Rule => ({
  validator: (_, value: string | undefined) =>
    !value || contrastRatio(value) >= min
      ? Promise.resolve()
      : Promise.reject(new Error(t('form.contrast', { min, ns: 'common' }))),
});

/** Empty strings become undefined so optional fields are not sent as ''. */
export const blankToUndefined = <T extends Record<string, unknown>>(values: T): T =>
  Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v === '' ? undefined : v])) as T;
