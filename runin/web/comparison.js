'use strict';

// Each tab owns its selection, search, surface and cached workout requests.
function createWorkoutComparison({title,limit,draw}){
 let surface='Treadmill',query='',picked=[],oldest=false
 const inks=['var(--sea)','#9971d3','#da792c','#478dd0','#cc4763','#839629','#ae589c','#698195'].slice(0,limit)
 const clean=s=>s.toLowerCase().replaceAll('×','x').replace(/\s+/g,'')
 return function render(rows,nextSurface=surface){
  if(nextSurface!==surface){surface=nextSurface;query='';picked=[]}
  const sessions=rows.map(r=>({
   id:r.id, title:r.title||'Untitled run', time:Date.parse(r.day),
   date:date(r.day,true), duration:r.elapsed_s, environment:r.environment,
   version:r.processing_id
  }))
  const available=sessions.filter(s=>s.environment===surface.toLowerCase())
  const byId=new Map(available.map(s=>[s.id,s]))
  const dayMs=86400000
  const monday=t=>t-((new Date(t).getUTCDay()+6)%7)*dayMs
  const shortDate=t=>new Date(t).toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'})
  const firstWeek=y=>monday(Date.UTC(y,0,4))
  const years=new Map()
  for(const session of available){
   const start=monday(session.time)
   // Thursday determines both the ISO year and the month row.
   const y=new Date(start+3*dayMs).getUTCFullYear()
   if(!years.has(y))years.set(y,new Map())
   const weeks=years.get(y)
   if(!weeks.has(start))weeks.set(start,[])
   weeks.get(start).push(session)
  }
  const yearOptions=[...years.keys()].sort((a,b)=>b-a)
  let year=yearOptions[0],expanded
  picked=picked.flatMap(old=>{
   const s=byId.get(old.id)
   if(!s)return []
   if(old.version===s.version)s.stream=old.stream
   return [s]
  })
  main.innerHTML=`<div class="row"><div><h2>${esc(title)}</h2><small>${plural(available.length,'workout')} · ${esc(range)}</small></div>
  <div class="switch">${['Treadmill','Outdoors'].map(v=>`<button data-surface="${v}" aria-pressed="${surface===v}">${v}</button>`).join('')}</div></div>
  <p class="comparison-intro">${title==='Intervals'
    ? `Select up to ${limit} workouts with similar intervals to compare pace and heart rate rep by rep. Follow the lines to see whether your heart rate rises as you hold a steady pace. In the scatter plot, each dot represents one rep. Turn on rep numbers to see where the early and late efforts fall.`
    : `Compare pace, heart rate, cadence and watch temperature across up to ${limit} full workouts. Align by workout start to compare warm-ups, or by first rep to line up the efforts when warm-ups differ in length. Drag the slider to follow each workout and see how quickly your heart rate drops during recoveries.`}</p>
  <div class="compare"><section class="overlay"></section><section class="picker">
  <div class="finder"><label for="title-search"><b>Find workouts</b></label>
  <input type="search" id="title-search" placeholder="Search titles, e.g. 6x6">
  <div class="row"><small id="matches"></small><button id="order"></button></div></div>
  <div class="dates">
  <label>Year <select id="year"></select></label>
  <small>ISO weeks · Select a week to see workouts</small></div>
  <div class="weeks" role="group" aria-label="Workout weeks"></div>
  <div class="sessions" id="week-workouts"></div><small>All runs · Select up to ${inks.length}</small></section>
  </div>`
  const search=main.querySelector('#title-search'),list=main.querySelector('.sessions'),order=main.querySelector('#order')
  const panel=main.querySelector('.overlay')
  const yearSelect=main.querySelector('#year')
  yearSelect.innerHTML=yearOptions.map(y=>`<option>${y}</option>`).join('')
  yearSelect.disabled=!yearOptions.length
  search.value=query
  function results(){
   const searching=!!query.trim()
   main.querySelector('.dates').hidden=searching
   main.querySelector('.weeks').hidden=searching
   list.classList.toggle('search-results',searching)
   order.hidden=!searching
   order.textContent=oldest?'Oldest ↑':'Newest ↓'
   if(searching){
    const words=query.trim().split(/\s+/).map(clean)
    const found=available.filter(s=>words.every(word=>clean(s.title).includes(word)))
     .sort((a,b)=>oldest?a.time-b.time:b.time-a.time)
    main.querySelector('#matches').textContent=found.length+(found.length===1?' workout':' workouts')
    list.hidden=false
    list.innerHTML=found.map(s=>`<label><input type="checkbox" value="${s.id}" ${picked.includes(s)?'checked':picked.length>=inks.length?'disabled':''}>
     <small>${s.date}</small><b>${esc(s.title)}</b><small>${clock(s.duration)}</small></label>`).join('')||
     '<p>No matches. Try another title, surface or time range.</p>'
    return
   }
   const weeks=years.get(year)??new Map()
   if(expanded===undefined&&weeks.size)expanded=Math.max(...weeks.keys())
   const count=[...weeks.values()].reduce((n,runs)=>n+runs.length,0)
   main.querySelector('#matches').textContent=plural(count,'workout')
   const months=Array.from({length:12},()=>[])
   for(let t=firstWeek(year),n=1;t<firstWeek(year+1);t+=7*dayMs,n++){
    const runs=weeks.get(t)??[]
    const chosen=runs.filter(s=>picked.includes(s)).length
    const label=`Week ${n} · ${shortDate(t)} – ${shortDate(t+6*dayMs)} · ${plural(runs.length,'workout')}${chosen?', '+chosen+' selected':''}`
    months[new Date(t+3*dayMs).getUTCMonth()].push(
     `<button data-week-start="${t}" aria-expanded="${expanded===t}" aria-controls="week-workouts"
       aria-label="${label}" title="${label}" ${runs.length?'':'disabled'}>
       <b>${n}</b>${runs.length?`<span>${chosen?'✓'+chosen+'/':''}${runs.length}</span>`:''}</button>`)
   }
   main.querySelector('.weeks').innerHTML=count?months.map((buttons,i)=>
    `<div class="month-row"><strong>${new Date(Date.UTC(year,i,1)).toLocaleDateString('en-GB',{month:'short',timeZone:'UTC'})}</strong>
     ${buttons.join('')}</div>`).join(''):''
   list.hidden=expanded===null&&count>0
   if(!weeks.has(expanded)){
    list.innerHTML=count?'':'<p>No matches. Try a different title or date range.</p>'
    return
   }
   list.innerHTML=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map((name,i)=>{
    const t=expanded+i*dayMs
    const entries=weeks.get(expanded).filter(s=>s.time===t)
    return `<div class="weekday"><div><b>${name}</b> <small>${shortDate(t)}</small></div>
     ${entries.map(s=>`<label><input type="checkbox" value="${s.id}" ${picked.includes(s)?'checked':picked.length>=inks.length?'disabled':''}>
     <span><b>${esc(s.title)}</b><br><small>${clock(s.duration)}</small></span></label>`).join('')||'<small>—</small>'}</div>`
   }).join('')
  }
  main.querySelector('.weeks').onclick=e=>{
   const button=e.target.closest('[data-week-start]')
   if(!button)return
   const t=Number(button.dataset.weekStart)
   expanded=expanded===t?null:t
   results()
   main.querySelector(`[data-week-start="${t}"]`).focus({preventScroll:true})
  }
  yearSelect.onchange=()=>{year=Number(yearSelect.value);expanded=undefined;results()}
  search.oninput=()=>{query=search.value;results();list.scrollTop=0}
  order.onclick=()=>{oldest=!oldest;results();list.scrollTop=0}
  function select(next){
   if(next.length>inks.length)return
   picked=next
   const scroll=list.scrollTop
   results();list.scrollTop=scroll
   compare()
  }
  list.onchange=e=>{
   const s=byId.get(+e.target.value)
   select(e.target.checked?[...picked,s]:picked.filter(r=>r!==s))
  }
  let revision=0
  function compare(){
   const ticket=++revision
   panel.innerHTML=`<div class="row"><b>Compare workouts · ${picked.length}/${inks.length}</b><button id="clear">Clear all</button></div>
    <div class="legend">${picked.map((s,i)=>`<button data-remove="${i}" aria-label="Remove ${esc(s.title)} ${s.date}"><i style="background:${inks[i]}"></i>${s.date} · ${esc(s.title)} ×</button>`).join('')}</div>`
   if(!picked.length){panel.innerHTML='<b>Compare workouts</b><p>Select a workout to see heart rate and pace.</p>';return}
   panel.querySelector('#clear').onclick=()=>select([])
   panel.querySelectorAll('[data-remove]').forEach(b=>b.onclick=()=>select(picked.filter((_,i)=>i!==+b.dataset.remove)))
   draw({panel,picked,surface,inks,retry:compare,current:()=>ticket===revision&&panel.isConnected})
  }
  results();compare()
 }
}

