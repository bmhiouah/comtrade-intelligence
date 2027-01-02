import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { countryName, isGeoNode, money, usableLinks } from './format.js';
import CompatibleGlobe from './CompatibleGlobe.jsx';

const LIMIT = 120;
let mapPromise;
function loadMap() {
  return mapPromise ||= fetch('/countries.geojson').then(r => { if(!r.ok) throw new Error('Fond cartographique indisponible'); return r.json(); }).catch(e => { mapPromise = null; throw e; });
}
const vector = (lat, lon, radius = 1) => new THREE.Vector3(radius * Math.cos(lat * Math.PI / 180) * Math.cos(lon * Math.PI / 180), radius * Math.sin(lat * Math.PI / 180), -radius * Math.cos(lat * Math.PI / 180) * Math.sin(lon * Math.PI / 180));
const featureISO = f => [f.properties.ISO_A3, f.properties.ADM0_A3, f.properties.SOV_A3].filter(v => v && v !== '-99');
const polygons = feature => feature.geometry.type === 'Polygon' ? [feature.geometry.coordinates] : feature.geometry.type === 'MultiPolygon' ? feature.geometry.coordinates : [];

function unwrapped(ring) {
  let prev = ring[0][0];
  return ring.map(([longitude, lat]) => {
    let lon = longitude;
    while (lon - prev > 180) lon -= 360;
    while (lon - prev < -180) lon += 360;
    prev = lon; return [lon, lat];
  });
}

function drawMap(geo, activeISO, selectedISO = new Set()) {
  const canvas = document.createElement('canvas'); canvas.width = 2048; canvas.height = 1024;
  const ctx = canvas.getContext('2d'); ctx.fillStyle = '#163d4b'; ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.strokeStyle = 'rgba(130,179,183,.10)'; ctx.lineWidth = 1;
  for(let lon=-180;lon<=180;lon+=30) { const x=(lon+180)/360*canvas.width;ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,canvas.height);ctx.stroke(); }
  for(let lat=-60;lat<=60;lat+=30) { const y=(90-lat)/180*canvas.height;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(canvas.width,y);ctx.stroke(); }
  for(const f of geo.features) {
    const isSelected = featureISO(f).some(iso => selectedISO.has(iso)), isActive = featureISO(f).some(iso => activeISO.has(iso));
    ctx.fillStyle = isSelected ? '#e9be7e' : isActive ? '#7ab6ac' : '#8daaa7';
    ctx.strokeStyle = '#345c63'; ctx.lineWidth = .75;
    for(const polygon of polygons(f)) {
      const rings = polygon.map(unwrapped);
      for(const shift of [-360,0,360]) {
        ctx.beginPath();
        for(const ring of rings) {
          ring.forEach(([lon,lat],i) => {const x=(lon+shift+180)/360*canvas.width, y=(90-lat)/180*canvas.height; i ? ctx.lineTo(x,y) : ctx.moveTo(x,y);});ctx.closePath();
        }
        ctx.fill('evenodd');ctx.stroke();
      }
    }
  }
  return canvas;
}

function insideRing(lon, lat, rawRing) {
  const ring = unwrapped(rawRing); let x = lon, inside = false;
  const center = ring.reduce((sum,p) => sum+p[0],0) / ring.length;
  while(x-center > 180) x-=360; while(x-center < -180) x+=360;
  for(let i=0,j=ring.length-1;i<ring.length;j=i++) {
    const [xi,yi]=ring[i], [xj,yj]=ring[j];
    if((yi>lat)!==(yj>lat) && x < (xj-xi)*(lat-yi)/(yj-yi)+xi) inside=!inside;
  }
  return inside;
}

function featureAt(geo, lon, lat) {
  return geo.features.find(f => polygons(f).some(p => insideRing(lon,lat,p[0]) && !p.slice(1).some(r => insideRing(lon,lat,r))));
}

