import { Button, Checkbox, Input, Space } from 'antd';
import type { InputRef } from 'antd';
import { Suspense, lazy, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { key, noBurst, scanned } from './burst';
import { feedback } from './feedback';

const CameraScanner = lazy(() => import('./CameraScanner'));

export type ScanMethod = 'MANUAL' | 'SCAN' | 'CAMERA';
export interface ScanOutcome {
  ok: boolean;
  text: string;
}

/** The box every scan goes into: a USB or Bluetooth scanner types into it, the camera fills it, a person can type. */
export function ScanInput({
  onScan,
  disabled,
  label,
  keepDefault = false,
}: {
  onScan: (value: string, method: ScanMethod) => Promise<ScanOutcome>;
  disabled?: boolean;
  label: string;
  /** Start with the box kept ready, as on the phone scan screens. */
  keepDefault?: boolean;
}) {
  const { t } = useTranslation('identification');
  const input = useRef<InputRef>(null);
  const burst = useRef(noBurst());
  const queue = useRef<Promise<void>>(Promise.resolve());
  const [text, setText] = useState('');
  const [keep, setKeep] = useState(keepDefault);
  const [camera, setCamera] = useState(false);
  const [result, setResult] = useState<ScanOutcome | null>(null);

  // one at a time, in the order scanned: a fast second scan must see the line the first one made
  const send = (value: string, method: ScanMethod) => {
    queue.current = queue.current
      .then(async () => {
        const outcome = await onScan(value, method);
        setResult(outcome);
        feedback(outcome.ok);
      })
      // a failed beep or lookup must not stop the scans that come after it
      .catch(() => undefined);
  };

  const down = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      const value = event.currentTarget.value;
      if (value.trim()) {
        send(value, scanned(burst.current, value, event.timeStamp) ? 'SCAN' : 'MANUAL');
      }
      burst.current = noBurst();
      setText('');
    } else if (event.key.length === 1) {
      burst.current = key(burst.current, event.timeStamp);
    }
  };

  return (
    <div className="scan-box">
      <Space.Compact block>
        <Input
          ref={input}
          autoFocus={keepDefault}
          aria-label={label}
          placeholder={label}
          className="mono"
          autoComplete="off"
          disabled={disabled}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={down}
          // keep the box ready for the next scan, unless the person went to another field
          onBlur={(e) => {
            if (keep && !e.relatedTarget) window.setTimeout(() => input.current?.focus(), 0);
          }}
        />
        <Button disabled={disabled} onClick={() => setCamera(true)}>
          {t('scan.camera.open')}
        </Button>
      </Space.Compact>
      <div className="scan-under">
        <Checkbox
          checked={keep}
          disabled={disabled}
          onChange={(e) => {
            setKeep(e.target.checked);
            if (e.target.checked) input.current?.focus();
          }}
        >
          {t('scan.keepFocus')}
        </Checkbox>
        <span aria-live="polite" className={result?.ok === false ? 'scan-bad' : 'muted'}>
          {result?.text}
        </span>
      </div>
      {camera && (
        <Suspense fallback={null}>
          <CameraScanner onScan={(v) => send(v, 'CAMERA')} onClose={() => setCamera(false)} />
        </Suspense>
      )}
    </div>
  );
}
