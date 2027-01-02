import React, { useEffect, useRef, useState } from 'react';
import { geoOrthographic, geoPath, geoInterpolate, geoRotation, geoContains, geoGraticule10 } from 'd3-geo';
import { countryName, isGeoNode, money, usableLinks } from './format.js';

const ids = n => [...(n?.member_isos || []), n?.iso].filter(Boolean);
const featureIds = f => [f.properties.ISO_A3, f.properties.ADM0_A3].filter(Boolean);
const rad = Math.PI / 180;

// A projected, rotatable 3D sphere using Canvas 2D. No GPU context is needed.
export default function CompatibleGlobe({ view, selected, onSelect, onSelectRoute, maxLinks=80, nodeMode='energy', loadMap }) {
  const host = useRef(null), canvas = useRef(null), runtime = useRef(null);
  const orientation = useRef({lon:16,lat:23,zoom:1});
  const latest = useRef({view,selected,onSelect,onSelectRoute,maxLinks,nodeMode});
  latest.current = {view,selected,onSelect,onSelectRoute,maxLinks,nodeMode};
  const [error,setError] = useState(''), [tip,setTip] = useState(null), [ready,setReady] = useState(false);
  useEffect(() => {
    const element=canvas.current, container=host.current, ctx=element.getContext('2d');
    if(!ctx){setError('Globe rendering unavailable in this browser.');return;}
    let disposed=false, frame=0, drag=null, geometry=null, hits=[], dimensions={w:0,h:0};
    const projection=geoOrthographic().clipAngle(90).precision(.45);
    const path=geoPath(projection,ctx), grid=geoGraticule10();
    const visible=point=>{const p=geoRotation(projection.rotate())(point);return Math.cos(p[0]*rad)*Math.cos(p[1]*rad)>0;};
    const render=()=>{
      frame=0;if(!geometry||disposed)return;
      const {w,h}=dimensions, state=orientation.current, data=latest.current;
      const radius=Math.min(w*.44,h*.43)*state.zoom, cx=w/2,cy=h*.49;
      projection.translate([cx,cy]).scale(radius).rotate([-state.lon,-state.lat]);
      ctx.clearRect(0,0,w,h);hits=[];
      const ocean=ctx.createRadialGradient(cx-radius*.3,cy-radius*.3,radius*.05,cx,cy,radius);
      ocean.addColorStop(0,'#285e6b');ocean.addColorStop(.8,'#173e4c');ocean.addColorStop(1,'#102b37');
      ctx.beginPath();path({type:'Sphere'});ctx.fillStyle=ocean;ctx.fill();
      ctx.strokeStyle='rgba(126,190,192,.16)';ctx.lineWidth=.7;ctx.beginPath();path(grid);ctx.stroke();
      const nodes=(data.view.nodes||[]).filter(isGeoNode), byId=new Map(nodes.map(n=>[String(n.code),n]));
      const active=new Set(nodes.flatMap(ids)), chosen=new Set(ids(data.selected));
      for(const feature of geometry.features){
        const iso=featureIds(feature), isSelected=iso.some(i=>chosen.has(i));
        ctx.beginPath();path(feature);
        ctx.fillStyle=isSelected?'#edc383':iso.some(i=>active.has(i))?'#76aaa0':'#8baba6';
        ctx.fill();ctx.strokeStyle='rgba(36,74,79,.65)';ctx.lineWidth=.65;ctx.stroke();
      }
      const shade=ctx.createRadialGradient(cx-radius*.28,cy-radius*.32,radius*.12,cx,cy,radius);
      shade.addColorStop(0,'rgba(5,20,30,0)');shade.addColorStop(.7,'rgba(5,20,30,.04)');shade.addColorStop(1,'rgba(5,20,30,.47)');
      ctx.beginPath();path({type:'Sphere'});ctx.fillStyle=shade;ctx.fill();
      ctx.strokeStyle='rgba(140,215,218,.22)';ctx.lineWidth=4;ctx.stroke();
      const links=usableLinks(data.view).sort((a,b)=>b.value-a.value).slice(0,data.maxLinks);
      const maximum=Math.max(1,...links.map(l=>l.value));
      for(const link of links){
        const a=byId.get(String(link.source)),b=byId.get(String(link.target));
        const interpolate=geoInterpolate([Number(a.lon),Number(a.lat)],[Number(b.lon),Number(b.lat)]);
        let prev=null;const segments=[];
        ctx.beginPath();ctx.strokeStyle=link.color||'#e9b86f';ctx.globalAlpha=link.highlighted === false ? .14 : .9;
        ctx.lineWidth=1+Math.sqrt(link.value/maximum)*2.6;
        for(let step=0;step<=64;step++){
          const t=step/64,point=interpolate(t);
          if(!visible(point)){prev=null;continue;}
          const raw=projection(point),lift=1.012+Math.sin(t*Math.PI)*.12;
          const p=[cx+(raw[0]-cx)*lift,cy+(raw[1]-cy)*lift];
          if (link.bidirectional) {
            const next = projection(interpolate(Math.min(1, t + .001)));
            const dx = next[0] - raw[0], dy = next[1] - raw[1];
            const shift = 6 * Math.sin(t * Math.PI) / (Math.hypot(dx,dy) || 1);
            p[0] -= dy * shift;
            p[1] += dx * shift;
          }
          if(prev){ctx.lineTo(...p);segments.push([prev,p]);}else ctx.moveTo(...p);
          if(step===49&&prev){
            const angle=Math.atan2(p[1]-prev[1],p[0]-prev[0]);
            ctx.stroke();
            ctx.save();ctx.translate(...p);ctx.rotate(angle);ctx.fillStyle=link.color||'#e9b86f';
            ctx.beginPath();ctx.moveTo(3,0);ctx.lineTo(-5,-3);ctx.lineTo(-5,3);ctx.closePath();ctx.fill();ctx.restore();
            ctx.beginPath();ctx.moveTo(...p);
          }
          prev=p;
        }
        ctx.stroke();ctx.globalAlpha=1;hits.push({link,segments});
      }
      const maximumNode=Math.max(1,...nodes.map(n=>Number(n.total_value)||0));
      for(const n of nodes){
        const point=[Number(n.lon),Number(n.lat)];if(!visible(point))continue;
        const p=projection(point),size=3+Math.sqrt((Number(n.total_value)||0)/maximumNode)*5;
        ctx.fillStyle=data.nodeMode==='net'?(Number(n.net_value)>=0?'#80c6b8':'#e3aa70'):'#f6d6a1';
        ctx.beginPath();ctx.arc(p[0],p[1],size,0,Math.PI*2);ctx.fill();
      }
      setReady(true);
    };
    const request=()=>{if(!frame)frame=requestAnimationFrame(render);};
    runtime.current={request};
    const size=()=>{
      const ratio=Math.min(devicePixelRatio||1,2);dimensions={w:container.clientWidth,h:container.clientHeight};
      element.width=Math.round(dimensions.w*ratio);element.height=Math.round(dimensions.h*ratio);
      ctx.setTransform(ratio,0,0,ratio,0,0);request();
    };
    const observer=new ResizeObserver(size);observer.observe(container);
    loadMap().then(g=>{if(!disposed){geometry=g;size();}}).catch(()=>{if(!disposed)setError('Local map unavailable.');});
    const coords=e=>{const r=element.getBoundingClientRect();return[e.clientX-r.left,e.clientY-r.top];};
    const pick=p=>{
      for(const hit of hits){for(const[a,b]of hit.segments){
        const dx=b[0]-a[0],dy=b[1]-a[1],len=dx*dx+dy*dy;
        const t=len?Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/len)):0;
        if(Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)<5)return{link:hit.link};
      }}
      const point=projection.invert(p);if(!point||!visible(point)||Math.hypot(p[0]-dimensions.w/2,p[1]-dimensions.h*.49)>projection.scale())return null;
      const f=geometry?.features.find(feature=>geoContains(feature,point));if(!f)return null;
      const node=(latest.current.view.nodes||[]).find(n=>ids(n).some(i=>featureIds(f).includes(i)));
      return node?{node}:null;
    };
    const down=e=>{drag={x:e.clientX,y:e.clientY,lon:orientation.current.lon,lat:orientation.current.lat,moved:false};element.setPointerCapture(e.pointerId);setTip(null);};
    const move=e=>{
      if(drag){const dx=e.clientX-drag.x,dy=e.clientY-drag.y;drag.moved ||= Math.hypot(dx,dy)>4;
        orientation.current.lon=drag.lon-dx*.24/orientation.current.zoom;
        orientation.current.lat=Math.max(-80,Math.min(80,drag.lat+dy*.24/orientation.current.zoom));request();return;}
      const p=coords(e),hit=pick(p),data=latest.current;
      const nodes=new Map((data.view.nodes||[]).map(n=>[String(n.code),n]));
      setTip(hit?{x:Math.min(p[0]+12,dimensions.w-240),y:Math.max(10,p[1]-60),
        label:hit.node?countryName(hit.node):`${countryName(nodes.get(String(hit.link.source)))} → ${countryName(nodes.get(String(hit.link.target)))}`,
        detail:hit.link?money(hit.link.value):'Click to explore routes'}:null);
    };
    const up=e=>{if(drag&&!drag.moved){const hit=pick(coords(e));if(hit?.link)latest.current.onSelectRoute?.(hit.link);else if(hit?.node)latest.current.onSelect(hit.node);}drag=null;};
    const wheel=e=>{e.preventDefault();orientation.current.zoom=Math.max(.7,Math.min(1.55,orientation.current.zoom*Math.exp(-e.deltaY*.001)));request();};
    const leave=()=>{if(!drag)setTip(null);};
    const cancel=()=>{drag=null;};
    element.addEventListener('pointerdown',down);element.addEventListener('pointermove',move);element.addEventListener('pointerup',up);
    element.addEventListener('pointercancel',cancel);element.addEventListener('pointerleave',leave);element.addEventListener('wheel',wheel,{passive:false});
    return()=>{disposed=true;cancelAnimationFrame(frame);observer.disconnect();runtime.current=null;
      element.removeEventListener('pointerdown',down);element.removeEventListener('pointermove',move);element.removeEventListener('pointerup',up);
      element.removeEventListener('pointercancel',cancel);element.removeEventListener('pointerleave',leave);element.removeEventListener('wheel',wheel);};
  },[loadMap]);
  useEffect(()=>{runtime.current?.request();},[view,selected,nodeMode,maxLinks]);
  return <div className="globe-stage" ref={host} aria-label="Interactive globe in compatibility mode. Drag to rotate and scroll to zoom">
    <canvas ref={canvas} style={{width:'100%',height:'100%',display:'block',touchAction:'none',cursor:'grab'}}/>
    {!ready&&!error&&<div className="globe-status">Loading compatible globe…</div>}
    {error&&<div className="globe-status globe-error" role="alert">{error}</div>}
    <div className="globe-coordinate">REPORTED TRADE<br/><span>COMPATIBILITY MODE · USD · UN COMTRADE</span></div>
    <div className="globe-compass"><span>N</span><i>↑</i></div>
    {tip&&<div className="globe-tooltip" style={{left:Math.max(8,tip.x),top:tip.y}}><strong>{tip.label}</strong><span>{tip.detail}</span></div>}
  </div>;
}