const nodeISOs = node => [...(node?.member_isos || []), node?.iso].filter(Boolean);
const selectedISOs = node => new Set(nodeISOs(node));
const linkColor = link => /^#[0-9a-f]{6}$/i.test(link.color || '') ? link.color : '#e9b86f';

export default function Globe({view,selected,onSelect,onSelectRoute,maxLinks=LIMIT,nodeMode='energy'}) {
  const container = useRef(null), runtime = useRef(null), selectedRef = useRef(selected);
  const cameraState = useRef(null), handlers = useRef({onSelect,onSelectRoute});
  handlers.current={onSelect,onSelectRoute};
  const [tooltip,setTooltip] = useState(null), [error,setError] = useState(''), [ready,setReady] = useState(false);
  const [software,setSoftware] = useState(false);
  selectedRef.current = selected;
  useEffect(() => {
    if(software)return;
    const host=container.current; let disposed=false, cleanup=()=>{};
    setReady(false);setError('');setTooltip(null);
    loadMap().then(geo => {
      if(disposed) return;
      let renderer;
      try { renderer = new THREE.WebGLRenderer({antialias:true,alpha:true,powerPreference:'low-power'}); }
      catch { setSoftware(true);return; }
      renderer.setPixelRatio(Math.min(window.devicePixelRatio,2)); renderer.outputColorSpace=THREE.SRGBColorSpace;
      host.appendChild(renderer.domElement);
      const lost=e=>{e.preventDefault();setSoftware(true);};
      renderer.domElement.addEventListener('webglcontextlost',lost);
      const scene=new THREE.Scene(), camera=new THREE.PerspectiveCamera(35,1,.1,100);
      camera.position.copy(cameraState.current?.position || vector(23,16,3.5));
      const controls=new OrbitControls(camera,renderer.domElement);controls.enablePan=false;controls.enableDamping=true;controls.dampingFactor=.07;controls.minDistance=2.1;controls.maxDistance=5.3;controls.rotateSpeed=.65;controls.zoomSpeed=.65;controls.autoRotate=false;
      const allNodes=(view.nodes || []).filter(isGeoNode), nodeMap=new Map(allNodes.map(n=>[String(n.code),n]));
      if(cameraState.current?.target)controls.target.copy(cameraState.current.target);
      const allLinks=usableLinks(view), links=[...allLinks].sort((a,b)=>Number(b.value)-Number(a.value)).slice(0,maxLinks);
      const ids=new Set(links.flatMap(l=>[String(l.source),String(l.target)]));
      const activeISO=new Set(allNodes.filter(n=>ids.has(String(n.code))).flatMap(nodeISOs));
      const texture=new THREE.CanvasTexture(drawMap(geo,activeISO,selectedISOs(selectedRef.current)));texture.colorSpace=THREE.SRGBColorSpace;texture.anisotropy=renderer.capabilities.getMaxAnisotropy();
      const globe=new THREE.Mesh(new THREE.SphereGeometry(1,96,64),new THREE.MeshStandardMaterial({map:texture,roughness:1,metalness:0}));scene.add(globe);
      scene.add(new THREE.AmbientLight(0xd6e9e7,2.3));
      const light=new THREE.DirectionalLight(0xffe5be,2.4);light.position.set(3,4,5);scene.add(light);
      const atmosphere=new THREE.Mesh(new THREE.SphereGeometry(1.035,64,48),new THREE.ShaderMaterial({transparent:true,side:THREE.BackSide,depthWrite:false,uniforms:{glow:{value:new THREE.Color('#74b2b6')}},vertexShader:'varying vec3 n; varying vec3 v; void main(){vec4 p=modelViewMatrix*vec4(position,1.0);n=normalize(normalMatrix*normal);v=normalize(-p.xyz);gl_Position=projectionMatrix*p;}',fragmentShader:'uniform vec3 glow;varying vec3 n;varying vec3 v;void main(){float f=pow(1.0-abs(dot(normalize(n),normalize(v))),4.0);gl_FragColor=vec4(glow,f*.5);}'}));scene.add(atmosphere);
      const arcs=[], maxValue=Math.max(1,...links.map(l=>Number(l.value)));
      for(const l of links) {
        const a=nodeMap.get(String(l.source)),b=nodeMap.get(String(l.target));
        const start=vector(Number(a.lat),Number(a.lon)),end=vector(Number(b.lat),Number(b.lon));
        const angle=start.angleTo(end); if(angle<.001) continue;
        const axis=new THREE.Vector3().crossVectors(start,end).normalize();
        if(axis.lengthSq()<.001) axis.set(0,1,0);
        const lift=.07+Math.min(.35,angle*.13),points=[];
        for(let i=0;i<=64;i++){const t=i/64;points.push(start.clone().applyAxisAngle(axis,angle*t).multiplyScalar(1.012+Math.sin(t*Math.PI)*lift));}
        const curve=new THREE.CatmullRomCurve3(points);
        const material=new THREE.MeshBasicMaterial({color:linkColor(l),transparent:true,opacity:.76});
        const arc=new THREE.Mesh(new THREE.TubeGeometry(curve,64,.0015+Math.sqrt(Number(l.value)/maxValue)*.0034,5,false),material);arc.userData.link=l;scene.add(arc);arcs.push(arc);
        const arrow=new THREE.Mesh(new THREE.ConeGeometry(.0065,.021,7),material);arrow.position.copy(curve.getPoint(.77));arrow.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),curve.getTangent(.77));scene.add(arrow);
      }
      const dots=[], maxVolume=Math.max(1,...allNodes.map(n=>Number(n.total_value)||0));
      for(const node of allNodes.filter(n=>ids.has(String(n.code)))) {
        const color=nodeMode==='net'?(Number(node.net_value)>=0?'#80c6b8':'#e3aa70'):'#f4d8a5';
        const dot=new THREE.Mesh(new THREE.SphereGeometry(.008+Math.sqrt((Number(node.total_value)||0)/maxVolume)*.011,12,8),new THREE.MeshBasicMaterial({color}));dot.position.copy(vector(Number(node.lat),Number(node.lon),1.016));scene.add(dot);dots.push(dot);
      }
      runtime.current={geo,texture,activeISO};
      const raycaster=new THREE.Raycaster(),mouse=new THREE.Vector2();let down=null;
      const pick=e=>{const rect=renderer.domElement.getBoundingClientRect();mouse.set((e.clientX-rect.left)/rect.width*2-1,-(e.clientY-rect.top)/rect.height*2+1);raycaster.setFromCamera(mouse,camera);const sphereHit=raycaster.intersectObject(globe)[0];const arcHit=raycaster.intersectObjects(arcs)[0];if(arcHit && (!sphereHit || arcHit.distance < sphereHit.distance+.04)){const link=arcHit.object.userData.link;const breakdown=Object.entries(link.families||{}).map(([name,value])=>`${name} : ${money(typeof value==='object'?value.value??value.value_usd:value)}`).join(' · ');return{label:`${countryName(nodeMap.get(String(link.source)))} → ${countryName(nodeMap.get(String(link.target)))}`,detail:`${money(link.value,false)}${breakdown?' · '+breakdown:''}`,link,node:nodeMap.get(String(link.target))};}if(!sphereHit)return null;const p=sphereHit.point.clone().normalize();const lat=Math.asin(p.y)*180/Math.PI,lon=Math.atan2(-p.z,p.x)*180/Math.PI;const feature=featureAt(geo,lon,lat);if(!feature)return null;const node=allNodes.find(n=>nodeISOs(n).some(iso=>featureISO(feature).includes(iso)));return{label:node ? countryName(node) : feature.properties.NAME_FR || feature.properties.ADMIN,detail:node?`${node.member_isos?.length>1?node.member_isos.length+' pays regroupés · ':''}Cliquer pour explorer ses routes`:'Aucune observation cartographiable ici',node};};
      const move=e=>{if(down && Math.hypot(e.clientX-down.x,e.clientY-down.y)>5){down.moved=true;setTooltip(null);return;}const result=pick(e);host.style.cursor=result?.node?'pointer':'grab';const rect=host.getBoundingClientRect();setTooltip(result?{...result,x:Math.min(e.clientX-rect.left+14,rect.width-230),y:Math.max(10,e.clientY-rect.top-65)}:null);};
      const pointerDown=e=>{down={x:e.clientX,y:e.clientY,moved:false};};
      const pointerUp=e=>{if(down&&!down.moved){const result=pick(e);if(result?.link&&handlers.current.onSelectRoute)handlers.current.onSelectRoute(result.link);else if(result?.node)handlers.current.onSelect(result.node);}down=null;};
      const leave=()=>{down=null;setTooltip(null);};
      renderer.domElement.addEventListener('pointermove',move);renderer.domElement.addEventListener('pointerdown',pointerDown);renderer.domElement.addEventListener('pointerup',pointerUp);renderer.domElement.addEventListener('pointerleave',leave);
      const observer=new ResizeObserver(()=>{const width=host.clientWidth,height=host.clientHeight;renderer.setSize(width,height);camera.aspect=width/Math.max(height,1);camera.updateProjectionMatrix();});observer.observe(host);
      let frame; const render=()=>{if(disposed)return;controls.update();renderer.render(scene,camera);frame=requestAnimationFrame(render);};render();setReady(true);
      cleanup=()=>{cameraState.current={position:camera.position.clone(),target:controls.target.clone()};cancelAnimationFrame(frame);observer.disconnect();controls.dispose();renderer.domElement.removeEventListener('webglcontextlost',lost);renderer.domElement.removeEventListener('pointermove',move);renderer.domElement.removeEventListener('pointerdown',pointerDown);renderer.domElement.removeEventListener('pointerup',pointerUp);renderer.domElement.removeEventListener('pointerleave',leave);const materials=new Set();scene.traverse(o=>{o.geometry?.dispose();if(o.material)materials.add(o.material);});materials.forEach(m=>m.dispose());texture.dispose();renderer.dispose();renderer.forceContextLoss();renderer.domElement.remove();runtime.current=null;};
    }).catch(()=>{if(!disposed)setError('Le fond cartographique local est indisponible. La vue Réseau reste accessible.');});
    return()=>{disposed=true;cleanup();};
  },[view,maxLinks,nodeMode,software]);

  useEffect(()=>{const r=runtime.current;if(!r)return;r.texture.image=drawMap(r.geo,r.activeISO,selectedISOs(selected));r.texture.needsUpdate=true;},[selected]);
  const count=usableLinks(view).length;
  if(software)return <CompatibleGlobe view={view} selected={selected} onSelect={onSelect} onSelectRoute={onSelectRoute} maxLinks={maxLinks} nodeMode={nodeMode} loadMap={loadMap}/>;
  return <div className="globe-stage" ref={container} aria-label="Globe terrestre interactif, glisser pour tourner et molette pour zoomer">
    {!ready&&!error&&<div className="globe-status"><span className="spinner"/>Préparation du globe…</div>}
    {error&&<div className="globe-status globe-error" role="alert">{error}</div>}
    <div className="globe-coordinate">ÉCHANGES DÉCLARÉS<br/><span>USD · SOURCE UN COMTRADE</span></div>
    <div className="globe-compass"><span>N</span><i>↑</i></div>
    {tooltip&&<div className="globe-tooltip" style={{left:Math.max(8,tooltip.x),top:tooltip.y}}><strong>{tooltip.label}</strong><span>{tooltip.detail}</span></div>}
    {count>maxLinks&&<div className="limit-note dark">Les {maxLinks} principaux liens sur {count} sont représentés.</div>}
  </div>;
}
