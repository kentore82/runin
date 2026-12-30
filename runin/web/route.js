'use strict';

function routeMap(route){
  if(!route)return '';
  return `<div class="route-map">
    <div class="row"><b>${esc(route.place||'GPS route')}</b>
      <div class="map-controls">
        <button data-zoom="-1" aria-label="Zoom out">−</button>
        <button data-zoom="0">Fit route</button>
        <button data-zoom="1" aria-label="Zoom in">+</button>
      </div>
    </div>
    <svg viewBox="0 0 480 220" role="img" aria-label="GPS route with kilometre markers">
      <g class="map-tiles"></g>
      <g class="route-lines">${route.paths.map(path=>
        `<polyline points="${path.map(([x,y])=>x+','+y).join(' ')}" fill="none"
          stroke="var(--sea)" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"
          vector-effect="non-scaling-stroke"/>`).join('')}</g>
      <g class="route-labels"></g>
      <circle class="route-cursor" cx="-20" cy="-20" r="6" stroke="white" stroke-width="2" fill="#c32761"/>
    </svg>
    <div class="row"><small><b class="sea">◯ Start</b> · <b class="rust">● Finish</b></small>
      <small><a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a></small>
    </div>
    <output>Move over the route or elevation profile to explore</output>
  </div>`;
}

// The fitted map supplies a tile anchor in the same coordinate space as the route.
function visibleTiles(background,zoom,left,top){
  const anchor=background.tiles[0];
  const [z,x,y]=anchor.key.split('/').map(Number);
  const level=Math.min(19,z+Math.log2(zoom)), scale=2**(level-z);
  const size=background.size*zoom/scale;
  const col=(x+(left-anchor.x)/background.size)*scale;
  const row=(y+(top-anchor.y)/background.size)*scale;
  const count=2**level, tiles=[];
  for(let i=Math.floor(col);i<col+480/size;i++){
    for(let j=Math.max(0,Math.floor(row));j<Math.min(count,row+220/size);j++){
      const url=background.url.replace('{z}',level).replace('{x}',(i%count+count)%count).replace('{y}',j);
      tiles.push(`<image href="${esc(url)}"
        x="${(i-col)*size}" y="${(j-row)*size}" width="${size}" height="${size}"/>`);
    }
  }
  return tiles.join('');
}

function linkDistanceCharts(body,length,onSelect){
  const charts=body.querySelectorAll('.race-profile .trace');
  const clamp=value=>Math.max(0,Math.min(1,value));
  const lines=[];
  function update(distance){
    const x=100*clamp(distance/length)+'%';
    for(const line of lines){
      line.setAttribute('visibility','visible');
      line.setAttribute('x1',x);
      line.setAttribute('x2',x);
    }
  }
  if(length>0){
    for(const chart of charts){
      chart.insertAdjacentHTML('beforeend','<line class="distance-cursor" x1="0" x2="0" visibility="hidden" y1="8" y2="124" stroke="#c32761" stroke-width="2"/>');
      lines.push(chart.querySelector('.distance-cursor'));
      chart.onpointerdown=chart.onpointermove=e=>{
        const rect=chart.getBoundingClientRect();
        if(!rect.width)return;
        const distance=length*clamp((e.clientX-rect.left)/rect.width);
        update(distance);
        onSelect?.(distance);
      };
    }
  }
  return update;
}

