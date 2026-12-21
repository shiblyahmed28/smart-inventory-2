import { Tag } from 'antd';
import { useTranslation } from 'react-i18next';
import { localName } from '@/api/masterdata';
import type { Party } from '@/api/masterdata';
import { RemotePicker } from './RemotePicker';
import type { PickerProps } from './RemotePicker';

function PartyLabel({ party, language }: { party: Party; language: string }) {
  const { t } = useTranslation('masterdata');
  return (
    <span>
      <Tag>{t(`parties.types.${party.party_type}`)}</Tag>
      {localName(party, language)}
    </span>
  );
}

/** Pick a receiver or customer of any type (user, employee, department, site, ...). */
export function PartyPicker(props: PickerProps) {
  return (
    <RemotePicker<Party>
      {...props}
      resource="parties"
      emptyKey="partyPicker"
      label={(party, language) => <PartyLabel party={party} language={language} />}
    />
  );
}
