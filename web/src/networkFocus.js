import {usableLinks} from './format.js';

export function directTrade(view, country) {
  const code = String(country.code);
  const nodes = new Map(view.nodes.map(n => [String(n.code), n]));
  const partners = new Map();
  const links = [];
  let incoming = 0;
  let outgoing = 0;
  for (const link of usableLinks(view)) {
    const from = String(link.source);
    const to = String(link.target);
    if (from === to || (from !== code && to !== code)) continue;
    const other = from === code ? to : from;
    const value = Number(link.value);
    if (from === code) outgoing += value;
    else incoming += value;
    links.push(link);
    const partner = partners.get(other) || {...nodes.get(other), value: 0};
    partner.value += value;
    partners.set(other, partner);
  }
  const ranked = [...partners.values()].sort((a,b) => b.value - a.value);
  return {links, partners: ranked, incoming, outgoing, total: incoming + outgoing};
}

export function centeredLayout(country, focus, width, height, limit) {
  const center = {x: width / 2, y: height / 2};
  const partners = focus.partners.slice(0, limit);
  const nodes = [{...country, ...center, weight: focus.total}];
  const visible = new Set([String(country.code)]);
  for (const [index, partner] of partners.entries()) {
    const angle = 2 * Math.PI * index / partners.length - Math.PI / 2;
    nodes.push({...partner, weight: partner.value,
      x: center.x + Math.cos(angle) * (width * .36),
      y: center.y + Math.sin(angle) * (height * .36)});
    visible.add(String(partner.code));
  }
  return {nodes, links: focus.links.filter(l => visible.has(String(l.source)) && visible.has(String(l.target)))};
}