function linkRoute(body,{route,profile},drift=null){
  const {paths,markers,background}=route;
  const points=paths.flat().filter(p=>Number.isFinite(p[2]));
  const map=body.querySelector('.route-map'), svg=map.querySelector('svg');
  const tiles=svg.querySelector('.map-tiles'), cursor=svg.querySelector('.route-cursor');
  const length=profile.at(-1)?.[0]??drift?.length;
  let zoom=1,left=0,top=0,selection=null,drag=null,timer;
  let painted=null;
  const clamp=(v,max)=>Math.max(0,Math.min(max,v));
  const project=([x,y])=>[(x-left)*zoom,(y-top)*zoom];
  function position(){
    const [x,y]=selection?project(selection):[-20,-20];
    cursor.setAttribute('cx',x);
    cursor.setAttribute('cy',y);
  }
  function draw(){
    left=clamp(left,480-480/zoom);
    top=clamp(top,220-220/zoom);
    svg.querySelector('.route-lines').setAttribute('transform',`scale(${zoom}) translate(${-left} ${-top})`);
    const [sx,sy]=project(paths[0][0]),[fx,fy]=project(paths.at(-1).at(-1));
    svg.querySelector('.route-labels').innerHTML=markers.map(m=>{
      const [x,y]=project(m),km=m[2];
      return `<g data-km="${km}" transform="translate(${x} ${y})">
        <circle r="${km%5?7:9}" fill="${km%5?'#fff':'#143d42'}" stroke="#143d42"/>
        <text y="3.3" text-anchor="middle" font-size="9" font-weight="700" fill="${km%5?'#143d42':'#fff'}">${km}</text></g>`;
    }).join('')+`<circle cx="${sx}" cy="${sy}" r="6" fill="white" stroke="#00776d" stroke-width="3"/>
      <circle cx="${fx}" cy="${fy}" r="4" fill="#b65b1a" stroke="white"/>`;
    position();
    map.querySelector('[data-zoom="-1"]').disabled=zoom===1;
    map.querySelector('[data-zoom="1"]').disabled=zoom===16;
    clearTimeout(timer);
    if(painted){
      tiles.setAttribute('transform',`translate(${(painted.left-left)*zoom} ${(painted.top-top)*zoom}) scale(${zoom/painted.zoom})`);
    }
    timer=setTimeout(()=>{
      if(!map.isConnected||!map.closest('details').open)return;
      painted={left,top,zoom};
      tiles.removeAttribute('transform');
      tiles.innerHTML=visibleTiles(background,zoom,left,top);
      tiles.style.visibility='visible';
    },120);
  }
  map.closest('details').addEventListener('toggle',e=>{if(e.target.open)draw();});
  tiles.addEventListener('error',()=>{tiles.style.visibility='hidden';},true);
  map.querySelector('.map-controls').onclick=e=>{
    const step=e.target.dataset.zoom;
    if(step==null)return;
    const [x,y]=selection||[left+240/zoom,top+110/zoom];
    zoom=Number(step)?Math.max(1,Math.min(16,zoom*2**Number(step))):1;
    left=x-240/zoom;
    top=y-110/zoom;
    draw();
  };
  function nearest(rows,metric){
    let best=null,min=Infinity;
    for(const p of rows){
      const d=metric(p);
      if(d<min){min=d;best=p;}
    }
    return best;
  }
  function highlight(point,distance,follow){
    selection=point;
    if(follow&&point){
      const [x,y]=project(point);
      if(x<8||x>472||y<8||y>212){
        left=point[0]-240/zoom;
        top=point[1]-110/zoom;
        draw();
      }
    }
    position();
    const altitude=nearest(profile,p=>Math.abs(p[0]-distance))?.[1];
    const readings=[fixed(distance/1000,2,' km'),fixed(altitude,0,' m')];
    if(drift){
      const sample=nearest(drift.points,p=>{
        if(!p)return Infinity;
        const gap=Math.abs(p[0]-distance);
        return gap<=p[3]+1e-6?gap:Infinity;
      });
      readings.push(fixed(sample?.[1],0,' bpm'),sample?raceMinutes(sample[2])+'/km':'— /km');
    }
    map.querySelector('output').textContent=readings.join(' · ');
    updateCharts(distance);
  }
  const updateCharts=linkDistanceCharts(body,length,distance=>{
    const point=nearest(points,p=>Math.abs(p[2]-distance));
    highlight(point&&Math.abs(point[2]-distance)<50?point:null,distance,true);
  });
  const local=e=>new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  function inspect(e){
    const {x,y}=local(e),km=e.target.closest('[data-km]')?.dataset.km;
    const p=nearest(points,p=>km?Math.abs(p[2]-km*1000):
      (p[0]-left-x/zoom)**2+(p[1]-top-y/zoom)**2);
    if(!p)return;
    const [px,py]=project(p);
    if(km||Math.hypot(px-x,py-y)<15)highlight(p,km?km*1000:p[2],false);
  }
  svg.onpointerdown=e=>{
    inspect(e);
    if(zoom===1)return;
    svg.setPointerCapture(e.pointerId);
    drag={left,top,start:local(e),id:e.pointerId};
  };
  svg.onpointermove=e=>{
    if(!drag){inspect(e);return;}
    if(drag.id!==e.pointerId)return;
    const {x,y}=local(e);
    left=drag.left+(drag.start.x-x)/zoom;
    top=drag.top+(drag.start.y-y)/zoom;
    draw();
  };
  svg.onlostpointercapture=()=>{drag=null;};
  draw();
}
