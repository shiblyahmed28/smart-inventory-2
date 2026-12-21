import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import '@/i18n';
import { setFtInUnits } from '@/i18n/lengths';
import { QtyField } from './QtyField';

afterEach(() => setFtInUnits([]));

function Held({ uom, seen }: { uom: string; seen: (v: string) => void }) {
  const [value, setValue] = useState('');
  return (
    <QtyField
      aria-label="qty"
      uom={uom}
      value={value}
      onChange={(v) => {
        setValue(v);
        seen(v);
      }}
    />
  );
}

describe('QtyField (CR-103)', () => {
  it('takes feet and inches for such a unit and reports decimal feet', async () => {
    setFtInUnits(['FT']);
    const seen = vi.fn();
    render(<Held uom="FT" seen={seen} />);
    await userEvent.type(screen.getByLabelText('qty'), `712'-6"`);
    expect(screen.getByLabelText('qty')).toHaveValue(`712'-6"`);
    expect(seen).toHaveBeenLastCalledWith('712.5');
  });

  it('keeps any other unit to plain decimals', async () => {
    setFtInUnits(['FT']);
    const seen = vi.fn();
    render(<Held uom="M" seen={seen} />);
    await userEvent.type(screen.getByLabelText('qty'), `7'-6`);
    expect(screen.getByLabelText('qty')).toHaveValue('76');
  });

  it('shows a value set from outside as feet and inches', () => {
    setFtInUnits(['FT']);
    render(<QtyField aria-label="qty" uom="FT" value="3.5" />);
    expect(screen.getByLabelText('qty')).toHaveValue('3′-6″');
  });
});
