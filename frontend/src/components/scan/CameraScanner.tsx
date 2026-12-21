import { Alert, Button, Modal } from 'antd';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

interface Detector {
  detect: (source: HTMLVideoElement) => Promise<{ rawValue: string }[]>;
}
type DetectorClass = new (options: { formats: string[] }) => Detector;

const FORMATS = ['code_128', 'qr_code', 'ean_13', 'ean_8', 'upc_a', 'upc_e', 'code_39', 'itf'];
const SAME_CODE_MS = 2500;

/** Read codes with the phone or laptop camera: the browser's `BarcodeDetector`, else ZXing. A browser gives the camera
 * only to a page served over HTTPS (or on localhost). */
export default function CameraScanner({
  onScan,
  onClose,
}: {
  onScan: (value: string) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation('identification');
  const video = useRef<HTMLVideoElement>(null);
  const report = useRef(onScan);
  const track = useRef<MediaStreamTrack | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [torch, setTorch] = useState<boolean | null>(null); // null: this camera has none

  useEffect(() => {
    report.current = onScan;
  }, [onScan]);

  useEffect(() => {
    let stopped = false;
    let stream: MediaStream | undefined;
    let stopReader: (() => void) | undefined;
    const last = { value: '', at: 0 };
    const found = (value: string) => {
      const now = Date.now();
      // the camera sees the same label many times a second: take it once
      if (value === last.value && now - last.at < SAME_CODE_MS) return;
      last.value = value;
      last.at = now;
      report.current(value);
    };

    const start = async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        setProblem(t('scan.camera.insecure'));
        return;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: 'environment' },
        });
      } catch (error) {
        const denied = (error as DOMException).name === 'NotAllowedError';
        setProblem(t(denied ? 'scan.camera.denied' : 'scan.camera.none'));
        return;
      }
      const element = video.current;
      if (stopped || !element) return stream.getTracks().forEach((x) => x.stop());
      element.srcObject = stream;
      await element.play().catch(() => undefined);
      track.current = stream.getVideoTracks()[0] ?? null;
      const capable = track.current?.getCapabilities?.() as { torch?: boolean } | undefined;
      if (capable?.torch) setTorch(false);

      const Native = (window as unknown as { BarcodeDetector?: DetectorClass }).BarcodeDetector;
      if (Native) {
        const detector = new Native({ formats: FORMATS });
        const timer = window.setInterval(() => {
          void detector
            .detect(element)
            .then((codes) => codes[0] && found(codes[0].rawValue))
            .catch(() => undefined);
        }, 200);
        stopReader = () => window.clearInterval(timer);
      } else {
        const { BrowserMultiFormatReader } = await import('@zxing/browser');
        const controls = await new BrowserMultiFormatReader().decodeFromVideoElement(
          element,
          (result) => result && found(result.getText()),
        );
        stopReader = () => controls.stop();
        if (stopped) controls.stop();
      }
    };
    void start().catch(() => setProblem(t('scan.camera.none')));
    return () => {
      stopped = true;
      stopReader?.();
      stream?.getTracks().forEach((x) => x.stop());
    };
  }, [t]);

  const switchTorch = () => {
    const on = !torch;
    void track.current
      ?.applyConstraints({ advanced: [{ torch: on } as MediaTrackConstraintSet] })
      .then(() => setTorch(on))
      .catch(() => setTorch(null));
  };

  return (
    <Modal
      open
      title={t('scan.camera.title')}
      onCancel={onClose}
      footer={[
        torch !== null && (
          <Button key="torch" onClick={switchTorch}>
            {t(torch ? 'scan.camera.torchOff' : 'scan.camera.torchOn')}
          </Button>
        ),
        <Button key="close" type="primary" onClick={onClose}>
          {t('scan.camera.done')}
        </Button>,
      ]}
    >
      {problem ? (
        <Alert type="warning" showIcon title={problem} />
      ) : (
        <video
          ref={video}
          className="camera-view"
          muted
          playsInline
          aria-label={t('scan.camera.title')}
        />
      )}
    </Modal>
  );
}
