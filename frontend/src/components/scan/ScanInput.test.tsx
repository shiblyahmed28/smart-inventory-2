import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import '@/i18n';
import { ScanInput } from './ScanInput';

it('keeps taking scans after one of them failed', async () => {
  const user = userEvent.setup();
  const seen: string[] = [];
  render(
    <ScanInput
      label="Scan"
      onScan={async (value) => {
        seen.push(value);
        if (value === 'BAD') throw new Error('boom');
        return { ok: true, text: `took ${value}` };
      }}
    />,
  );
  const box = screen.getByRole('textbox', { name: 'Scan' });
  await user.type(box, 'BAD{Enter}');
  await user.type(box, 'GOOD{Enter}');
  expect(await screen.findByText('took GOOD')).toBeInTheDocument();
  expect(seen).toEqual(['BAD', 'GOOD']);
});
