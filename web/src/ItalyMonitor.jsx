import React, {useEffect, useState} from 'react';
import ItalyMap from './ItalyMap.jsx';
import {getJSON, money} from './format.js';
import './monitor.css';

const energy = value => value == null ? '—' : value.toLocaleString('en-US', {maximumFractionDigits: 2});
const local = value => value ? new Date(value).toLocaleString('en-GB', {
  timeZone: 'Europe/Rome', dateStyle: 'medium', timeStyle: 'short'
}) : 'Unavailable';

function FlowChart({rows, hourly}) {
  const total = (row, field) => row.points.every(p => p[field] != null)
    ? row.points.reduce((sum, p) => sum + p[field], 0) : null;
  const series = rows.map(row => [total(row,'actual'), total(row,'expected')]);
  const max = Math.max(1, ...series.flat());
  return <div className="gas-chart" aria-label="Combined intake at the three monitored points">
    {series.map(([actual, expected], i) => {
      const label = hourly ? local(rows[i].start) : rows[i].day;
      return <div key={label} title={label + ' · Actual ' + energy(actual) + ' GWh · Reference ' + energy(expected) + ' GWh'}>
        {actual != null && <b style={{height: actual / max * 100 + '%'}}/>}
        {expected != null && <i style={{bottom: expected / max * 100 + '%'}}/>}
      </div>;
    })}
  </div>;
}

function Evidence({row, hourly}) {
  return <div className="gas-table">
    <table>
      <thead><tr><th>Entry point</th><th>Actual</th><th>{hourly ? '14-day median' : 'Nomination'}</th>
        {!hourly && <th>Revised plan</th>}<th>Difference</th></tr></thead>
      <tbody>{row.points.map(p => <tr key={p.name}>
        <td>{p.name}</td><td>{energy(p.actual)}</td><td>{energy(p.expected)}</td>
        {!hourly && <td>{energy(p.revised)}</td>}
        <td>{p.actual == null || p.expected == null ? '—' : energy(p.actual - p.expected)}</td>
      </tr>)}</tbody>
    </table>
    <details><summary>Source and revision times</summary>
      {row.points.map(p => <p key={p.name}><strong>{p.name}</strong> · {p.status || "Hourly"} · Flow updated {local(p.updated)}
        {!hourly && <> · First seen {local(p.observed)} · Nomination {local(p.planned_at)} · Revision {local(p.revised_at)}</>}
        {p.source && <> · <a href={p.source} target="_blank" rel="noreferrer">ENTSOG records</a></>}
      </p>)}
    </details>
  </div>;
}

