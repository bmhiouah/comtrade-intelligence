import React, {useEffect, useRef, useState} from 'react';
import {geoMercator, geoPath} from 'd3-geo';
import {getJSON} from './format.js';

// Approximate municipality centers from GeoNames, not facility coordinates.
const locations = {
  'Gela': [14.23067, 37.08034],
  'Mazara del Vallo': [12.58803, 37.66414],
  'Melendugno': [18.33683, 40.27473]
};

export default function ItalyMap({points}) {
  const [map, setMap] = useState(null);
  const canvas = useRef(null);
  useEffect(() => {
    const controller = new AbortController();
    getJSON('/countries.geojson', controller.signal)
      .then(data => setMap(data.features.find(f=>f.properties.ISO_A3 === 'ITA')))
      .catch(()=>setMap(null));
    return () => controller.abort();
  }, []);
  useEffect(() => {
    if (!map || !canvas.current) return;
    const ctx = canvas.current.getContext('2d');
    if (!ctx) return;
    const projection = geoMercator().fitExtent([[35,12],[340,248]], map);
    ctx.clearRect(0,0,400,280);
    ctx.fillStyle = '#edf3ef';
    ctx.fillRect(0,0,400,280);
    ctx.beginPath();
    geoPath(projection,ctx)(map);
    ctx.fillStyle = '#c0d7cc';
    ctx.fill();
    ctx.lineWidth = 1;
    ctx.strokeStyle = '#719a90';
    ctx.stroke();
    ctx.font = '13px system-ui';
    for (const point of points) {
      const [x,y] = projection(locations[point.name]);
      const west = point.name === 'Mazara del Vallo';
      ctx.beginPath();
      ctx.arc(x,y,5,0,Math.PI*2);
      ctx.fillStyle = point.actual == null ? '#999' : '#176759';
      ctx.fill();
      ctx.fillStyle = '#193741';
      ctx.textAlign = west ? 'right' : 'left';
      ctx.fillText(point.name, x + (west ? -9 : 9), y + 4);
    }
  }, [map, points]);
  return map ? <figure className="italy-map">
    <canvas ref={canvas} width="400" height="280" aria-label="Approximate locations of the three monitored towns"/>
    <figcaption>Town locations · GeoNames and Natural Earth</figcaption>
  </figure> : null;
}
