import React, { useEffect, useMemo, useRef, useState } from 'react';
import { countryName, money, usableLinks } from './format.js';

import {centeredLayout, directTrade} from './networkFocus.js';

const PARTNER_LIMIT = 12;
const WIDTH = 960, HEIGHT = 570, LIMIT = 50;

function layout(nodes, links) {
  const weighted = nodes.map((node, i) => ({...node, x: WIDTH / 2 + Math.cos(i * 2.39996) * (80 + 22 * Math.sqrt(i)), y: HEIGHT / 2 + Math.sin(i * 2.39996) * (80 + 20 * Math.sqrt(i)), weight: 0}));
  const map = new Map(weighted.map(n => [String(n.code), n]));
  for (const link of links) { map.get(String(link.source)).weight += Number(link.value); map.get(String(link.target)).weight += Number(link.value); }
  for (let iteration = 0; iteration < 240; iteration++) {
    const moves = new Map(weighted.map(n => [String(n.code), {x: (WIDTH / 2 - n.x) * .003, y: (HEIGHT / 2 - n.y) * .003}]));
    for (let i = 0; i < weighted.length; i++) {
      for (let j = i + 1; j < weighted.length; j++) {
        const a = weighted[i], b = weighted[j], dx = a.x - b.x, dy = a.y - b.y;
        const squared = Math.max(400, dx * dx + dy * dy), force = 1700 / squared;
        moves.get(String(a.code)).x += dx * force; moves.get(String(a.code)).y += dy * force;
        moves.get(String(b.code)).x -= dx * force; moves.get(String(b.code)).y -= dy * force;
      }
    }
    for (const link of links) {
      const a = map.get(String(link.source)), b = map.get(String(link.target));
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.max(1, Math.hypot(dx, dy));
      const force = (d - 175) * .012;
      moves.get(String(a.code)).x += dx / d * force; moves.get(String(a.code)).y += dy / d * force;
      moves.get(String(b.code)).x -= dx / d * force; moves.get(String(b.code)).y -= dy / d * force;
    }
    const temperature = 1 - iteration / 300;
    for (const n of weighted) {
      const m = moves.get(String(n.code));
      n.x = Math.max(80, Math.min(WIDTH - 80, n.x + Math.max(-15, Math.min(15, m.x)) * temperature));
      n.y = Math.max(70, Math.min(HEIGHT - 70, n.y + Math.max(-15, Math.min(15, m.y)) * temperature));
    }
  }
  return weighted;
}

