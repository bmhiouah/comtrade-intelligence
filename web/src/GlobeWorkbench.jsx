import React, { Suspense, lazy, useCallback, useEffect, useMemo, useState } from 'react';
import { countryName, getJSON, money, number, percent } from './format.js';
import './globe-workbench.css';

const Globe = lazy(() => import('./Globe.jsx'));
const DEFAULT_FAMILIES = ['coal', 'crude', 'refined', 'gas', 'electricity', 'other'];
// Labels and colors describe the API taxonomy. They are not synthetic observations.
const FAMILY_LABELS = {coal:'Charbon',crude:'Pétrole brut',refined:'Produits raffinés',gas:'Gaz',electricity:'Électricité',other:'Autres produits HS27'};
const FAMILY_COLORS = {coal:'#9aa1a4',crude:'#d4a05e',refined:'#e4c47e',gas:'#6ebcaf',electricity:'#8da5e8',other:'#c49cc7'};
const QUICK_FOCUS = [['all','Vue globale'],['EU27','Union européenne'],['842','États-Unis'],['156','Chine'],['643','Russie']];

function Symbol({ children }) { return <span className="workbench-symbol" aria-hidden="true">{children}</span>; }
function safeValue(value) { return value && typeof value === 'object' ? value.value ?? value.value_usd ?? value.total_value_usd : value; }

