import DialogSurface from '../ui/DialogSurface';
import {powertrainLabels,worksheetTotal,partsSubtotal} from '../../features/worksheets/model';
import {money} from '../../features/records/shared';
import {ErrorState} from '../ui/StateViews';
import "../../styles/print.css";
import printStyles from "../../styles/print.css?raw";
import React, { useEffect, useRef } from "react";
import { useReactToPrint } from "react-to-print";
import { X, Printer } from "lucide-react";
import { Vehicle, ServiceJob } from "../../types";
import { useWorkshopResource } from "../../data/useWorkshopData";

interface Props {
  job: ServiceJob;
  vehicle: Vehicle;
  onClose: () => void;
}

const WorksheetPrintModal: React.FC<Props> = ({ job, vehicle, onClose }) => {
  const componentRef = useRef<HTMLDivElement>(null);

  const pending = job.companyHistory === 'Pending';
  const settingsState = useWorkshopResource("settings", undefined, false);
  const refreshSettings = settingsState.refresh;
  useEffect(() => {
    if (pending) void refreshSettings();
  }, [pending, refreshSettings]);
  const settings = pending ? settingsState.data : job.companyHistory === 'Captured' ? job.companySnapshot : null;
  const historyMissing = !pending && !settings;

  const intake = job.intake ?? {};
  const serial = `GTA-${new Date(job.date).getFullYear()}-${job.id}`;
  const date = new Date(job.date).toLocaleDateString('hu-HU');
  const company = historyMissing ? 'A korábbi cégadatok nem állnak rendelkezésre.' : settings?.companyName;
  const handlePrint = useReactToPrint({ contentRef: componentRef, ignoreGlobalStyles: true,
    pageStyle: printStyles + `\n@page { @top-center { content: "Munkalap – folytatás · ${CSS.escape(serial)} · ${CSS.escape(vehicle.licensePlate)}"; } }`, documentTitle: `Munkalap_${vehicle.licensePlate}` });
  const yesNo = (value?: boolean | null) => value == null ? 'Nincs rögzítve' : value ? 'Igen' : 'Nem';
  return <DialogSurface title="Munkalap nyomtatási előnézet" onClose={onClose} className="worksheet-preview">
    <div className="worksheet-preview-panel">
      <header><div><strong>Munkalap előnézet</strong><small>A mentett munkalap nyomtatási képe.</small></div>
        <button className="ui-button" disabled={pending && (!settingsState.loaded || settingsState.loading || !!settingsState.error)}
          onClick={() => handlePrint()}><Printer size={18}/> Nyomtatás</button>
        <button className="ui-button" onClick={onClose} aria-label="Bezárás"><X size={18}/></button></header>
      {pending && settingsState.error != null && <ErrorState message="A cégadatok nem tölthetők be." onRetry={refreshSettings}/>}
      <div className="worksheet-preview-scroll"><div className="print-wrapper" ref={componentRef}>
        <section className="print-main">
          <div className="sheet-heading"><span><b>Száma:</b> {serial}</span><h1>MUNKALAP</h1><span><b>Kelt:</b> {date}</span></div>
          <table className="print-company-table"><tbody>
            <tr><th>MEGRENDELŐ</th><th>VÁLLALKOZÁS</th></tr>
            <tr><td><Field label="Név" value={vehicle.customer?.name}/><Field label="Cím" value={vehicle.customer?.address}/>
              <Field label="Tel." value={vehicle.customer?.phoneNumber}/><Field label="Minősége" value={intake.customerRole}/></td>
              <td className="company"><strong>{company}</strong><div>{settings?.address}</div><div>{settings?.phone}</div>
              <Field label="Adószám" value={settings?.taxNumber}/>{settings?.email}</td></tr>
          </tbody></table>
          <h2>JÁRMŰ ADATOK</h2>
          <div className="vehicle-grid">
            <Field label="Frsz." value={vehicle.licensePlate}/><Field label="Gyártmány" value={vehicle.make}/><Field label="Típus" value={vehicle.model}/>
            <Field label="Km óra" value={job.odometerKm == null ? undefined : job.odometerKm+' km'}/><Field label="Alvázszám" value={vehicle.vin}/>
            <div><Field label="Üzemanyag" value={job.powertrainCode && powertrainLabels[job.powertrainCode]}/><Field label="Szint" value={intake.fuelLevel}/></div>
          </div>
          <div className="sheet-row"><Field label="Tartozékok / Egyéb" value={intake.accessories}/><Field label="Megjegyzés" value={intake.notes}/></div>
          <div className="sheet-row"><Field label="Sérülés" value={intake.damage ?? 'Nincs rögzítve'}/><Field label="Fénykép készült" value={yesNo(intake.photosTaken)}/></div>
          {intake.damageDescription && <Field label="Sérülés leírása" value={intake.damageDescription}/>}
          <h2>Hibaleírás / Megrendelt munka</h2>
          <Field label="Megrendelt munkák" value={intake.workCategories?.join(', ')}/>
          <div className="print-work-description">{job.description}</div>
          <div className="sheet-row"><Field label="Kiszerelt alkatrészeket kéri" value={yesNo(intake.removedPartsRequested)}/><Field label="Átadott anyagok" value={intake.customerMaterials}/></div>
          <div className="sheet-row"><Field label="Vállalási határidő" value={intake.deadline ? intake.deadline.replace(/-/g, '. ') + '.' : null}/><Field label="Várható javítási költség (nettó)" value={intake.estimatedNetCost == null ? null : money(intake.estimatedNetCost)}/></div>
          <p className="declaration"><b>Megrendelő nyilatkozata:</b> Az Adatvédelmi Szabályzatban illetve Vállalási Szabályzatban foglaltakat megismertem, tudomásul vettem és ennek ismeretében rendelem meg a munka elvégzését. Tudomásul veszem, hogy az általam hozott anyagokra, alkatrészekre a vállalkozó garanciát nem vállal. A jármű készre jelentése után legkésőbb 3 munkanapon belül köteles vagyok a járművet elszállítani (számla kiegyenlítése után), ezen túl a vállalkozó tárolási díjat számíthat fel. A jármű javítása után esetenként közúti próbára kerülhet sor, melyhez hozzájárulok.</p>
          <div className="sheet-row signatures"><div>A jármű fenti munkáit megrendelem és átadom:<span>(megrendelő)</span></div>
            <div>A járművet átvettem:<span>(vállalkozó képviselője)</span></div></div>
          <div className="observations"><Field label="Megrendelő észrevételei" value={intake.observations}/></div>
          <div className="sheet-row signatures"><div>Átadó: a javított jármű átadása<span>Kelt: ........................</span></div><div>Átvevő: a javított jármű átvétele<span>Kelt: ........................</span></div></div>
        </section>
        <section className="print-cost-page">
          <h2>FELHASZNÁLT ALKATRÉSZEK ÉS JAVÍTÁSI KÖLTSÉGEK</h2>
          <p><strong>{company}</strong><br/>{vehicle.make} {vehicle.model} · {date} · {job.isCompleted ? 'Befejezett' : 'Nyitott'}</p>
          <table className="print-costs" aria-label="Mentett munkalap költségei"><colgroup><col/><col/><col/><col/><col/></colgroup><thead><tr><th colSpan={5}>{serial} · {vehicle.licensePlate}</th></tr>
            <tr>{['Megnevezés','Cikkszám','Mennyiség','Egységár','Összesen'].map(s => <th key={s}>{s}</th>)}</tr></thead>
            <tbody>{job.jobParts.map((p,i) => <tr key={p.id ?? i}><td>{p.partName}</td><td>{p.partNumber || '—'}</td>
              <td>{p.quantity}</td><td>{money(p.unitPrice)}</td><td>{money(p.quantity*p.unitPrice)}</td></tr>)}
              {!job.jobParts.length && <tr><td colSpan={5}>Nincs rögzített alkatrész.</td></tr>}</tbody></table>
          <div className="cost-summary"><div className="print-totals"><Field label="Alkatrészek összesen" value={money(partsSubtotal(job.jobParts))}/>
            <Field label="Munkadíj" value={money(job.laborCost)}/><div className="sheet-field"><b>Végösszeg:</b><strong data-testid="print-total">{money(worksheetTotal(job))}</strong></div></div>
          <p className="price-note">A cikktörzsből átvett egységár bruttó. A kézzel megadott árak és a munkadíj áfatartalma külön nincs rögzítve. Az összesítés a mentett összegeket tartalmazza.</p>
          <footer>{serial} · Munkalapmelléklet · Nem számla</footer></div>
        </section>
      </div></div>
    </div>
  </DialogSurface>;
};

function Field({label,value}: {label:string; value?:string|number|null}) {
  return <div className="sheet-field"><b>{label}:</b> {value || '—'}</div>;
}

export default WorksheetPrintModal;
