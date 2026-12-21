import { Input, Modal } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

/** Type-to-confirm dialog for actions that are hard to undo (deactivate a user, reset a password, …). */
export function ConfirmDangerous(props: Props) {
  // Mounted only while open, so the typed text starts empty every time.
  return props.open ? <ConfirmDialog {...props} /> : null;
}

interface Props {
  open: boolean;
  title: string;
  text?: string;
  /** The word the user must type, e.g. the username. */
  confirmWord: string;
  okText?: string;
  loading?: boolean;
  /** When set, a reason has to be typed too; it is passed to `onConfirm`. */
  reasonLabel?: string;
  onConfirm: (reason: string) => void;
  onCancel: () => void;
}

function ConfirmDialog({
  open,
  title,
  text,
  confirmWord,
  okText,
  loading,
  reasonLabel,
  onConfirm,
  onCancel,
}: Props) {
  const { t } = useTranslation();
  const [typed, setTyped] = useState('');
  const [reason, setReason] = useState('');
  const ready = typed.trim() === confirmWord && (!reasonLabel || reason.trim() !== '');
  return (
    <Modal
      open={open}
      title={title}
      okText={okText ?? t('confirm')}
      cancelText={t('cancel')}
      okButtonProps={{ danger: true, disabled: !ready, loading }}
      onOk={() => onConfirm(reason.trim())}
      onCancel={onCancel}
      destroyOnHidden
    >
      {text && <p>{text}</p>}
      {reasonLabel && (
        <p>
          <Input.TextArea
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            aria-label={reasonLabel}
            placeholder={reasonLabel}
            maxLength={500}
            autoSize={{ minRows: 2 }}
          />
        </p>
      )}
      <p>{t('confirmDangerous.prompt', { word: confirmWord })}</p>
      <Input
        value={typed}
        onChange={(e) => setTyped(e.target.value)}
        aria-label={t('confirmDangerous.prompt', { word: confirmWord })}
        autoComplete="off"
        onPressEnter={() => ready && onConfirm(reason.trim())}
      />
    </Modal>
  );
}