function comparisonTicks(key,points){
 let min=Infinity,max=-Infinity
 for(const point of points){
  const value=point?.[key]
  if(!Number.isFinite(value))continue
  min=Math.min(min,value)
  max=Math.max(max,value)
 }
 if(min===Infinity)return []
 // Leave room for the markers, even for a single lap or identical readings.
 const pad=Math.max(1,(max-min)*.06)
 const floor=min<0?-Infinity:0
 const low=Math.max(floor,Math.floor(min-pad))
 const high=Math.ceil(max+pad)
 const step=Math.ceil((high-low)/6)
 const intervals=Math.max(4,Math.ceil((high-low)/step))
 const start=Math.max(floor,Math.floor((low+high-intervals*step)/2))
 const ticks=Array.from({length:intervals+1},(_,i)=>start+i*step)
 return key==='pace'?ticks:ticks.reverse()
}

function comparisonCursor(panel,first,last,inspect){
 const slider=panel.querySelector('#scrub'),pin=panel.querySelector('#pin')
 slider.min=first
 slider.max=last
 slider.value=first
 let pinned=false
 function lock(){
  pinned=!pinned
  pin.textContent=pinned?'Unpin cursor':'Pin cursor'
  pin.setAttribute('aria-pressed',pinned)
 }
 function bind(svg,position){
  function follow(event){
   const value=position(event)
   if(!pinned&&Number.isFinite(value)){
    slider.value=value
    inspect(+slider.value)
   }
   return Number.isFinite(value)
  }
  svg.onpointermove=follow
  svg.onclick=event=>{if(follow(event))lock()}
 }
 function line(svg){
  bind(svg,event=>{
   const box=svg.getBoundingClientRect()
   const fraction=Math.min(1,Math.max(0,(event.clientX-box.left)/box.width))
   return Math.round(first+(last-first)*fraction)
  })
 }
 pin.onclick=lock
 slider.oninput=()=>inspect(+slider.value)
 return {line,bind,value:()=>+slider.value}
}

