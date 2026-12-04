import type { WorksheetIntake } from '../../types';
import Card from '../../components/ui/Card';
import { FormField, Input, Select, Textarea } from '../../components/ui/Fields';

const categories = ['Műszaki vizsgára felkészítés', 'Műszaki vizsga', 'Átvizsgálás', 'Egyéb'];

export default function IntakeFields({ value, disabled, estimateError, onChange }: {
  value: WorksheetIntake;
  disabled: boolean;
  estimateError?: string;
  onChange: (value: WorksheetIntake) => void;
}) {
  const update = (patch: Partial<WorksheetIntake>) => onChange({ ...value, ...patch });
  function choice(key: 'customerRole'|'fuelLevel'|'damage', label: string, options: string[]) {
    return <FormField label={label}><Select disabled={disabled} value={value[key] ?? ''}
      onChange={e => update({[key]: e.target.value || null})}>
      <option value="">Nincs rögzítve</option>{options.map(s => <option key={s}>{s}</option>)}
    </Select></FormField>;
  }
  function yesNo(key: 'photosTaken'|'removedPartsRequested', label: string) {
    return <FormField label={label}><Select disabled={disabled} value={String(value[key] ?? '')}
      onChange={e => update({[key]: e.target.value === '' ? null : e.target.value === 'true'})}>
      <option value="">Nincs rögzítve</option><option value="true">Igen</option><option value="false">Nem</option>
    </Select></FormField>;
  }
  function notes(key: 'accessories'|'notes'|'damageDescription'|'customerMaterials'|'observations', label: string) {
    return <FormField label={label}><Textarea disabled={disabled} rows={2} maxLength={2000}
      value={value[key] ?? ''} onChange={e => update({[key]: e.target.value || null})}/></FormField>;
  }
  return <Card><details><summary>Átvételi és átadási adatok</summary>
    {choice('customerRole','Megrendelő minősége',['tulajdonos','üzembentartó','meghatalmazott'])}
    {choice('fuelLevel','Üzemanyagszint',['Üres','1/4','1/2','3/4','Tele'])}
    {notes('accessories','Átvett tartozékok')}{notes('notes','Jármű megjegyzései')}
    {choice('damage','Sérülés',['nincs','van'])}{notes('damageDescription','Sérülés leírása')}
    {yesNo('photosTaken','Készült fénykép?')}
    <fieldset disabled={disabled}><legend>Megrendelt munka</legend>
      {categories.map(category => <label key={category} className="ws-checkbox">
        <input type="checkbox" checked={value.workCategories?.includes(category) ?? false}
          onChange={e => update({workCategories:e.target.checked ? [...(value.workCategories ?? []),category] :
            value.workCategories?.filter(c => c !== category)})}/>{category}</label>)}
    </fieldset>
    {yesNo('removedPartsRequested','Igényt tart a kiszerelt alkatrészekre?')}
    {notes('customerMaterials','Átadott anyagok')}
    <FormField label="Vállalási határidő"><Input type="date" disabled={disabled} value={value.deadline ?? ''}
      onChange={e => update({deadline:e.target.value || null})}/></FormField>
    <FormField label="Várható javítási költség (nettó Ft)" error={estimateError}><Input type="number" min="0" step="1"
      disabled={disabled} value={value.estimatedNetCost ?? ''} onChange={e => update({estimatedNetCost:
        e.target.value === '' ? null : Number(e.target.value)})}/></FormField>
    {notes('observations','Megrendelő észrevételei')}
  </details></Card>;
}