export default function ItalyMonitor({onGlobe}) {
  const [data,setData] = useState(null);
  const [error,setError] = useState('');
  const [hourly,setHourly] = useState(false);
  const [day,setDay] = useState('');
  const [hour,setHour] = useState('');
  const [trade,setTrade] = useState([]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => getJSON('/api/italy',controller.signal).then(result => {
      setData(result);
      setError('');
    }).catch(e => {if(e.name !== 'AbortError') setError(e.message);});
    refresh();
    const timer = setInterval(refresh, 300000);
    Promise.all(['271121','271111'].map(product =>
      getJSON('/api/view?year=2025&flow=M&reporter=380&product='+product,controller.signal)
    )).then(results => setTrade(results.map(r => r.world_totals[0]?.value))).catch(() => setTrade([]));
    return () => {clearInterval(timer); controller.abort();};
  },[]);
  if (!data) return <p role="status">{error || 'Reading the Italian gas archive…'}</p>;
  if (!data.days.length) return <p>{data.message}</p>;
  const rows = hourly ? data.hours : data.days;
  const row = rows.find(item => hourly ? item.start === hour : item.day === day) || rows.at(-1);
  const window = rows.slice(-30);
  const latest = data.hours.at(-1);
  const brief = {
    'Investigate': 'Two consecutive hours below the historical range. Check the next reading and operator notices.',
    'Watch': 'One hour below the historical range. Check the next reading for persistence.',
    'Change offset': 'Other entry points compensated for the drop.',
    'Resolved': 'Intake returned to the reference range.',
    'Data delayed': 'Wait for a complete set of readings before interpreting the gap.',
    'Within range': 'No sustained intake shortfall at the monitored points.'
  };
  return <section className="gas-monitor" id="panel-italy" role="tabpanel" aria-labelledby="tab-italy">
    <div className="gas-heading">
      <div><div className="section-label">SNAM · ENTSOG · ITALIAN LOCAL TIME</div>
        <h2>Gas intake at three entry points</h2>
        <p>Last collection {local(data.refreshed)} · {data.days.length} gas days</p>
      </div>
      <div className="segmented-control">
        <button className={!hourly?'active':''} onClick={()=>setHourly(false)}>Daily schedule</button>
        <button className={hourly?'active':''} onClick={()=>setHourly(true)}>Hourly flows</button>
      </div>
    </div>
    {(error || data.error || data.stale) && <p className="gas-warning" role="status">
      {error || (data.error ? 'Last collection failed. Showing saved data.' : 'Hourly feed delayed. Check publication times before acting.')}
    </p>}
    {latest && <div className="gas-brief">
      <strong>Latest briefing · {local(latest.start)} · {latest.state}</strong>
      <p>{brief[latest.state]}</p>
      <p>Hourly watch threshold · at least 1 GWh and 5% below the historical reference after offsets.</p>
    </div>}
    {row && <>
      <div className="gas-heading">
        <h3>{hourly ? local(row.start) : 'Gas day ' + row.day} · {row.state}</h3>
        {hourly && <select aria-label="Hour" value={row.start} onChange={event=>setHour(event.target.value)}>
          {[...rows].reverse().map(item=><option key={item.start} value={item.start}>{local(item.start)} · {item.state}</option>)}
        </select>}
        {!hourly && <select aria-label="Gas day" value={row.day} onChange={event=>setDay(event.target.value)}>
          {[...rows].reverse().map(item=><option key={item.day}>{item.day}</option>)}
        </select>}
      </div>
      <p>GWh · {hourly ? 'Reference is the median for the same local hour over the previous 14 days.' :
        'The gas day starts at 06:00. Differences use the published nomination. Revised schedules are shown separately.'}</p>
      {row.gap != null && <p>Shortfall {energy(row.drop)} GWh · Offset by other entries {energy(row.offset)} GWh · Remaining gap {energy(row.gap)} GWh</p>}
      {!hourly && row.points.every(p=>p.revised != null && p.actual != null) &&
        <p>Actual minus revised plan {energy(row.points.reduce((sum,p)=>sum+p.actual-p.revised,0))} GWh across the three points.</p>}
      <div className="gas-evidence">
        <ItalyMap points={row.points}/>
        <Evidence row={row} hourly={hourly}/>
      </div>
      {!hourly && row.notices?.map(n=><p key={n.point+n.start}>
        {n.point} · {n.type} · {energy(n.gwh)} GWh/day · {local(n.start)} – {local(n.end)}
        {' '}<a href={n.source} target="_blank" rel="noreferrer">Source</a>
      </p>)}
      <h3>Combined intake · last {window.length} {hourly ? 'hours' : 'days'}</h3>
      <p>Teal bars show actual flows. Gold markers show the {hourly ? 'historical median' : 'nomination'}.</p>
      <FlowChart rows={window} hourly={hourly}/>
      <div className="gas-heading"><span>{hourly ? local(window[0].start) : window[0].day}</span>
        <span>{hourly ? local(window.at(-1).start) : window.at(-1).day}</span></div>
    </>}
    <div className="gas-heading">
      <div><h3>Italy · 2025 imports from the world</h3>
        <p>Natural gas {money(trade[0])} · LNG {money(trade[1])} · UN Comtrade</p></div>
      <button className="focus-action" onClick={onGlobe}>View Italy on the globe →</button>
    </div>
  </section>;
}
