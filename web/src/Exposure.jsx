import React, {useEffect, useState} from 'react';
import {getJSON, money, percent} from './format.js';

export default function Exposure({selection, onGlobe}) {
  const [data,setData] = useState(null);
  const [error,setError] = useState('');
  const [sort,setSort] = useState('value');
  const [chosen,setChosen] = useState(null);
  const {year, product, reporter} = selection;
  useEffect(() => {
    const controller = new AbortController();
    setData(null);
    setError('');
    setChosen(null);
    getJSON('/api/exposure?' + new URLSearchParams({year,product,reporter}),controller.signal)
      .then(setData).catch(e => {if(e.name !== 'AbortError') setError(e.message);});
    return () => controller.abort();
  }, [year,product,reporter]);
  if (!data) return <p role="status">{error || 'Loading supplier exposure…'}</p>;
  const partners = [...data.partners].sort((a,b) => (b[sort] ?? -Infinity) - (a[sort] ?? -Infinity));
  const selected = partners.find(p => p.code === chosen) || partners[0];
  const max = Math.max(1, ...partners.map(p=>p.value));
  return <section className="gas-monitor exposure">
    <div className="gas-heading">
      <div><h2>Supplier exposure · {year}</h2>
        <p>World imports {money(data.world)} · Top three {percent(data.top_three)} · Unreconciled value {money(data.unallocated)}</p>
      </div>
      <button className="focus-action" onClick={onGlobe}>View buyer on globe →</button>
    </div>
    <p>Shares use the buyer’s World total for HS {product}. {data.missing} suppliers have missing values.
      {!data.comparable && ' A comparable prior year is unavailable.'}</p>
    {selected && <div className="gas-heading">
      <h3>{selected.name} · share of imports</h3>
      <div className="supplier-history">{data.years.map(y=><div key={y}>
        <span>{y}</span><strong>{percent(selected.history[y])}</strong>
        <meter min="0" max="1" value={selected.history[y] || 0}/>
      </div>)}</div>
    </div>}
    <div className="gas-table">
      <table><thead><tr><th>Supplier</th>
        {Object.entries({value:'Spending',share:'World share',change:'Annual change (pp)'}).map(([key,name])=>
          <th key={key}><button onClick={()=>setSort(key)} aria-pressed={sort===key}>{name}{sort===key?' ↓':''}</button></th>)}
      </tr></thead>
      <tbody>{partners.map(p=><tr key={p.code} className={p===selected?'active':''}>
        <td><button onClick={()=>setChosen(p.code)}>{p.name}</button></td>
        <td>{money(p.value)}<meter min="0" max={max} value={p.value || 0}/></td>
        <td>{percent(p.share)}<meter min="0" max="1" value={p.share || 0}/></td>
        <td>{p.change == null ? '—' : p.change.toFixed(2)}</td>
      </tr>)}</tbody></table>
    </div>
  </section>;
}
