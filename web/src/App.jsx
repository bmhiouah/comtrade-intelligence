import React, { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { countryName, getJSON, isGeoNode, money, number, percent, usableLinks } from './format.js';
import Network from './Network.jsx';
import GlobeWorkbench from './GlobeWorkbench.jsx';

const Globe = lazy(() => import('./Globe.jsx'));
const TABS = [ ['globe', 'Globe 3D', 'globe'], ['network', 'Réseau des échanges', 'network'], ['coverage', 'Couverture & méthode', 'layers'] ];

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
  return <span className={`coverage-badge ${verified ? 'verified' : ''}`} title={verified ? 'Partitions du périmètre vérifiées. Cela ne garantit pas la complétude mondiale.' : 'Les flux visibles représentent uniquement les observations disponibles.'}><span />{verified ? 'Périmètre vérifié' : 'Couverture partielle'}</span>;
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
  const countryLinks = (view.links || []).filter(l => String(l.source) === String(node.code) || String(l.target) === String(node.code));
  const total = countryLinks.reduce((sum, l) => sum + (l.value == null ? 0 : Number(l.value) || 0), 0);
  const inbound = countryLinks.filter(l => String(l.target) === String(node.code)).reduce((s, l) => s + (Number(l.value) || 0), 0);
  const outbound = countryLinks.filter(l => String(l.source) === String(node.code)).reduce((s, l) => s + (Number(l.value) || 0), 0);
  return <div className="country-panel"><div className="section-label">PAYS SÉLECTIONNÉ<button className="icon-button" aria-label="Fermer la fiche pays" onClick={onClose}><Icon name="cross" size={16}/></button></div><div className="country-heading"><span className="country-initial">{node.iso || '·'}</span><h3>{countryName(node)}</h3></div><div className="country-total">{money(total)}</div><p className="small-copy">Valeur des liens bilatéraux observés reliés à ce pays, dans cette sélection.</p><div className="country-split"><div><span>Entrants</span><strong>{money(inbound)}</strong></div><div><span>Sortants</span><strong>{money(outbound)}</strong></div></div>{canReport && <button className="text-button" onClick={() => onReporter(String(node.code))}>Choisir comme déclarant <Icon name="arrow" size={16}/></button>}</div>;
}

function PartnerPanel({ view, selected, onSelect, onReporter, reporters }) {
  const partners = view.top_partners || [];
  const nodes = view.nodes || [];
  const denominator = 'Part de la valeur bilatérale observée dans la sélection ; pas du commerce national total.';
  return <aside className="insights-panel">
    {selected && <CountryPanel node={selected} view={view} onClose={() => onSelect(null)} onReporter={onReporter} canReport={reporters.some(r => String(r.code) === String(selected.code))}/>}
    <div className="insights-heading"><div><div className="section-label">LECTURE DES ÉCHANGES</div><h3>Principaux partenaires</h3></div><Icon name="chart"/></div>
    <p className="small-copy">Classement par valeur commerciale observée.</p>
    {partners.length ? <div className="partner-list">{partners.slice(0, 6).map((p, i) => <button key={`${p.code}-${i}`} className={`partner ${selected && String(selected.code) === String(p.code) ? 'active' : ''}`} onClick={() => onSelect(nodes.find(n => String(n.code) === String(p.code)) || p)}><div className="partner-label"><span className="partner-rank">{String(i + 1).padStart(2, '0')}</span><span className="partner-name">{p.name || `Zone ${p.code}`}</span><strong>{money(p.value)}</strong></div><div className="partner-bottom"><div className="bar-track"><div style={{ width: `${Math.min(100, Math.max(0, Number(p.share) * 100 || 0))}%` }}/></div><span>{percent(p.share)}</span></div></button>)}</div> : <EmptyState title="Pas de ventilation bilatérale" compact>Les totaux Monde ne permettent pas de classer les partenaires. Une ingestion bilatérale est nécessaire.</EmptyState>}
    <div className="denominator-note"><Icon name="info" size={16}/><span>{denominator}</span></div>
    <div className="reading-note"><span className="note-kicker">À LIRE AVANT DE COMPARER</span><p>Une absence de lien signifie « non observé ici ». Elle ne signifie jamais zéro échange.</p></div>
  </aside>;
}

