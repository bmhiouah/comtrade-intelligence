import React, { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { countryName, getJSON, isGeoNode, money, number, percent, usableLinks } from './format.js';
import Exposure from './Exposure.jsx';
import ItalyMonitor from './ItalyMonitor.jsx';
import {directTrade} from './networkFocus.js';
import Network from './Network.jsx';
import GlobeWorkbench from './GlobeWorkbench.jsx';

const Globe = lazy(() => import('./Globe.jsx'));
const TABS = [ ['globe', 'Globe 3D', 'globe'], ['network', 'Trade Network', 'network'], ['italy', 'Italy Gas Monitor', 'database'], ['coverage', 'Data & Method', 'layers'] ];

export function Icon({ name, size = 20, ...props }) {
  const paths = {
    globe: <><circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18M5 6.5c4 2 10 2 14 0M5 17.5c4-2 10-2 14 0"/></>,
    network: <><circle cx="5" cy="12" r="2.5"/><circle cx="18" cy="5" r="2.5"/><circle cx="18" cy="19" r="2.5"/><path d="m7 11 8.5-4.5M7 13l8.5 4.5M18 7.5v9"/></>,
    layers: <><path d="m12 3 10 5-10 5L2 8l10-5ZM3 12l9 4.5 9-4.5M3 16l9 4.5 9-4.5"/></>,
    arrow: <path d="M5 12h14m-5-5 5 5-5 5"/>,
    down: <path d="m6 9 6 6 6-6"/>,
    check: <path d="m5 12 4 4L19 6"/>,
    info: <><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7v.1"/></>,
    refresh: <><path d="M20 7v5h-5M4 17v-5h5"/><path d="M6 6a8 8 0 0 1 13 3M5 15a8 8 0 0 0 13 3"/></>,
    cross: <path d="m6 6 12 12M18 6 6 18"/>,
    cursor: <path d="m4 3 6 17 3-7 7-3L4 3Z"/>,
    database: <><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/></>,
    chart: <><path d="M4 3v17h17M8 16v-5M13 16V7M18 16V4"/></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>{paths[name] || paths.info}</svg>;
}

function CoverageBadge({ coverage }) {
  const verified = coverage?.all_verified === true;
  return <span className={`coverage-badge ${verified ? 'verified' : ''}`} title={verified ? 'All planned batches passed validation. Global coverage may vary.' : 'Only available observations are shown.'}><span />{verified ? 'Verified scope' : 'Partial coverage'}</span>;
}

function Metric({ icon, label, value, detail }) {
  return <div className="metric"><div className="metric-top"><span>{label}</span><Icon name={icon} size={17}/></div><div className="metric-value">{value}</div><div className="metric-detail">{detail}</div></div>;
}

function Filter({ label, children, ...props }) {
  return <label className="filter"><span>{label}</span><div className="select-wrap"><select {...props}>{children}</select><Icon name="down" size={14}/></div></label>;
}

function EmptyState({ title, children, compact = false }) {
  return <div className={`empty-state ${compact ? 'compact' : ''}`}><div className="empty-icon"><Icon name="network" size={26}/></div><h3>{title}</h3><p>{children}</p></div>;
}

function CountryPanel({ node, view, onClose, onReporter, canReport }) {
  const countryLinks = directTrade(view, node).links;
  const total = countryLinks.reduce((sum, l) => sum + (l.value == null ? 0 : Number(l.value) || 0), 0);
  const inbound = countryLinks.filter(l => String(l.target) === String(node.code)).reduce((s, l) => s + (Number(l.value) || 0), 0);
  const outbound = countryLinks.filter(l => String(l.source) === String(node.code)).reduce((s, l) => s + (Number(l.value) || 0), 0);
  return <div className="country-panel"><div className="section-label">SELECTED COUNTRY<button className="icon-button" aria-label="Close country details" onClick={onClose}><Icon name="cross" size={16}/></button></div><div className="country-heading"><span className="country-initial">{node.iso || '·'}</span><h3>{countryName(node)}</h3></div><div className="country-total">{money(total)}</div><p className="small-copy">Direct trade across the available links.</p><div className="country-split"><div><span>Inflows</span><strong>{money(inbound)}</strong></div><div><span>Outflows</span><strong>{money(outbound)}</strong></div></div>{canReport && <button className="text-button" onClick={() => onReporter(String(node.code))}>Set as reporter <Icon name="arrow" size={16}/></button>}</div>;
}

function PartnerPanel({ view, selected, onSelect, onReporter, reporters }) {
  const focus = selected && directTrade(view, selected);
  const partners = focus ? focus.partners.map(p => ({...p, share: focus.total ? p.value / focus.total : null})) : view.top_partners || [];
  const nodes = view.nodes || [];
  const denominator = focus ? 'Share of this country’s direct trade in the selection.' : 'Share of selected bilateral trade value.';
  return <aside className="insights-panel">
    {selected && <CountryPanel node={selected} view={view} onClose={() => onSelect(null)} onReporter={onReporter} canReport={reporters.some(r => String(r.code) === String(selected.code))}/>}
    <div className="insights-heading"><div><div className="section-label">TRADE FLOWS</div><h3>{focus ? "Direct partners" : "Top partners"}</h3></div><Icon name="chart"/></div>
    <p className="small-copy">Ranked by observed trade value.</p>
    {partners.length ? <div className="partner-list">{partners.slice(0, focus ? 12 : 6).map((p, i) => <button key={`${p.code}-${i}`} className={`partner ${selected && String(selected.code) === String(p.code) ? 'active' : ''}`} onClick={() => onSelect(nodes.find(n => String(n.code) === String(p.code)) || p)}><div className="partner-label"><span className="partner-rank">{String(i + 1).padStart(2, '0')}</span><span className="partner-name">{p.name || `Zone ${p.code}`}</span><strong>{money(p.value)}</strong></div><div className="partner-bottom"><div className="bar-track"><div style={{ width: `${Math.min(100, Math.max(0, Number(p.share) * 100 || 0))}%` }}/></div><span>{percent(p.share)}</span></div></button>)}</div> : <EmptyState title="No bilateral breakdown" compact>Partner rankings require bilateral data.</EmptyState>}
    <div className="denominator-note"><Icon name="info" size={16}/><span>{denominator}</span></div>
    <div className="reading-note"><span className="note-kicker">COMPARISON NOTES</span><p>Missing links indicate unobserved trade.</p></div>
  </aside>;
}

function Coverage({ meta, view }) {
  const coverage = view.coverage || {};
  const stats = view.stats || {};
  const worlds = view.world_totals || [];
  const fields = [
    ['Selected year', view.selection?.year],
    ['Available reporters', number(coverage.annual?.[view.selection?.year]?.available)],
    ['Unavailable datasets', number(coverage.annual?.[view.selection?.year]?.unavailable)],
    ['HS revisions', coverage.annual?.[view.selection?.year]?.revisions?.join(', ') || '—'],
    ['Published', coverage.published_at ? new Date(coverage.published_at).toLocaleString('en-GB') : 'Unavailable'],
    ['Verified batches', number(coverage.verified_partitions) + ' / ' + number(coverage.partition_count)],
    ['Source records', number(coverage.expected_rows)],
    ['Reconciled records', number(coverage.observed_rows)],
    ['Unavailable reporter-years', number(coverage.source_gap_count)],
    ['Scope status', coverage.all_verified ? 'Verified batches' : 'Partial or unverified'],
    ['Local source status', coverage.state || 'Unknown'],
    ['Selected records', number(stats.records)],
    ['Missing values', number(stats.missing_values)],
    ['Unmapped records', number(stats.unmapped_records)],
    ['Available World totals', number(worlds.length)],
    ['Records in latest verified scope', number(meta.counts?.records)],
    ['Bilateral records in latest scope', number(meta.counts?.bilateral_records)],
  ];
  const control = coverage.controls?.[view.selection?.year + ':' + view.selection?.flow + ':world'];
  return <div className="coverage-layout"><section className="method-card"><div className="section-label">DATA COVERAGE</div><h2>Coverage of this selection</h2><p>Each view uses locally available records. Check coverage before comparing countries.</p><div className="coverage-table">{fields.map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>{coverage.message && <p className="coverage-message">{coverage.message}</p>}</section><section className="method-card method-rules"><div className="section-label">METHOD</div><h3>How to read the data</h3><ol><li><strong>Trade direction</strong><p>Imports run from partner to reporter. Exports run from reporter to partner. Each view uses one reporting side.</p></li><li><strong>Observed exposure</strong><p>Partner shares use the observed bilateral value for the selected product and flow.</p></li><li><strong>World totals</strong><p>World totals (code 0) are shown separately from bilateral trade.</p></li></ol><h3>Annual collections</h3>
    <div className="coverage-table">{meta.jobs?.map(job=><div key={job.name}>
      <span>{job.periods.join('–')} · {job.verified ? 'Verified' : job.failed ? 'Paused' : 'Pending verification'}</span>
      <strong>{job.completed} / {job.batches} batches</strong>
    </div>)}</div>
    {control && <p>World chapter totals matched {number(control.matched_cells)} of {number(control.control_cells)} control cells. Differences may arise from withheld detail or reporting conventions.</p>}
    <div className="source-box"><Icon name="database"/><div><strong>UN Comtrade · local SQLite database</strong><span>Trade values in current USD.</span></div></div></section></div>;
}

export default function App() {
  const [meta, setMeta] = useState(null);
  const [view, setView] = useState(null);
  const [selection, setSelection] = useState(null);
  const [globeYear, setGlobeYear] = useState(null);
  const [globeFocus, setGlobeFocus] = useState('all');
  const [tab, setTab] = useState('globe');
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError('');
    getJSON('/api/meta', controller.signal).then(data => {
      if (!Array.isArray(data.years) || !Array.isArray(data.products) || !Array.isArray(data.reporters)) throw new Error('Unexpected metadata format.');
      setMeta(data);
      setSelection({ year: String(data.default_year || data.years.at(-1) || ''), product: data.default_product || data.products[0]?.code || '', flow: data.default_flow || 'M', reporter: 'all' });
      if (!data.years.length || !data.products.length) setLoading(false);
    }).catch(e => { if (e.name !== 'AbortError') { setError(e.message); setLoading(false); } });
    return () => controller.abort();
  }, [attempt]);

  useEffect(() => {
    if (!selection?.year || !selection?.product) return;
    if (tab === 'globe' || tab === 'italy') { setLoading(false); setError(''); return; }
    const controller = new AbortController();
    setLoading(true); setError(''); setSelected(null);
    getJSON(`/api/view?${new URLSearchParams(selection)}`, controller.signal).then(data => {
      if (!Array.isArray(data.nodes) || !Array.isArray(data.links)) throw new Error('Unexpected view response.');
      setView(data); setLoading(false);
    }).catch(e => { if (e.name !== 'AbortError') { setError(e.message); setLoading(false); } });
    return () => controller.abort();
  }, [selection, tab]);

  useEffect(() => {
    if (tab !== 'coverage') return;
    const controller = new AbortController();
    getJSON('/api/meta',controller.signal).then(setMeta).catch(error=>{
      if (error.name !== 'AbortError') setError(error.message);
    });
    return () => controller.abort();
  }, [tab]);
  const change = (key, value) => setSelection(current => ({ ...current, [key]: value }));
  const links = useMemo(() => usableLinks(view), [view]);
  const geoCount = useMemo(() => new Set(links.flatMap(l => [String(l.source), String(l.target)])).size, [links]);
  const product = meta?.products?.find(p => String(p.code) === String(selection?.product));
  const stats = view?.stats || {};
  const coverage = view?.coverage || meta?.coverage;
  const totalWorldValue = (view?.world_totals || []).reduce((sum, r) => sum + (Number(r.value ?? r.primary_value_usd ?? r.primaryValue) || 0), 0);

  return <div className="app-shell">
    <header className="app-header"><a href="/" className="brand" aria-label="Comtrade Intelligence home"><img src="/mark.svg" alt=""/><span>Comtrade <strong>Intelligence</strong><small>TRADE DATA EXPLORER</small></span></a><div className="header-right"><span className="local-indicator"><span/>Local workspace</span><span className="source-pill">{tab === "italy" ? "ENTSOG" : "UN COMTRADE"}</span></div></header>
    <main>
      <section className="page-heading"><div><div className="eyebrow"><span/>TRADE OBSERVATORY</div><h1>Energy trade</h1><p>Explore trade routes and check the underlying data.</p></div>{tab !== 'globe' && tab !== 'italy' && <CoverageBadge coverage={coverage}/>}</section>
      {meta && selection && tab !== 'globe' && tab !== 'italy' && <section className="filters" aria-label="Data filters"><div className="filter-intro"><Icon name="layers"/><span>Selection</span></div><Filter label="Year" value={selection.year} onChange={e => change('year', e.target.value)}>{meta.years.map(y => <option key={y} value={y}>{y}</option>)}</Filter><Filter label="Product · HS6" value={selection.product} onChange={e => change('product', e.target.value)} className="product-select">{meta.products.map(p => <option key={p.code} value={p.code}>{p.code} · {p.label || p.label_fr || p.name}</option>)}</Filter><Filter label="Reported flow" value={selection.flow} onChange={e => change('flow', e.target.value)}><option value="M">Imports</option><option value="X">Exports</option></Filter><Filter label="Reporter" value={selection.reporter} onChange={e => change('reporter', e.target.value)}><option value="all">All available reporters</option>{meta.reporters.filter(r => Number(r.code) !== 0).map(r => <option key={r.code} value={r.code}>{r.name}</option>)}</Filter><button className="refresh-button" onClick={() => setSelection(current => ({...current}))} disabled={loading} title="Reload from local database" aria-label="Refresh local view"><Icon name="refresh" size={18}/></button></section>}
      {error && (tab !== 'globe' && tab !== 'italy' || !meta) && <div className="error-banner" role="alert"><Icon name="info"/><div><strong>Local view unavailable.</strong><p>{error}</p></div><button onClick={() => { setView(null); setAttempt(a => a + 1); }}>Retry</button></div>}
      {!error && meta && !meta.years.length && <EmptyState title="Waiting for first import">Views will appear after the first data import.</EmptyState>}
      {view && !error && tab !== 'globe' && tab !== 'italy' && <>
        <section className={`metrics ${loading ? 'is-loading' : ''}`} aria-label="Selection metrics" aria-busy={loading}>
          <Metric icon="chart" label="Observed bilateral value" value={money(stats.visible_value_usd)} detail="Current USD · active selection"/>
          <Metric icon="globe" label="Mapped countries" value={number(geoCount)} detail={`${number(links.length)} link${ links.length > 1 ? 's' : ''} mapped`}/>
          <Metric icon="database" label="Selected records" value={number(stats.records)} detail={`${number(stats.missing_values)} missing values`}/>
          <Metric icon="layers" label="World totals" value={number(view.world_totals?.length ?? 0)} detail={view.world_totals?.length ? `${money(totalWorldValue)} · separate totals` : 'No totals available'}/>
        </section>
      </>}
      {meta && selection && <div className="view-toolbar"><div className="tabs" role="tablist" aria-label="View">{TABS.map(([id, label, icon]) => <button key={id} role="tab" id={`tab-${id}`} aria-controls={`panel-${id}`} aria-selected={tab === id} onClick={() => setTab(id)} className={tab === id ? 'active' : ''}><Icon name={icon} size={18}/>{label}</button>)}</div>{tab !== 'globe' && tab !== 'italy' && <div className="selection-caption"><span className="selection-dot"/>{selection.year}<span className="caption-separator">/</span>HS {selection.product}<span className="caption-separator">/</span>{selection.flow === 'M' ? 'Imports' : 'Exports'}</div>}</div>}
      {meta && tab === 'italy' && <ItalyMonitor onGlobe={()=>{setGlobeFocus('380'); setGlobeYear("2025"); setTab('globe');}}/>}
      {meta && tab === 'globe' && <section id="panel-globe" role="tabpanel" aria-labelledby="tab-globe"><GlobeWorkbench meta={meta} initialFocus={globeFocus} onFocus={setGlobeFocus} initialYear={globeYear} onYear={setGlobeYear} onNetwork={(reporter,year)=>{setSelection({...selection, reporter,year,flow:"M",product:"271121"});setTab("network");}}/></section>}
      {view && !error && tab !== 'globe' && tab !== 'italy' && <>
        <section id={`panel-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`} className={`view-content ${loading ? 'is-loading' : ''}`} aria-busy={loading}>
          {tab === 'coverage' ? <Coverage meta={meta} view={view}/> : <div className="explorer-grid"><div className={`visual-card ${tab === 'globe' ? 'globe-card' : 'network-card'}`}><div className="visual-heading"><div><div className="section-label">{tab === 'globe' ? 'GEOGRAPHY' : 'TRADE RELATIONSHIPS'}</div><h2>{tab === 'globe' ? 'Trade routes' : selected ? countryName(selected) + ' · direct trade' : 'Trading partners'}</h2><p>{product?.label || product?.label_fr || product?.name || `Product HS ${selection.product}`}</p></div><span className="visual-live"><span/>{selection.year}</span></div>{tab === 'globe' ? <Suspense fallback={<div className="globe-loading">Loading globe…</div>}><Globe view={view} selected={selected} onSelect={setSelected}/></Suspense> : <Network view={view} selected={selected} onSelect={setSelected}/>}{!links.length && <div className="no-arcs-note"><Icon name="info" size={18}/><div><strong>No bilateral routes available</strong><span>{view.world_totals?.length ? 'World totals are available without partner details.' : 'No mappable links in this selection.'}</span></div></div>}<div className="visual-footer"><div><span className="legend-line"/>{selection.flow === 'M' ? 'Partner → reporter' : 'Reporter → partner'}</div><span>{tab === 'globe' ? 'Drag to rotate · scroll to zoom' : selected ? 'Click the center again or close its details to restore all countries' : 'Drag a country · click to focus'}</span></div></div><PartnerPanel view={view} selected={selected} onSelect={node=>setSelected(node && String(node.code) === String(selected?.code) ? null : node)} onReporter={value => change('reporter', value)} reporters={meta.reporters}/></div>}
        </section>
      </>}
      {tab === 'network' && selection?.reporter !== 'all' && selection?.flow === 'M' && !error &&
        <Exposure selection={selection} onGlobe={()=>{
          setGlobeFocus(selection.reporter);
          setGlobeYear(selection.year);
          setTab('globe');
        }}/>}
      {loading && !view && !error && (!meta || tab !== 'globe' && tab !== 'italy') && <div className="initial-loading" role="status"><span className="spinner"/><strong>Reading local database</strong><p>Loading selection…</p></div>}
      {loading && view && tab !== 'globe' && tab !== 'italy' && <div className="loading-chip" role="status"><span className="spinner"/>Updating selection…</div>}
    </main>
    <footer className="app-footer"><span>COMTRADE INTELLIGENCE <i>·</i> Source and coverage</span><span>Source UN Comtrade <i>·</i> <a href="https://www.naturalearthdata.com/about/terms-of-use/" target="_blank" rel="noreferrer">Map by Natural Earth</a></span></footer>
  </div>;
}
