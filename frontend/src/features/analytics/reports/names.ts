/** The name in the reader's language; English where there is no Bangla. */
export const nameOf = (x: { name_en: string; name_bn: string }, language: string): string =>
  (language === 'bn' && x.name_bn) || x.name_en;