function Coverage({ meta, view }) {
  const coverage = view.coverage || {};
  const stats = view.stats || {};
  const worlds = view.world_totals || [];
  const fields = [
    ['État du périmètre', coverage.all_verified ? 'Partitions vérifiées' : 'Partiel ou non vérifié'],
    ['État transmis par la source locale', coverage.state || 'Non renseigné'],
    ['Observations sélectionnées', number(stats.records)],
    ['Valeurs manquantes', number(stats.missing_values)],
    ['Observations non cartographiables', number(stats.unmapped_records)],
    ['Totaux Monde disponibles', number(worlds.length)],
    ['Observations dans la base locale', number(meta.counts?.records)],
    ['Observations bilatérales dans la base', number(meta.counts?.bilateral_records)],
  ];
  return <div className="coverage-layout"><section className="method-card"><div className="section-label">LA DONNÉE AVANT LE GRAPHIQUE</div><h2>Ce que cette vue permet de lire.</h2><p>Chaque visualisation reflète la sélection locale, ses valeurs disponibles et son périmètre vérifié. La disponibilité d’un résultat ne prouve pas l’exhaustivité d’UN Comtrade.</p><div className="coverage-table">{fields.map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>{coverage.message && <p className="coverage-message">{coverage.message}</p>}</section><section className="method-card method-rules"><div className="section-label">CONVENTIONS DE LECTURE</div><h3>Trois repères essentiels</h3><ol><li><strong>Une direction cohérente.</strong><p>Importations : partenaire → déclarant. Exportations : déclarant → partenaire. Les deux flux ne sont jamais additionnés dans cette vue.</p></li><li><strong>Une dépendance observée.</strong><p>Les parts des partenaires utilisent la valeur bilatérale observée du produit et du flux sélectionnés. Elles ne mesurent pas une dépendance nationale exhaustive.</p></li><li><strong>Le Monde n’est pas un pays.</strong><p>Un total Monde (code 0) reste une référence agrégée. Il n’est ni un point sur le globe, ni un lien, ni ajouté aux valeurs bilatérales.</p></li></ol><div className="source-box"><Icon name="database"/><div><strong>UN Comtrade · base locale SQLite</strong><span>USD courants. Échanges commerciaux ; ni production, ni stocks, ni cours en temps réel.</span></div></div></section></div>;
}

export default function App() {
  const [meta, setMeta] = useState(null);
  const [view, setView] = useState(null);
  const [selection, setSelection] = useState(null);
  const [tab, setTab] = useState('globe');
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError('');
    getJSON('/api/meta', controller.signal).then(data => {
      if (!Array.isArray(data.years) || !Array.isArray(data.products) || !Array.isArray(data.reporters)) throw new Error('Les métadonnées locales ont un format inattendu.');
      setMeta(data);
      setSelection({ year: String(data.default_year || data.years.at(-1) || ''), product: data.default_product || data.products[0]?.code || '', flow: data.default_flow || 'M', reporter: 'all' });
      if (!data.years.length || !data.products.length) setLoading(false);
    }).catch(e => { if (e.name !== 'AbortError') { setError(e.message); setLoading(false); } });
    return () => controller.abort();
  }, [attempt]);

  useEffect(() => {
    if (!selection?.year || !selection?.product) return;
    if (tab === 'globe') { setLoading(false); return; }
    const controller = new AbortController();
    setLoading(true); setError(''); setSelected(null);
    getJSON(`/api/view?${new URLSearchParams(selection)}`, controller.signal).then(data => {
      if (!Array.isArray(data.nodes) || !Array.isArray(data.links)) throw new Error('La réponse de visualisation a un format inattendu.');
      setView(data); setLoading(false);
    }).catch(e => { if (e.name !== 'AbortError') { setError(e.message); setLoading(false); } });
    return () => controller.abort();
  }, [selection, tab]);

  const change = (key, value) => setSelection(current => ({ ...current, [key]: value }));
  const links = useMemo(() => usableLinks(view), [view]);
  const geoCount = useMemo(() => new Set(links.flatMap(l => [String(l.source), String(l.target)])).size, [links]);
  const product = meta?.products?.find(p => String(p.code) === String(selection?.product));
  const stats = view?.stats || {};
  const coverage = view?.coverage || meta?.coverage;
  const totalWorldValue = (view?.world_totals || []).reduce((sum, r) => sum + (Number(r.value ?? r.primary_value_usd ?? r.primaryValue) || 0), 0);

  return <div className="app-shell">
    <header className="app-header"><a href="/" className="brand" aria-label="Comtrade Intelligence accueil"><img src="/mark.svg" alt=""/><span>Comtrade <strong>Intelligence</strong><small>TRADE DATA EXPLORER</small></span></a><div className="header-right"><span className="local-indicator"><span/>Environnement local</span><span className="source-pill">UN COMTRADE</span></div></header>
    <main>
      <section className="page-heading"><div><div className="eyebrow"><span/>OBSERVATOIRE DES ÉCHANGES</div><h1>L’énergie, à travers les échanges.</h1><p>Explorer les routes commerciales. Comprendre les relations. Garder la source en vue.</p></div>{tab !== 'globe' && <CoverageBadge coverage={coverage}/>}</section>
      {meta && selection && tab !== 'globe' && <section className="filters" aria-label="Filtres des données"><div className="filter-intro"><Icon name="layers"/><span>Votre périmètre</span></div><Filter label="Année" value={selection.year} onChange={e => change('year', e.target.value)}>{meta.years.map(y => <option key={y} value={y}>{y}</option>)}</Filter><Filter label="Produit · HS6" value={selection.product} onChange={e => change('product', e.target.value)} className="product-select">{meta.products.map(p => <option key={p.code} value={p.code}>{p.code} · {p.label || p.label_fr || p.name}</option>)}</Filter><Filter label="Flux déclaré" value={selection.flow} onChange={e => change('flow', e.target.value)}><option value="M">Importations</option><option value="X">Exportations</option></Filter><Filter label="Déclarant" value={selection.reporter} onChange={e => change('reporter', e.target.value)}><option value="all">Tous les déclarants disponibles</option>{meta.reporters.filter(r => Number(r.code) !== 0).map(r => <option key={r.code} value={r.code}>{r.name}</option>)}</Filter><button className="refresh-button" onClick={() => setSelection(current => ({...current}))} disabled={loading} title="Relire la base locale, sans appel Comtrade" aria-label="Actualiser la vue locale"><Icon name="refresh" size={18}/></button></section>}
      {error && (tab !== 'globe' || !meta) && <div className="error-banner" role="alert"><Icon name="info"/><div><strong>La vue locale n’est pas disponible.</strong><p>{error}</p></div><button onClick={() => { setView(null); setAttempt(a => a + 1); }}>Réessayer</button></div>}
      {!error && meta && !meta.years.length && <EmptyState title="La base attend sa première ingestion">Aucune période n’est encore disponible. Les visualisations apparaîtront après le chargement de données réelles.</EmptyState>}
      {view && !error && tab !== 'globe' && <>
        <section className={`metrics ${loading ? 'is-loading' : ''}`} aria-label="Indicateurs de la sélection" aria-busy={loading}>
          <Metric icon="chart" label="Valeur bilatérale observée" value={money(stats.visible_value_usd)} detail="USD courants · sélection active"/>
          <Metric icon="globe" label="Pays reliés sur la carte" value={number(geoCount)} detail={`${number(links.length)} lien${links.length > 1 ? 's' : ''} géographique${links.length > 1 ? 's' : ''}`}/>
          <Metric icon="database" label="Observations sélectionnées" value={number(stats.records)} detail={`${number(stats.missing_values)} valeur(s) manquante(s)`}/>
          <Metric icon="layers" label="Totaux Monde" value={number(view.world_totals?.length ?? 0)} detail={view.world_totals?.length ? `${money(totalWorldValue)} · agrégats séparés` : 'Aucun agrégat disponible ici'}/>
        </section>
      </>}
      {meta && selection && <div className="view-toolbar"><div className="tabs" role="tablist" aria-label="Visualisation">{TABS.map(([id, label, icon]) => <button key={id} role="tab" id={`tab-${id}`} aria-controls={`panel-${id}`} aria-selected={tab === id} onClick={() => setTab(id)} className={tab === id ? 'active' : ''}><Icon name={icon} size={18}/>{label}</button>)}</div>{tab !== 'globe' && <div className="selection-caption"><span className="selection-dot"/>{selection.year}<span className="caption-separator">/</span>HS {selection.product}<span className="caption-separator">/</span>{selection.flow === 'M' ? 'Importations' : 'Exportations'}</div>}</div>}
      {meta && tab === 'globe' && <section id="panel-globe" role="tabpanel" aria-labelledby="tab-globe"><GlobeWorkbench meta={meta}/></section>}
      {view && !error && tab !== 'globe' && <>
        <section id={`panel-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`} className={`view-content ${loading ? 'is-loading' : ''}`} aria-busy={loading}>
          {tab === 'coverage' ? <Coverage meta={meta} view={view}/> : <div className="explorer-grid"><div className={`visual-card ${tab === 'globe' ? 'globe-card' : 'network-card'}`}><div className="visual-heading"><div><div className="section-label">{tab === 'globe' ? 'UNE LECTURE GÉOGRAPHIQUE' : 'UNE LECTURE DES RELATIONS'}</div><h2>{tab === 'globe' ? 'Les routes du commerce' : 'Le réseau des partenaires'}</h2><p>{product?.label || product?.label_fr || product?.name || `Produit HS ${selection.product}`}</p></div><span className="visual-live"><span/>{selection.year}</span></div>{tab === 'globe' ? <Suspense fallback={<div className="globe-loading">Préparation du globe…</div>}><Globe view={view} selected={selected} onSelect={setSelected}/></Suspense> : <Network view={view} selected={selected} onSelect={setSelected}/>}{!links.length && <div className="no-arcs-note"><Icon name="info" size={18}/><div><strong>Aucune route bilatérale disponible</strong><span>{view.world_totals?.length ? 'Des totaux Monde sont présents. Ils ne permettent pas d’identifier un pays partenaire.' : 'Aucun lien cartographiable dans cette sélection.'}</span></div></div>}<div className="visual-footer"><div><span className="legend-line"/>{selection.flow === 'M' ? 'Partenaire → déclarant' : 'Déclarant → partenaire'}</div><span>{tab === 'globe' ? 'Glisser pour tourner · molette pour zoomer' : 'Glisser un pays · cliquer pour sélectionner'}</span></div></div><PartnerPanel view={view} selected={selected} onSelect={setSelected} onReporter={value => change('reporter', value)} reporters={meta.reporters}/></div>}
        </section>
      </>}
      {loading && !view && !error && (!meta || tab !== 'globe') && <div className="initial-loading" role="status"><span className="spinner"/><strong>Lecture de la base locale</strong><p>Préparation de votre périmètre d’exploration…</p></div>}
      {loading && view && tab !== 'globe' && <div className="loading-chip" role="status"><span className="spinner"/>Actualisation de la sélection…</div>}
    </main>
    <footer className="app-footer"><span>COMTRADE INTELLIGENCE <i>·</i> Des données traçables, des lectures explicites.</span><span>Source : UN Comtrade <i>·</i> <a href="https://www.naturalearthdata.com/about/terms-of-use/" target="_blank" rel="noreferrer">Cartographie Natural Earth</a></span></footer>
  </div>;
}