function comparisonGrid(ticks,y,format){
 return ticks.map(v=>`<text x="-7" y="${y(v)+4}" text-anchor="end">${format(v)}</text><line x2="100%" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/>`).join('')
}

function workoutDetails(picked,inks,zones=[]){
const feelings=new Map([
 [0,'😩 Very bad'],[25,'🙁 Bad'],[50,'😐 Normal'],[75,'🙂 Good'],[100,'😄 Very good']
])
const effort=raw=>Number.isFinite(raw)&&raw>=0&&raw<=100?`${raw/10}/10`:'—'
 return `<div class="notes${zones.length?' with-zones':''}"><table>
  <caption>Workout details</caption>
  <thead><tr><th>Session</th><th>Description</th>
   ${zones.length?'<th class="temperature">Temperature</th>':''}
   ${zones.map(z=>`<th>${z}</th>`).join('')}
   <th>Perceived effort</th><th>Feeling</th></tr></thead>
  <tbody>${picked.map((s,i)=>`<tr>
   <td><i style="background:${inks[i]}"></i>${s.date}<br>${esc(s.title)}</td>
   <td>${esc(s.description||'—')}</td>
   ${zones.length?`<td class="temperature" data-band="${esc(s.band??'')}">${esc(s.band??'')}</td>`:''}
   ${zones.map(z=>`<td>${clock(s.zones[z])}</td>`).join('')}
   <td>${effort(s.rpe)}</td><td>${feelings.get(s.feel)??'—'}</td>
  </tr>`).join('')}</tbody></table></div>`
}