export default function Network({ view, selected, onSelect }) {
  const svgRef = useRef(null), drag = useRef(null);
  const allLinks = useMemo(() => usableLinks(view), [view]);
  const overview = useMemo(() => {
    const links = [...allLinks].sort((a,b) => b.value-a.value).slice(0, LIMIT);
    const ids = new Set(links.flatMap(l => [String(l.source), String(l.target)]));
    return {links, nodes: layout(view.nodes.filter(n => ids.has(String(n.code))), links)};
  }, [view, allLinks]);
  const [positions, setPositions] = useState(null);
  const [hovered, setHovered] = useState(null);
  const focused = useMemo(() => selected && directTrade(view,selected), [view,selected]);
  const {nodes,links} = focused
    ? centeredLayout(selected, focused, WIDTH, HEIGHT, PARTNER_LIMIT)
    : {links: overview.links, nodes: positions || overview.nodes};
  useEffect(() => {
    setPositions(null);
  }, [view]);
  useEffect(() => {
    setHovered(null);
    drag.current = null;
  }, [selected, view]);
  const choose = node => onSelect(String(selected?.code) === String(node.code) ? null : node);
  const map = new Map(nodes.map(n => [String(n.code), n]));
  const maxValue = Math.max(1, ...links.map(l => Number(l.value)));
  const maxWeight = Math.max(1, ...nodes.map(n => n.weight));
  const radius = n => (focused ? 17 : 11) + Math.sqrt(n.weight / maxWeight) * 17;
  const point = e => {
    const p = svgRef.current.createSVGPoint(); p.x = e.clientX; p.y = e.clientY;
    return p.matrixTransform(svgRef.current.getScreenCTM().inverse());
  };
  const onDown = (e, n) => { e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); drag.current = { code: n.code, point: point(e), moved: false }; };
  const onMove = e => {
    if (!drag.current || focused) return;
    const p = point(e);
    if (Math.hypot(p.x - drag.current.point.x, p.y - drag.current.point.y) > 4) drag.current.moved = true;
    if (!drag.current.moved) return;
    setPositions(current => (current || overview.nodes).map(n => String(n.code) === String(drag.current.code) ? {...n, x: Math.max(40, Math.min(WIDTH - 40, p.x)), y: Math.max(40, Math.min(HEIGHT - 40, p.y))} : n));
  };
  const onUp = (e,n) => { if (drag.current && !drag.current.moved) choose(n); drag.current = null; e.currentTarget.releasePointerCapture(e.pointerId); };

  return <div className="network-stage"><svg ref={svgRef} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="network-svg" aria-label={focused ? "Direct trade partners" : "Directed trade network with draggable countries"}>
    <defs><pattern id="network-dots" width="26" height="26" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="1" fill="#d9e1dd"/></pattern><marker id="link-arrow" viewBox="0 -4 9 8" refX="8" refY="0" markerWidth="5" markerHeight="5" orient="auto"><path d="M0-4L9 0 0 4Z" fill="#538e8b"/></marker><marker id="link-arrow-active" viewBox="0 -4 9 8" refX="8" refY="0" markerWidth="5" markerHeight="5" orient="auto"><path d="M0-4L9 0 0 4Z" fill="#bc8040"/></marker></defs>
    <rect width={WIDTH} height={HEIGHT} fill="url(#network-dots)"/>
    <circle cx={WIDTH/2} cy={HEIGHT/2} r="205" visibility={focused ? "hidden" : "visible"} fill="none" stroke="#e3e9e5" strokeDasharray="4 7"/>
    {links.map((l, i) => {
      const a = map.get(String(l.source)), b = map.get(String(l.target)); if (!a || !b) return null;
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.max(1, Math.hypot(dx, dy));
      const start = {x:a.x + dx / d * (radius(a) + 3), y:a.y + dy / d * (radius(a) + 3)};
      const end = {x:b.x - dx / d * (radius(b) + 5), y:b.y - dy / d * (radius(b) + 5)};
      const active = selected && [String(l.source), String(l.target)].includes(String(selected.code));
      return <path key={`${l.source}-${l.target}-${i}`} d={`M${start.x},${start.y}Q${(a.x+b.x)/2-dy*.1},${(a.y+b.y)/2+dx*.1} ${end.x},${end.y}`} stroke={active ? '#bc8040' : '#538e8b'} strokeWidth={.8 + Math.sqrt(Number(l.value) / maxValue) * 5} opacity={focused ? .88 : .6} fill="none" markerEnd={active ? 'url(#link-arrow-active)' : 'url(#link-arrow)'}><title>{countryName(a)} → {countryName(b)} : {money(l.value, false)}</title></path>;
    })}
    {nodes.map(n => { const active = String(selected?.code) === String(n.code); return <g key={n.code} transform={`translate(${n.x},${n.y})`} style={{cursor: focused ? "pointer" : "grab"}} className={`network-node ${active ? 'selected' : ''}`} tabIndex="0" role="button" aria-label={active ? `Show full network from ${countryName(n)}` : `Select ${countryName(n)}`} aria-pressed={active} onKeyDown={e => { if(e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(n); } }} onPointerDown={e => onDown(e,n)} onPointerMove={onMove} onPointerUp={e => onUp(e,n)} onPointerCancel={() => { drag.current = null; }} onMouseEnter={() => setHovered(n)} onMouseLeave={() => setHovered(null)}>
      <circle r={radius(n)+6} fill="none" stroke={active ? '#d9a35e' : 'transparent'} strokeWidth="1.5"/>
      <circle r={radius(n)} fill={active ? '#153f4e' : '#f5f7f2'} stroke={active ? '#153f4e' : '#7da3a1'} strokeWidth="1.5"/>
      <text textAnchor="middle" dominantBaseline="central" fontSize={10} fontWeight="700" fill={active ? '#f4d7a4' : '#2b5d65'}>{n.iso || n.code}</text>
      <text className="node-label" textAnchor="middle" y={radius(n)+21} fill="#24444a" fontSize={focused ? 16 : 13}>{focused && countryName(n).length > 22 ? n.iso || n.code : countryName(n)}</text>
    </g>; })}
  </svg>{hovered && <div className="network-tooltip"><strong>{countryName(hovered)}</strong><span>{money(hovered.weight)} · observed links</span></div>}{focused && <div className="limit-note">{Math.min(focused.partners.length, PARTNER_LIMIT)} of {focused.partners.length} direct partners</div>}{!focused && allLinks.length > LIMIT && <div className="limit-note">Showing the top {LIMIT} of {numberSafe(allLinks.length)} links.</div>}{!links.length && <div className="network-empty"><span>Network pending</span><p>Links appear when bilateral records are available.</p></div>}<div className="network-scale"><span className="scale-circle small"/><span className="scale-circle"/><span>Size = observed connected value</span></div></div>;
}

const numberSafe = value => new Intl.NumberFormat('en-US').format(value);