export default function GlobeWorkbench({ meta }) {
  const years = useMemo(() => [...meta.years].map(String).sort(), [meta.years]);
  const [year,setYear] = useState(String(meta.default_year || years.at(-1) || ''));
  const [families,setFamilies] = useState(DEFAULT_FAMILIES);
  const [flow,setFlow] = useState('M');
  const [grouping,setGrouping] = useState('eu27');
  const [focus,setFocus] = useState('all');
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
    const query = new URLSearchParams({year,families:families.join(','),flow,grouping,focus,limit:String(limit)});
    getJSON(`/api/globe?${query}`,controller.signal).then(data => {
      if(!Array.isArray(data.nodes)||!Array.isArray(data.links))throw new Error('La réponse du globe local a un format inattendu.');
      setView(data);setLoading(false);
    }).catch(e => {if(e.name!=='AbortError'){setError(e.message);setView(null);setLoading(false);}});
    return()=>controller.abort();
  },[year,families,flow,grouping,focus,limit,retry]);
  const catalogue = view?.families?.length ? view.families : DEFAULT_FAMILIES.map(id=>({id,label:FAMILY_LABELS[id],color:FAMILY_COLORS[id]}));
  const focusOptions = view?.focus_options || meta.reporters || [];
  const stats=view?.stats || {};
  const nodeMap=new Map((view?.nodes || []).map(n=>[String(n.code),n]));
  const selectionLabel=selected ? countryName(selected) : focus==='all' ? 'Tous les acteurs disponibles' : focusOptions.find(n=>String(n.code)===focus)?.name || QUICK_FOCUS.find(([code])=>code===focus)?.[1] || focus;
  const toggleFamily=id=>setFamilies(current=>current.includes(id)?current.filter(f=>f!==id):[...current,id]);
  const setCountryFocus=code=>{setFocus(String(code));setSelected(null);setRoute(null);};
  const chooseCountry=useCallback(node=>{setSelected(node);setRoute(null);},[]);
  const chooseRoute=useCallback(link=>{setRoute(link);setSelected(null);},[]);
  const topRoutes=[...(view?.links || [])].sort((a,b)=>Number(b.value)-Number(a.value)).slice(0,5);
  const activeRoute=route && (view.links || []).find(l=>String(l.source)===String(route.source)&&String(l.target)===String(route.target));
  const breakdown=activeRoute ? Object.entries(activeRoute.families || {}).filter(([,v])=>Number(safeValue(v))>0).sort((a,b)=>Number(safeValue(b[1]))-Number(safeValue(a[1]))) : [];
  const hasFamilies=families.length>0;
  const readableView=view && hasFamilies ? view : view ? {...view,nodes:[],links:[]} : null;
  const badgeVerified=view?.coverage?.all_verified===true;

  return <div className="globe-workbench">
    <section className="globe-command-bar" aria-label="Périmètre du globe">
      <div className="year-control"><div className="workbench-label">ANNÉE OBSERVÉE <strong>{year || '—'}</strong></div>{years.length>1 ? <><input type="range" aria-label="Année observée" min="0" max={years.length-1} step="1" value={Math.max(0,years.indexOf(year))} onChange={e=>setYear(years[Number(e.target.value)])}/><div className="year-ticks">{years.map(y=><button key={y} onClick={()=>setYear(y)} className={y===year?'active':''} aria-pressed={y===year}>{y}</button>)}</div></> : <span className="single-year-note">Seule année disponible dans la base locale</span>}</div>
      <div className="workbench-segment"><span className="workbench-label">FLUX DÉCLARÉ</span><div className="segmented-control">{[['M','Importations'],['X','Exportations']].map(([id,label])=><button key={id} className={flow===id?'active':''} aria-pressed={flow===id} onClick={()=>setFlow(id)}>{label}</button>)}</div></div>
      <div className="workbench-segment"><span className="workbench-label">NIVEAU DE LECTURE</span><div className="segmented-control"><button className={grouping==='eu27'?'active':''} aria-pressed={grouping==='eu27'} onClick={()=>setGrouping('eu27')}>UE regroupée</button><button className={grouping==='countries'?'active':''} aria-pressed={grouping==='countries'} onClick={()=>{setGrouping('countries');if(focus==='EU27')setFocus('all');}}>Par pays</button></div></div>
      <button className="workbench-refresh" aria-label="Relire les données locales du globe" title="Actualiser depuis SQLite, sans appel Comtrade" disabled={loading} onClick={()=>setRetry(r=>r+1)}>↻</button>
    </section>
    <section className="family-controls" aria-label="Familles d’énergie"><div className="family-control-heading"><span className="workbench-label">FAMILLES D’ÉNERGIE</span><button onClick={()=>setFamilies(families.length===DEFAULT_FAMILIES.length ? [] : DEFAULT_FAMILIES)}>{families.length===DEFAULT_FAMILIES.length ? 'Tout désélectionner' : 'Tout sélectionner'}</button></div><div className="family-chips">{catalogue.map(f=><label key={f.id} className={`family-chip ${families.includes(f.id)?'checked':''}`} style={{'--family-color':f.color || FAMILY_COLORS[f.id] || '#9db9aa'}} title={f.description || f.label}><input type="checkbox" checked={families.includes(f.id)} onChange={()=>toggleFamily(f.id)}/><span className="family-check" aria-hidden="true">{families.includes(f.id)?'✓':''}</span><span className="family-color"/><span>{f.label || FAMILY_LABELS[f.id] || f.id}</span></label>)}</div></section>
    <section className="focus-toolbar" aria-label="Focalisation du globe"><span className="workbench-label">EXPLORER UN ACTEUR</span><div className="focus-chips">{QUICK_FOCUS.filter(([code])=>code!=='EU27'||grouping==='eu27').map(([code,label])=><button key={code} className={focus===code?'active':''} aria-pressed={focus===code} onClick={()=>setCountryFocus(code)}>{label}</button>)}</div><label className="focus-select"><span className="sr-only">Choisir un autre acteur</span><select value={focusOptions.some(n=>String(n.code)===focus)?focus:''} onChange={e=>e.target.value&&setCountryFocus(e.target.value)}><option value="">Autre acteur…</option>{focusOptions.filter(n=>Number(n.code)!==0 && String(n.code)!=='EU27').map(n=><option key={n.code} value={n.code}>{n.name}</option>)}</select></label></section>
    {error&&<div className="error-banner" role="alert"><Symbol>!</Symbol><div><strong>Le globe local n’est pas disponible.</strong><p>{error}</p></div><button onClick={()=>setRetry(r=>r+1)}>Réessayer</button></div>}
    <div className="workbench-layout" aria-busy={loading}>
      <section className={`visual-card globe-card workbench-globe ${loading&&view?'workbench-updating':''}`} aria-busy={loading}>
        <div className="visual-heading"><div><div className="section-label">LES GRANDS CORRIDORS, UNE LECTURE PLUS CLAIRE</div><h2>{focus==='all'?'Le monde des échanges d’énergie':selectionLabel}</h2><p>{grouping==='eu27'?'UE27 regroupée · échanges intra-UE exclus':'Acteurs individuels · relations entre pays'} <span>· {flow==='M'?'Importations déclarées':'Exportations déclarées'}</span></p></div><span className="visual-live"><span/>{year}</span></div>
        {readableView ? <Suspense fallback={<div className="globe-loading">Préparation du globe…</div>}><Globe view={readableView} selected={selected} onSelect={chooseCountry} onSelectRoute={chooseRoute} maxLinks={80} nodeMode={nodeMode}/></Suspense> : <div className="globe-loading">{loading?<><span className="spinner"/>Lecture des routes observées…</>:'Les routes ne sont pas disponibles.'}</div>}
        {loading&&view&&<div className="workbench-loading" role="status"><span className="spinner"/>Actualisation des routes…</div>}
        {!loading&&!error&&(!hasFamilies||!view?.links?.length)&&<div className="workbench-empty"><strong>{!hasFamilies?'Aucune famille sélectionnée':'Aucun corridor disponible dans ce périmètre'}</strong><p>{!hasFamilies?'Cochez une famille d’énergie pour afficher ses échanges.':'Changez les filtres ou vérifiez la couverture. Une absence de route ne signifie pas zéro échange.'}</p>{!hasFamilies&&<button onClick={()=>setFamilies(DEFAULT_FAMILIES)}>Sélectionner toutes les énergies</button>}</div>}
        <div className="globe-family-legend"><span>Couleur des routes = famille dominante</span>{catalogue.filter(f=>families.includes(f.id)).map(f=><span key={f.id}><i style={{background:f.color||FAMILY_COLORS[f.id]}}/>{f.label || FAMILY_LABELS[f.id]}</span>)}</div>
        <div className="visual-footer"><div><span className="legend-line"/>{flow==='M'?'Partenaire → déclarant':'Déclarant → partenaire'}</div><span>Glisser pour tourner · molette pour zoomer · cliquer pour explorer</span></div>
      </section>
      <aside className="globe-reading-panel">
        <div className="route-density"><div className="workbench-label">RÉDUIRE LE BRUIT VISUEL <span>{draftLimit} routes max.</span></div><input type="range" min="5" max="80" step="5" value={draftLimit} aria-label="Nombre maximal de corridors visibles" onChange={e=>setDraftLimit(Number(e.target.value))} onPointerUp={()=>setLimit(draftLimit)} onKeyUp={()=>setLimit(draftLimit)} onBlur={()=>setLimit(draftLimit)}/><div className="density-labels"><span>Principaux corridors</span><span>Plus de détails</span></div><div className="visibility-share"><strong>{hasFamilies?percent(stats.visible_share):'—'}</strong><div>de la valeur observée représentée<span>{hasFamilies?number(stats.visible_routes):'0'} routes sur {hasFamilies?number(stats.total_routes):'0'}</span></div></div><p>Le filtre conserve les routes les plus importantes. Les petites routes restent dans la base locale.</p></div>
        <div className="globe-summary"><div><span>Valeur représentée</span><strong>{hasFamilies?money(stats.visible_value_usd):'—'}</strong></div><div><span>Valeur du périmètre observé</span><strong>{hasFamilies?money(stats.total_value_usd):'—'}</strong></div>{grouping==='eu27'&&<div className="intra-eu"><span>Intra-UE exclu de cette vue</span><strong>{hasFamilies?money(stats.internal_group_value_usd):'—'}</strong></div>}</div>
        {selected&&<div className="globe-detail-card"><div className="workbench-label">ACTEUR SÉLECTIONNÉ<button aria-label="Fermer la fiche" onClick={()=>setSelected(null)}>×</button></div><h3>{countryName(selected)}</h3>{selected.member_isos?.length>1&&<p>{selected.member_isos.length} pays regroupés · hors échanges internes</p>}<div className="observed-balance"><div><span>Entrants observés</span><strong>{money(selected.inbound_value)}</strong></div><div><span>Sortants observés</span><strong>{money(selected.outbound_value)}</strong></div><div><span>Sortants − entrants</span><strong>{money(selected.net_value)}</strong></div></div><p>Direction des liens observés dans la sélection. Ce solde ne décrit pas un bilan physique national.</p><button className="focus-action" onClick={()=>setCountryFocus(selected.code)}>Isoler ses routes <span>→</span></button></div>}
        {activeRoute&&<div className="globe-detail-card"><div className="workbench-label">CORRIDOR SÉLECTIONNÉ<button aria-label="Fermer le corridor" onClick={()=>setRoute(null)}>×</button></div><h3 className="route-title">{countryName(nodeMap.get(String(activeRoute.source)))} <span>→</span> {countryName(nodeMap.get(String(activeRoute.target)))}</h3><strong className="route-detail-value">{money(activeRoute.value)}</strong><div className="route-breakdown">{breakdown.map(([id,value])=><div key={id}><span><i style={{background:catalogue.find(f=>f.id===id)?.color||FAMILY_COLORS[id]}}/>{catalogue.find(f=>f.id===id)?.label||FAMILY_LABELS[id]||id}</span><strong>{money(safeValue(value))}</strong></div>)}</div><div className="endpoint-focus"><button onClick={()=>setCountryFocus(activeRoute.source)}>Isoler l’origine</button><button onClick={()=>setCountryFocus(activeRoute.target)}>Isoler la destination</button></div></div>}
        {!selected&&!activeRoute&&<div className="top-corridors"><div className="workbench-label">PRINCIPAUX CORRIDORS VISIBLES</div>{topRoutes.length&&hasFamilies?topRoutes.map((l,i)=><button key={`${l.source}-${l.target}-${i}`} onClick={()=>chooseRoute(l)}><span className="corridor-rank">{String(i+1).padStart(2,'0')}</span><span className="corridor-names">{countryName(nodeMap.get(String(l.source)))} <i>→</i> {countryName(nodeMap.get(String(l.target)))}</span><strong>{money(l.value)}</strong></button>):<p className="corridors-empty">Aucune route à classer ici.</p>}</div>}
        <div className="node-color-control"><label htmlFor="node-color">Couleur des points</label><select id="node-color" value={nodeMode} onChange={e=>setNodeMode(e.target.value)}><option value="energy">Neutre · volume observé</option><option value="net">Sortants − entrants observés</option></select>{nodeMode==='net'&&<div className="balance-legend"><span><i/>Sortants dominants</span><span><i/>Entrants dominants</span></div>}</div>
        <div className={`globe-coverage-note ${badgeVerified?'verified':''}`}><span/>{badgeVerified?'Périmètre local vérifié':'Couverture partielle'}<p>USD courants · données disponibles uniquement. Aucun total Monde n’est dessiné.</p>{stats.omitted_area_records>0&&<p>{number(stats.omitted_area_records)} observation(s) de zones non cartographiables exclue(s).</p>}</div>
      </aside>
    </div>
    {(view?.notices||[]).length>0&&<div className="globe-notices">{view.notices.map((notice,i)=><p key={i}><Symbol>i</Symbol>{typeof notice==='string'?notice:notice.message || notice.label}</p>)}</div>}
    <p className="globe-method-note">Une route peut regrouper plusieurs produits HS6. Sa couleur indique la famille ayant la plus forte valeur ; le détail reste accessible au clic. {grouping==='eu27'?'UE27 : agrégation des 27 États membres, avec exclusion des échanges internes. ':''}Les flèches décrivent la direction du flux déclaré sélectionné ; elles ne mesurent ni des stocks, ni une dépendance énergétique exhaustive.</p>
  </div>;
}
