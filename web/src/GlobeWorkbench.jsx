import React, { Suspense, lazy, useCallback, useEffect, useMemo, useState } from 'react';
import { countryName, getJSON, money, number, percent } from './format.js';
import './globe-workbench.css';

const Globe = lazy(() => import('./Globe.jsx'));
const DEFAULT_FAMILIES = ['coal', 'crude', 'refined', 'gas', 'electricity', 'other'];
// Labels and colors describe the API taxonomy. They are not synthetic observations.
const FAMILY_LABELS = {coal:'Coal',crude:'Crude oil',refined:'Refined products',gas:'Gas',electricity:'Electricity',other:'Other HS27 products'};
const FAMILY_COLORS = {coal:'#9aa1a4',crude:'#d4a05e',refined:'#e4c47e',gas:'#6ebcaf',electricity:'#8da5e8',other:'#c49cc7'};
const QUICK_FOCUS = [['all','Global view'],['EU27','European Union'],['842','United States'],['156','China'],['643','Russia']];

function Symbol({ children }) { return <span className="workbench-symbol" aria-hidden="true">{children}</span>; }


export default function GlobeWorkbench({ meta, initialFocus, onFocus, initialYear, onYear, onNetwork }) {
  const years = useMemo(() => [...meta.years].map(String).sort(), [meta.years]);
  const [year,setYear] = useState(String(initialYear || meta.default_year || years.at(-1) || ''));
  useEffect(() => onYear(year), [year, onYear]);
  const [families,setFamilies] = useState(DEFAULT_FAMILIES);
  const [flow,setFlow] = useState('M');
  const [grouping,setGrouping] = useState('eu27');
  const [focus,setFocus] = useState(initialFocus);
  useEffect(() => onFocus(focus), [focus, onFocus]);
  const [direction, setDirection] = useState('both');
  const [pin, setPin] = useState('');
  const [search, setSearch] = useState('');
  const [limit,setLimit] = useState(25);
  const [draftLimit,setDraftLimit] = useState(25);
  const [nodeMode,setNodeMode] = useState('energy');
  const [view,setView] = useState(null);
  const [selected,setSelected] = useState(null);
  const [route,setRoute] = useState(null);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState('');
  const [retry,setRetry] = useState(0);
  useEffect(() => {
    if(!year) {setLoading(false);return;}
    const controller = new AbortController();
    setLoading(true);setError('');setSelected(null);setRoute(null);
    const query = new URLSearchParams({year,families:families.join(','),flow,grouping,focus,direction,pin,limit:String(limit)});
    getJSON(`/api/globe?${query}`,controller.signal).then(data => {
      if(!Array.isArray(data.nodes)||!Array.isArray(data.links))throw new Error('Unexpected globe response.');
      setView(data);setLoading(false);
    }).catch(e => {if(e.name!=='AbortError'){setError(e.message);setView(null);setLoading(false);}});
    return()=>controller.abort();
  },[year,families,flow,grouping,focus,direction,pin,limit,retry]);
  useEffect(() => {
    setPin('');
    setSearch('');
  }, [year, flow, focus, grouping, direction, families]);
  const catalogue = view?.families?.length ? view.families : DEFAULT_FAMILIES.map(id=>({id,label:FAMILY_LABELS[id],color:FAMILY_COLORS[id]}));
  const focusOptions = view?.focus_options || meta.reporters || [];
  const stats=view?.stats || {};
  const nodeMap=new Map((view?.nodes || []).map(n=>[String(n.code),n]));
  const selectionLabel=selected ? countryName(selected) : focus==='all' ? 'All available actors' : focusOptions.find(n=>String(n.code)===focus)?.name || QUICK_FOCUS.find(([code])=>code===focus)?.[1] || focus;
  const toggleFamily=id=>setFamilies(current=>current.includes(id)?current.filter(f=>f!==id):[...current,id]);
  const setCountryFocus=code=>{setFocus(String(code));setSelected(null);setRoute(null);};
  const chooseCountry=useCallback(node=>{setSelected(node);setRoute(null);},[]);
  const chooseRoute=useCallback(link=>{setRoute(link);setSelected(null);},[]);
  const topRoutes=[...(view?.links || [])].sort((a,b)=>Number(b.value)-Number(a.value)).slice(0,5);
  const activeRoute=route ? (view.links || []).find(l=>String(l.source)===String(route.source)&&String(l.target)===String(route.target)) : view?.links.find(link=>link.pinned);
  const breakdown = activeRoute ? [...catalogue].sort((a,b) =>
    (activeRoute.families[b.id] || 0) - (activeRoute.families[a.id] || 0)) : [];
  const matches = search.trim() ? (view?.route_options || []).filter(option =>
    option.label.toLowerCase().includes(search.trim().toLowerCase())).slice(0,8) : [];
  const selectedView = useMemo(() => {
    if (!view || !activeRoute) return view;
    return {...view, links: view.links.map(link => ({...link, highlighted: link === activeRoute}))};
  }, [view, activeRoute]);
  const hasFamilies=families.length>0;
  const readableView=view && hasFamilies ? selectedView : view ? {...view,nodes:[],links:[]} : null;
  const badgeVerified=view?.coverage?.all_verified===true;

  return <div className="globe-workbench">
    <section className="globe-command-bar" aria-label="Globe selection">
      <div className="year-control"><div className="workbench-label">YEAR <strong>{year || '—'}</strong></div>{years.length>1 ? <><input type="range" aria-label="Selected year" min="0" max={years.length-1} step="1" value={Math.max(0,years.indexOf(year))} onChange={e=>setYear(years[Number(e.target.value)])}/><div className="year-ticks">{years.map(y=><button key={y} onClick={()=>setYear(y)} className={y===year?'active':''} aria-pressed={y===year}>{y}</button>)}</div></> : <span className="single-year-note">Only available year</span>}</div>
      <div className="workbench-segment"><span className="workbench-label">REPORTED BY</span><div className="segmented-control">{[['M','Buyer'],['X','Seller']].map(([id,label])=><button key={id} className={flow===id?'active':''} aria-pressed={flow===id} onClick={()=>setFlow(id)}>{label}</button>)}</div></div>
      <div className="workbench-segment"><span className="workbench-label">GROUPING</span><div className="segmented-control"><button className={grouping==='eu27'?'active':''} aria-pressed={grouping==='eu27'} onClick={()=>setGrouping('eu27')}>Group EU27</button><button className={grouping==='countries'?'active':''} aria-pressed={grouping==='countries'} onClick={()=>{setGrouping('countries');if(focus==='EU27')setFocus('all');}}>By country</button></div></div>
      <button className="workbench-refresh" aria-label="Reload local globe data" title="Reload from SQLite" disabled={loading} onClick={()=>setRetry(r=>r+1)}>↻</button>
    </section>
    <section className="family-controls" aria-label="Energy families"><div className="family-control-heading"><span className="workbench-label">ENERGY FAMILIES</span><button onClick={()=>setFamilies(families.length===DEFAULT_FAMILIES.length ? [] : DEFAULT_FAMILIES)}>{families.length===DEFAULT_FAMILIES.length ? 'Clear all' : 'Select all'}</button></div><div className="family-chips">{catalogue.map(f=><label key={f.id} className={`family-chip ${families.includes(f.id)?'checked':''}`} style={{'--family-color':f.color || FAMILY_COLORS[f.id] || '#9db9aa'}} title={f.description || f.label}><input type="checkbox" checked={families.includes(f.id)} onChange={()=>toggleFamily(f.id)}/><span className="family-check" aria-hidden="true">{families.includes(f.id)?'✓':''}</span><span className="family-color"/><span>{f.label || FAMILY_LABELS[f.id] || f.id}</span></label>)}</div></section>
    <section className="focus-toolbar" aria-label="Globe focus"><span className="workbench-label">FOCUS</span><div className="focus-chips">{QUICK_FOCUS.filter(([code])=>code!=='EU27'||grouping==='eu27').map(([code,label])=><button key={code} className={focus===code?'active':''} aria-pressed={focus===code} onClick={()=>setCountryFocus(code)}>{label}</button>)}</div><label className="focus-select"><span className="sr-only">Choose another actor</span><select value={focusOptions.some(n=>String(n.code)===focus)?focus:''} onChange={e=>e.target.value&&setCountryFocus(e.target.value)}><option value="">Other actor…</option>{focusOptions.filter(n=>Number(n.code)!==0 && String(n.code)!=='EU27').map(n=><option key={n.code} value={n.code}>{n.name}</option>)}</select></label></section>
    <div className="route-tools">
      {focus !== 'all' && focus !== 'EU27' && <button onClick={()=>onNetwork(focus,year)}>Natural gas suppliers →</button>}
      {focus !== 'all' && <label>Direction
        <select value={direction} onChange={e=>setDirection(e.target.value)}>
          <option value="both">Both directions</option>
          <option value="incoming">Into selected actor</option>
          <option value="outgoing">Out of selected actor</option>
        </select>
      </label>}
      <label>Find a route
        <input type="search" value={search} placeholder="Supplier or buyer" onChange={e=>setSearch(e.target.value)}/>
      </label>
      {pin && <button onClick={()=>setPin('')}>Unpin route</button>}
      {search.trim() && <div className="route-results">
        {matches.length ? matches.map(option=><button key={option.key} onClick={()=>{
          setPin(option.key); setSearch(''); setRoute(null); setSelected(null);
        }}>{option.label} · {option.rank > limit ? 'Hidden · pin to show' : 'Visible'}</button>) :
        <p>No matching route. Check the reporting side and filters.</p>}
      </div>}
    </div>
    {error&&<div className="error-banner" role="alert"><Symbol>!</Symbol><div><strong>Local globe unavailable.</strong><p>{error}</p></div><button onClick={()=>setRetry(r=>r+1)}>Retry</button></div>}
    <div className="workbench-layout" aria-busy={loading}>
      <section className={`visual-card globe-card workbench-globe ${loading&&view?'workbench-updating':''}`} aria-busy={loading}>
        <div className="visual-heading"><div><div className="section-label">MAJOR TRADE ROUTES</div><h2>{focus==='all'?'Global energy trade':selectionLabel}</h2><p>{grouping==='eu27'?'EU27 grouped · internal trade excluded':'Individual countries'} <span>· {flow==='M'?'Reported imports':'Reported exports'}</span></p></div><span className="visual-live"><span/>{year}</span></div>
        {readableView ? <Suspense fallback={<div className="globe-loading">Loading globe…</div>}><Globe view={readableView} selected={selected} onSelect={chooseCountry} onSelectRoute={chooseRoute} maxLinks={80} nodeMode={nodeMode}/></Suspense> : <div className="globe-loading">{loading?<><span className="spinner"/>Loading routes…</>:'Routes unavailable.'}</div>}
        {loading&&view&&<div className="workbench-loading" role="status"><span className="spinner"/>Updating routes…</div>}
        {!loading&&!error&&(!hasFamilies||!view?.links?.length)&&<div className="workbench-empty"><strong>{!hasFamilies?'No family selected':'No routes in this selection'}</strong><p>{!hasFamilies?'Select an energy family to show trade.':'Check filters and coverage. Missing routes may reflect unavailable data.'}</p>{!hasFamilies&&<button onClick={()=>setFamilies(DEFAULT_FAMILIES)}>Select all energy families</button>}</div>}
        <div className="globe-family-legend"><span>Route color = largest family by value</span>{catalogue.filter(f=>families.includes(f.id)).map(f=><span key={f.id}><i style={{background:f.color||FAMILY_COLORS[f.id]}}/>{f.label || FAMILY_LABELS[f.id]}</span>)}</div>
        <div className="visual-footer"><div><span className="legend-line"/>Supplier → buyer</div><span>Drag to rotate · scroll to zoom · click to explore</span></div>
      </section>
      <aside className="globe-reading-panel">
        <div className="route-density"><div className="workbench-label">ROUTE DENSITY <span>{draftLimit} routes max.</span></div><input type="range" min="5" max="80" step="5" value={draftLimit} aria-label="Maximum visible routes" onChange={e=>setDraftLimit(Number(e.target.value))} onPointerUp={()=>setLimit(draftLimit)} onKeyUp={()=>setLimit(draftLimit)} onBlur={()=>setLimit(draftLimit)}/><div className="density-labels"><span>Top routes</span><span>More details</span></div><div className="visibility-share"><strong>{hasFamilies?percent(stats.visible_share):'—'}</strong><div>of observed value shown<span>{hasFamilies?number(stats.visible_routes):'0'} routes of {hasFamilies?number(stats.total_routes):'0'}</span></div></div><p>The largest routes are shown. Smaller routes remain in the database.</p></div>
        <div className="globe-summary"><div><span>Visible value</span><strong>{hasFamilies?money(stats.visible_value_usd):'—'}</strong></div><div><span>Observed value</span><strong>{hasFamilies?money(stats.total_value_usd):'—'}</strong></div>{grouping==='eu27'&&<div className="intra-eu"><span>Internal EU trade excluded</span><strong>{hasFamilies?money(stats.internal_group_value_usd):'—'}</strong></div>}</div>
        {selected&&<div className="globe-detail-card"><div className="workbench-label">SELECTED ACTOR<button aria-label="Close details" onClick={()=>setSelected(null)}>×</button></div><h3>{countryName(selected)}</h3>{selected.member_isos?.length>1&&<p>{selected.member_isos.length} members · internal trade excluded</p>}<div className="observed-balance"><div><span>Observed inflows</span><strong>{money(selected.inbound_value)}</strong></div><div><span>Observed outflows</span><strong>{money(selected.outbound_value)}</strong></div><div><span>Outflows − inflows</span><strong>{money(selected.net_value)}</strong></div></div><p>Balance of selected trade values in USD.</p><button className="focus-action" onClick={()=>setCountryFocus(selected.code)}>Show its routes <span>→</span></button></div>}
        {activeRoute&&<div className="globe-detail-card"><div className="workbench-label">SELECTED ROUTE<button aria-label="Close route" onClick={()=>{setRoute(null);setPin("");}}>×</button></div><h3 className="route-title">{countryName(nodeMap.get(String(activeRoute.source)))} <span>→</span> {countryName(nodeMap.get(String(activeRoute.target)))}</h3><strong className="route-detail-value">{money(activeRoute.value)}</strong><p>{year} · Reported by {countryName(nodeMap.get(String(flow === 'M' ? activeRoute.target : activeRoute.source)))}</p>
          {activeRoute.outside_limit && <p>Pinned outside the top {limit}</p>}
          <div className="product-stack">{breakdown.map(f=><span key={f.id} style={{
            background:f.color, flexGrow:activeRoute.families[f.id] || 0
          }}/>)}</div>
          <div className="route-breakdown">{breakdown.map(f=>{
            const value = activeRoute.families[f.id];
            const observed = activeRoute.observations?.[f.id];
            const detail = !families.includes(f.id) ? 'Filtered' : value != null ?
              money(value) + ' · ' + percent(value / activeRoute.value) :
              observed === null ? 'Value missing' : 'No observation';
            return <div key={f.id}><span><i style={{background:f.color}}/>{f.label}</span><strong>{detail}</strong></div>;
          })}</div>
          <p>Reverse flow · {activeRoute.reverse_value == null ? 'No observation' : money(activeRoute.reverse_value)}</p>
          <div className="endpoint-focus"><button onClick={()=>setCountryFocus(activeRoute.source)}>Focus on origin</button><button onClick={()=>setCountryFocus(activeRoute.target)}>Focus on destination</button></div></div>}
        {!selected&&!activeRoute&&<div className="top-corridors"><div className="workbench-label">TOP VISIBLE ROUTES</div>{topRoutes.length&&hasFamilies?topRoutes.map((l,i)=><button key={`${l.source}-${l.target}-${i}`} onClick={()=>chooseRoute(l)}><span className="corridor-rank">{String(i+1).padStart(2,'0')}</span><span className="corridor-names">{countryName(nodeMap.get(String(l.source)))} <i>→</i> {countryName(nodeMap.get(String(l.target)))}</span><strong>{money(l.value)}</strong></button>):<p className="corridors-empty">No routes available.</p>}</div>}
        <div className="node-color-control"><label htmlFor="node-color">Node color</label><select id="node-color" value={nodeMode} onChange={e=>setNodeMode(e.target.value)}><option value="energy">Neutral · observed value</option><option value="net">Observed outflows − inflows</option></select>{nodeMode==='net'&&<div className="balance-legend"><span><i/>Net outflow</span><span><i/>Net inflow</span></div>}</div>
        <div className={`globe-coverage-note ${badgeVerified?'verified':''}`}><span/>{badgeVerified?'Verified local scope':'Partial coverage'}<p>Current USD · available bilateral records</p>{stats.omitted_area_records>0&&<p>{number(stats.omitted_area_records)} unmapped records excluded.</p>}</div>
      </aside>
    </div>
    {(view?.notices||[]).length>0&&<div className="globe-notices">{view.notices.map((notice,i)=><p key={i}><Symbol>i</Symbol>{typeof notice==='string'?notice:notice.message || notice.label}</p>)}</div>}
    <p className="globe-method-note">Click a route to see its product mix. Color indicates the largest family by value. {grouping==='eu27'?'EU27 groups all 27 members and excludes internal trade. ':''}Arrows point from supplier to buyer.</p>
  </div>;
}
