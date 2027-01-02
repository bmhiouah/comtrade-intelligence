export const number = (value) => Number.isFinite(Number(value)) && value != null
  ? new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 }).format(Number(value)) : '—';

export function money(value, compact = true) {
  if (value == null || !Number.isFinite(Number(value))) return '—';
  const n = Number(value);
  const abs = Math.abs(n);
  if (compact && abs >= 1e9) return `${new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(n / 1e9)} B USD`;
  if (compact && abs >= 1e6) return `${new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 }).format(n / 1e6)} M USD`;
  if (compact && abs >= 1e3) return `${new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 }).format(n / 1e3)} K USD`;
  return `${number(n)} USD`;
}

export function percent(value) {
  return value == null || !Number.isFinite(Number(value)) ? '—' : `${new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 }).format(Number(value) * 100)}%`;
}

export const countryName = (node) => node?.name || node?.iso || (node?.code != null ? `Zone ${node.code}` : 'Country');
export const isGeoNode = (node) => Number(node?.code) !== 0 && node?.lat != null && node?.lon != null
  && Number.isFinite(Number(node.lat)) && Number.isFinite(Number(node.lon));
export const usableLinks = (view) => {
  const ids = new Set((view?.nodes || []).filter(isGeoNode).map(n => String(n.code)));
  return (view?.links || []).filter(l => Number(l.source) !== 0 && Number(l.target) !== 0
    && ids.has(String(l.source)) && ids.has(String(l.target)) && l.value != null
    && Number.isFinite(Number(l.value)) && Number(l.value) >= 0);
};

export async function getJSON(url, signal) {
  const response = await fetch(url, { signal, headers: { Accept: 'application/json' } });
  if (!response.ok) {
    let detail = '';
    try { const body = await response.json(); detail = body.message || body.error || ''; } catch { /* non-JSON errors are not displayed */ }
    throw new Error(detail || `Local service returned HTTP ${response.status}.`);
  }
  return response.json();
}
