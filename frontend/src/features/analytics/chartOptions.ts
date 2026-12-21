import type { EChartsCoreOption } from 'echarts/core';
import { formatMoney } from '@/i18n/decimal';
import { localizeDigits } from '@/i18n/digits';
import type { ThemeTokens } from '@/theme/tokens';

/** One series of a bar chart. `colour` is a place in the theme's chart colours: the same meaning keeps the same place
 * in every chart (receipts 0, issues 2, stock 1). */
export interface Series {
  name: string;
  colour: number;
  data: number[];
}

export const RECEIPTS = 0;
export const STOCK = 1;
export const ISSUES = 2;

export function bars(
  tokens: ThemeTokens,
  language: string,
  labels: string[],
  series: Series[],
  { money = false, sideways = false }: { money?: boolean; sideways?: boolean } = {},
): EChartsCoreOption {
  const text = { color: tokens.muted };
  const shown = (value: number) =>
    money ? formatMoney(String(value), language) : localizeDigits(value, language);
  const category = {
    type: 'category' as const,
    data: labels,
    axisLabel: text,
    axisLine: { lineStyle: { color: tokens.border } },
    inverse: sideways,
  };
  const amount = {
    type: 'value' as const,
    splitNumber: sideways ? 3 : 5,
    axisLabel: {
      ...text,
      hideOverlap: true,
      formatter: (v: number) => localizeDigits(compactNumber(v, language), language),
    },
    splitLine: { lineStyle: { color: tokens.border } },
  };
  return {
    color: series.map((s) => String(tokens.chart[s.colour])),
    animation: false,
    aria: { enabled: true },
    grid: { left: 8, right: 16, top: series.length > 1 ? 32 : 8, bottom: 4, containLabel: true },
    legend: series.length > 1 ? { top: 0, textStyle: { color: tokens.text } } : { show: false },
    tooltip: {
      trigger: 'axis' as const,
      confine: true,
      backgroundColor: tokens.surface,
      borderColor: tokens.border,
      textStyle: { color: tokens.text },
      valueFormatter: (v: unknown) => shown(Number(v)),
    },
    xAxis: sideways ? amount : category,
    yAxis: sideways ? category : amount,
    series: series.map((s) => ({
      name: s.name,
      type: 'bar' as const,
      data: s.data,
      barMaxWidth: 28,
    })),
  };
}

const UNITS: Record<string, [string, string, string]> = {
  en: ['Cr', 'L', 'k'],
  bn: [' কোটি', ' লাখ', ' হাজার'],
};

/** 1500000 -> "15L": axis labels in crore, lakh and thousand, as money is read here. */
export function compactNumber(value: number, language = 'en'): string {
  const [crore, lakh, thousand] = UNITS[language] ?? UNITS.en!;
  const size = Math.abs(value);
  if (size >= 1e7) return `${+(value / 1e7).toFixed(1)}${crore}`;
  if (size >= 1e5) return `${+(value / 1e5).toFixed(1)}${lakh}`;
  if (size >= 1e3) return `${+(value / 1e3).toFixed(1)}${thousand}`;
  return String(value);
}
