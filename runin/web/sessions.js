'use strict';
const renderSessions=(()=>{
 let alignReps=false
 const signedClock=t=>(t<0?'−':'')+clock(Math.abs(t))
 const paceLimit=5*60+30,hrFloor=90
 const cadenceTicks=[200,190,180,170,160,150]
 const zones=['I1','I2','I3','I4','I5','Unknown']
 const charts=[
  ['pace','Pace','min/km · Faster at the top',v=>clock(v)],
  ['hr','Heart rate','bpm',v=>fixed(v)],
  ['cad','Cadence','steps/min',v=>fixed(v)],
  ['temp','Watch temperature','°C',v=>fixed(v)],
 ]

 function at(points,time){
  let lo=0,hi=points.length
  while(lo<hi){
   const m=(lo+hi)>>1
   if(points[m].time<=time)lo=m+1
   else hi=m
  }
  const point=points[lo-1]
  return point?.time===time?point:null
 }

 async function load(s){
  if(!s.stream)s.stream=get('/api/workouts/'+s.id+'/session').then(raw=>{
   const points=raw.samples.map(([time,hr,speed,cad,temp])=>({
    time,hr,pace:speed>0?1000/speed:null,cad,temp
   })).sort((a,b)=>a.time-b.time)
   return {points,firstRep:raw.first_rep_s,zones:raw.zones,duration:raw.duration,reported:raw.reported,
           band:raw.temperature_label,
           description:raw.description,rpe:raw.rpe_raw,feel:raw.feel_raw}
  }).catch(error=>{s.stream=null;throw error})
  Object.assign(s,await s.stream)
 }

 async function draw({panel,picked,inks,current,retry}){
  panel.insertAdjacentHTML('beforeend','<p class="loading">Loading full recordings…</p>')
  const status=panel.querySelector('.loading')
  try{await Promise.all(picked.map(load))}catch{
   if(current()){
    status.innerHTML='Unable to load recordings. <button>Retry</button>'
    status.querySelector('button').onclick=retry
   }
   return
  }
  if(!current())return
  panel.querySelectorAll('[data-remove]').forEach((b,i)=>{
   const s=picked[i]
   const note=!s.points.length?'No recorded samples':!Object.keys(s.zones).length?'No zone data':''
   if(note)b.insertAdjacentHTML('beforeend',` <small>${note}</small>`)
  })
  panel.insertAdjacentHTML('beforeend',workoutDetails(picked,inks,zones))
  const active=picked.filter(s=>s.points.length)
  if(!active.length){status.textContent='No recorded samples for this selection.';return}
  status.remove()
  const canAlign=picked.every(s=>Number.isFinite(s.firstRep))
  if(!canAlign)alignReps=false
  const offset=s=>alignReps?s.firstRep:0
  let start,last,cursor
  const x=t=>last>start?100*(t-start)/(last-start):0
  const fullRange=new Set()
  const notes={}
  if(active.some(s=>s.points.some(p=>p.pace>paceLimit)||s.reported.some(r=>r[2]>paceLimit)))
   notes.pace='Slower than '+clock(paceLimit)+'/km clipped'
  if(active.some(s=>s.points.some(p=>p.hr!=null&&p.hr<hrFloor)))
   notes.hr='Below '+hrFloor+' bpm clipped'
  if(active.some(s=>s.points.some(p=>p.cad!=null&&(p.cad<cadenceTicks.at(-1)||p.cad>cadenceTicks[0]))))
   notes.cad='Outside 150–200 steps/min clipped'
  const hasReported=active.some(s=>s.reported.length)
  panel.querySelector('.notes').insertAdjacentHTML('beforebegin',`
   <div class="row"><div class="switch" role="group" aria-label="Alignment">
    <b>Align by</b> <button data-align="start">Workout start</button>
    <button data-align="rep" ${canAlign?'':'disabled'}>First rep</button></div>
    ${canAlign?'':'<small>First rep requires an identified work rep in every workout.</small>'}
   </div>
   <div class="row"><b><span id="time-origin"></span> · <span id="elapsed"></span></b><button id="pin">Pin cursor</button></div>
   <input id="scrub" type="range" aria-label="Elapsed seconds">
   <small>Hover or drag to compare. Click a graph to pin. Gaps indicate missing readings.</small>
   ${charts.map(([key,title,unit])=>`<div class="entry">
    <div class="row"><div><b>${title}</b> <small>${unit}</small></div>
    ${notes[key]?`<button id="${key}-range" aria-pressed="false">Show full range</button><small id="${key}-note">${notes[key]}</small>`:''}
    ${key==='pace'&&hasReported?'<small>Solid · watch &nbsp; Dashed · reported work pace</small>':''}
    <small data-values="${key}"></small></div>
    <div class="canvas"><svg class="trace" data-session="${key}" role="img" aria-label="${title} by elapsed time"></svg></div>
   </div>`).join('')}
   `)
  const graphs=new Map()
  const dot=i=>`<i style="background:${inks[i]}"></i>`
  function plot([key,title,unit,format]){
   const svg=panel.querySelector(`[data-session="${key}"]`)
   const values=picked.flatMap(s=>s.points)
   if(key==='pace')for(const s of picked)for(const [,,pace] of s.reported)values.push({pace})
   const limit=key==='pace'?paceLimit:hrFloor
   const direction=key==='pace'?-1:1
   const bounded=(key==='pace'||key==='hr')&&!fullRange.has(key)
   const fixedCadence=key==='cad'&&!fullRange.has(key)
   const clip=v=>fixedCadence?Math.max(cadenceTicks.at(-1),Math.min(cadenceTicks[0],v))
    :bounded&&direction*(v-limit)<0?limit:v
   const ticks=fixedCadence&&values.some(p=>p.cad!=null)?cadenceTicks:comparisonTicks(key,notes[key]&&bounded
    ?values.map(p=>({[key]:p[key]==null?null:clip(p[key])})):values)
   if(ticks.length&&bounded&&(notes[key]||clip(ticks.at(-1))!==ticks.at(-1))){
    const minSpan=key==='pace'?60:6
    const step=Math.ceil(Math.max(minSpan,direction*(ticks[0]-limit))/6)
    for(let i=0;i<7;i++)ticks[i]=limit+direction*(6-i)*step
   }
   if(!ticks.length){
    svg.innerHTML='<text x="50%" y="75" text-anchor="middle">No readings</text>'
    return
   }
   const y=v=>10+120*(clip(v)-ticks[0])/(ticks.at(-1)-ticks[0])
   const step=Math.max(1,Math.ceil((last-start)/6))
   const times=[0]
   for(let t=-step;t>=start;t-=step)times.unshift(t)
   for(let t=step;t<=last;t+=step)times.push(t)
   const labels=times.map(t=>
    `<text class="${t===0?'origin':''}" x="${x(t)}%" y="151" text-anchor="middle">${signedClock(t)}</text>`
   ).join('')
   const origin=alignReps?`<line class="rep-start" x1="${x(0)}%" x2="${x(0)}%" y1="5" y2="133" stroke="currentColor" stroke-dasharray="4 4"/>`:''
   const paths=picked.map((s,i)=>{
    let d='',prev=null
    for(const point of s.points){
     const v=point[key],t=point.time-offset(s)
     if(v==null){prev=null;continue}
     const connect=prev!=null&&t-prev<=5
     d+=(connect?'L':'M')+x(t).toFixed(5)+' '+y(v).toFixed(3)+(connect?'':'l0 0')
     prev=t
    }
    const reported=key==='pace'?s.reported.map(([a,b,v])=>
     `<path d="M${x(a-offset(s))} ${y(v)} H${x(b-offset(s))}" stroke-dasharray="6 3" stroke-width="3" vector-effect="non-scaling-stroke"/>`).join(''):''
    return `<g stroke="${inks[i]}" fill="none"><path d="${d}" stroke-linecap="round" stroke-width="1.4" vector-effect="non-scaling-stroke"/>${reported}</g>`
   }).join('')
   svg.innerHTML=comparisonGrid(ticks,y,v=>format(v))+`<g class="time-labels">${labels}</g>
    <svg width="100%" height="158" viewBox="0 0 100 158" preserveAspectRatio="none">${paths}</svg>${origin}<g class="marker"></g>`
   graphs.set(key,{y,marker:svg.querySelector('.marker'),values:panel.querySelector(`[data-values="${key}"]`),format})
   cursor.line(svg)
  }

  function inspect(t){
   panel.querySelector('#elapsed').textContent=signedClock(t)
   const readings=picked.map(s=>at(s.points,t+offset(s)))
   for(const [key,{marker,values,format,y}] of graphs){
    const pos=x(t)+'%'
    let dots=''
    values.innerHTML=picked.map((s,i)=>{
     const v=readings[i]?.[key]
     if(v!=null)dots+=`<circle cx="${pos}" cy="${y(v)}" r="4" stroke="var(--paper)" fill="${inks[i]}"/>`
     const rep=key==='pace'&&s.reported.find(([a,b])=>a<=t+offset(s)&&t+offset(s)<b)
     return `<span>${dot(i)}${format(v)}${rep?' / '+clock(rep[2])+'*':''}</span>`
    }).join(' ')
    marker.innerHTML=`<line x1="${pos}" x2="${pos}" y1="5" y2="133" stroke="currentColor" opacity=".6"/>`+dots
   }
  }
  function redraw(){
   start=Math.floor(Math.min(...active.map(s=>-offset(s))))
   last=Math.ceil(Math.max(...active.map(s=>s.duration-offset(s))))
   panel.querySelector('#time-origin').textContent=alignReps?'Time from first rep':'Elapsed time'
   panel.querySelectorAll('[data-align]').forEach(b=>b.setAttribute('aria-pressed',(b.dataset.align==='rep')===alignReps))
   const pin=panel.querySelector('#pin')
   pin.textContent='Pin cursor'
   pin.setAttribute('aria-pressed',false)
   cursor=comparisonCursor(panel,start,last,inspect)
   for(const chart of charts)plot(chart)
   const first=alignReps?0:Math.max(0,Math.round(Math.min(...active.map(s=>s.points[0].time))))
   panel.querySelector('#scrub').value=first
   inspect(cursor.value())
  }
  panel.querySelectorAll('[data-align]').forEach(b=>b.onclick=()=>{
   const next=b.dataset.align==='rep'
   if(next===alignReps)return
   alignReps=next
   redraw()
  })
  for(const chart of charts){
   const key=chart[0]
   const toggle=panel.querySelector(`#${key}-range`)
   if(!toggle)continue
   toggle.onclick=()=>{
    if(fullRange.has(key))fullRange.delete(key)
    else fullRange.add(key)
    toggle.setAttribute('aria-pressed',fullRange.has(key))
    panel.querySelector(`#${key}-note`).textContent=fullRange.has(key)?'Full range':notes[key]
    plot(chart)
    inspect(cursor.value())
   }
  }
  redraw()
 }
 return createWorkoutComparison({title:'Sessions',limit:4,draw})
})()
