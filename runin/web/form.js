'use strict';
const renderForm=(()=>{
const layers=new Set()
const options=['Trend lines','Connect reps','Lactate','Rep numbers']

// Fit HR against speed, then sample the fit along the pace axis.
function trend(points){
 const paces=points.map(p=>p.pace)
 const low=Math.min(...paces),high=Math.max(...paces)
 if(high-low<5||new Set(paces.map(Math.round)).size<3)return []
 const mean=f=>points.reduce((sum,p)=>sum+f(p),0)/points.length
 const speed=p=>1000/p.pace
 const centre=mean(speed),hr=mean(p=>p.hr)
 const slope=mean(p=>(speed(p)-centre)*(p.hr-hr))/mean(p=>(speed(p)-centre)**2)
 return Array.from({length:41},(_,i)=>{
  const pace=low+(high-low)*i/40
  return {pace,hr:hr+slope*(1000/pace-centre)}
 })
}
return createWorkoutComparison({title:'Intervals',limit:8,draw:drawIntervals})

async function drawIntervals({panel,picked,surface,inks,retry,current}){
  panel.insertAdjacentHTML('beforeend', ['hr','pace'].map(k=>`<div class="entry"><b>${k==='hr'?'Average HR':'Average lap pace'}</b> <small>${k==='hr'?'bpm · First minute excluded for work reps of 3 min or longer':'min/km · Faster at the top'}</small>
    <div class="canvas"><svg class="trace" data-key="${k}" height="158" role="img" aria-label="${k} by rep number"></svg></div></div>`).join('')+
   `<div class="entry scatter">
     <div class="row"><b>Average HR vs lap pace</b><div class="legend">
      ${options.map(key=>`<button data-layer="${key}" aria-pressed="${layers.has(key)}">${key}</button>`).join('')}
     </div></div>
     <small>Average HR (bpm) · Lactate in mmol/L</small>
     <div class="canvas"><svg class="trace" id="scatter" role="img" aria-label="Average HR by lap pace"></svg></div>
     <div class="pace-caption">Average lap pace (min/km) · Faster to the right →</div>
    </div>
    <div class="row"><small>Rep number · Recoveries excluded</small><button id="pin">Pin cursor</button></div>
    <input id="scrub" type="range" min="0" aria-label="Inspect rep number">
    <div id="readings"></div><small>Hover a line or dot or drag the slider. Click to pin. Each workout starts at rep 1. Unparsed runs may include unidentified rests.
    ${surface==='Treadmill'?'* Reported treadmill rep pace. Other values use Garmin lap data.':''} Both axes scale to the selected workouts.</small>`)
  const summary=panel.querySelector('#readings')
  summary.textContent='Loading laps…'
  try{
   await Promise.all(picked.map(async s=>{
    if(!s.stream)s.stream=get('/api/workouts/'+s.id+'/laps').then(trace=>{
     const points=[undefined,...trace.points]
     return {description:trace.description,rpe:trace.rpe_raw,feel:trace.feel_raw,
             points,first:trace.points.length?1:undefined,aligned:trace.aligned,hasPace:points.some(p=>p?.pace!=null)}
    }).catch(error=>{s.stream=null;throw error})
    Object.assign(s,await s.stream)
   }))
  }catch{
   if(current()){
    summary.innerHTML='Unable to load laps. <button>Retry</button>'
    summary.querySelector('button').onclick=retry
   }
   return
  }
  if(!current())return
  panel.insertAdjacentHTML('beforeend',workoutDetails(picked,inks))
  const first=Math.min(...picked.map(s=>s.first??Infinity))
  if(!Number.isFinite(first)){summary.textContent='No recorded laps.';return}
  const last=Math.max(...picked.map(s=>s.points.length-1))
  const xPos=lap=>last===first?50:100*(lap-first)/(last-first)
  panel.querySelectorAll('[data-remove]').forEach((b,i)=>{
   const s=picked[i]
   if(!s.aligned)b.insertAdjacentHTML('beforeend',' <small>Unparsed · whole-lap HR and cadence</small>')
   if(!s.hasPace)b.insertAdjacentHTML('beforeend',' <small>No pace</small>')
  })
  const graphs=panel.querySelectorAll('svg[data-key]')
  const cursor=comparisonCursor(panel,first,last,inspect)
  const allPoints=picked.flatMap(s=>s.points)
  const axes={hr:comparisonTicks('hr',allPoints),pace:comparisonTicks('pace',allPoints)}
  const y=(k,v)=>{
   const ticks=axes[k]
   const fraction=(v-ticks[0])/(ticks.at(-1)-ticks[0])
   return 10+120*Math.max(0,Math.min(1,fraction))
  }
  const scatter=panel.querySelector('#scatter')
  const series=picked.map(s=>s.points.filter(p=>p?.hr>0&&p.pace>0))
  const pairs=series.flat()
  const bpm=comparisonTicks('hr',pairs),pace=comparisonTicks('pace',pairs).reverse()
  const sx=v=>100*(v-pace[0])/(pace.at(-1)-pace[0])
  const sy=v=>18+178*(v-bpm[0])/(bpm.at(-1)-bpm[0])
  function drawScatter(){
   if(!pairs.length){
    scatter.innerHTML='<text x="50%" y="100" text-anchor="middle">No paired HR and pace readings</text>'
    return
   }
   const grid=comparisonGrid(bpm,sy,String)
   const ticks=pace.map(v=>`<text x="${sx(v)}%" y="218" text-anchor="middle">${clock(v)}</text>`).join('')
   let paths='',dots='',labels=''
   series.forEach((points,i)=>{
    function line(data,dashed){
     const d=data.map((p,j)=>(j&& (dashed||p.lap===data[j-1].lap+1)?'L':'M')+sx(p.pace)+' '+sy(p.hr)).join(' ')
     if(d)paths+=`<path d="${d}" fill="none" stroke="${inks[i]}" vector-effect="non-scaling-stroke" ${dashed?'stroke-dasharray="6 4" stroke-width="2"':'opacity=".5" stroke-width="1.5"'}/>`
    }
    if(layers.has('Trend lines'))line(trend(points),true)
    if(layers.has('Connect reps'))line(points,false)
    for(const p of points){
     const x=sx(p.pace),y=sy(p.hr)
     const sample=layers.has('Lactate')&&p.lactate!=null
     const caption=[layers.has('Rep numbers')?'#'+p.lap:'',sample?fixed(p.lactate,1):''].filter(Boolean).join(' · ')
     dots+=`<circle data-lap="${p.lap}" cx="${x}%" cy="${y}" r="${sample?6:4.5}" fill="${inks[i]}" stroke="var(--paper)" stroke-width="1.3"><title>${picked[i].date} · Rep ${p.lap} · ${clock(p.pace)}/km · ${fixed(p.hr)} bpm</title></circle>`
     if(caption)labels+=`<text x="${x}%" y="${y-9}" text-anchor="${x<12?'start':x>88?'end':'middle'}" fill="${inks[i]}">${caption}</text>`
    }
   })
   scatter.innerHTML=grid+`<g class="pace-ticks">${ticks}</g>
    <svg height="200" viewBox="0 0 100 200" preserveAspectRatio="none">${paths}</svg>${dots}
    <g class="dot-labels">${labels}</g><g class="active-rep"></g>`
   highlight(cursor.value())
  }
  function highlight(t){
   const active=scatter.querySelector('.active-rep')
   if(!active)return
   active.innerHTML=picked.map((s,i)=>{
    const p=s.points[t]
    return p?.hr>0&&p.pace>0?`<circle cx="${sx(p.pace)}%" cy="${sy(p.hr)}" r="8" fill="none" stroke="${inks[i]}" stroke-width="2"/>`:''
   }).join('')
  }
  cursor.bind(scatter,event=>Number(event.target.dataset.lap))
  panel.querySelectorAll('[data-layer]').forEach(button=>button.onclick=()=>{
   const key=button.dataset.layer
   if(layers.has(key))layers.delete(key)
   else layers.add(key)
   button.setAttribute('aria-pressed',layers.has(key))
   drawScatter()
  })
  drawScatter()
  function inspect(t){
   highlight(t)
   const x=xPos(t)+'%'
   for(const svg of graphs){
    const k=svg.dataset.key
    svg.querySelector('g').innerHTML=`<line x1="${x}" x2="${x}" y1="5" y2="133" stroke="currentColor" opacity=".6"/>`+
     picked.map((s,i)=>s.points[t]?.[k]!=null?`<circle cx="${x}" cy="${y(k,s.points[t][k])}" r="4.5" stroke="var(--paper)" stroke-width="1.5" fill="${inks[i]}"/>`:'').join('')
   }
   // Use one efficiency rank for the HR and pace pair.
   const scores=picked.map(s=>{
    const p=s.points[t]
    if(!(p?.hr>0 && p.pace>0))return null
    return Number((60000/(p.hr*p.pace)).toFixed(3))
   })
   const ordered=[...new Set(scores.filter(Number.isFinite))].sort((a,b)=>b-a)
   function rankStyle(score){
    if(score==null||ordered.length<2)return ''
    const rank=ordered.indexOf(score)
    const hue=Math.round(145*(1-rank/(ordered.length-1)))
    return ` class="ranked" style="--hue:${hue}" title="Combined HR and pace rank: ${rank+1}"`
   }
   panel.querySelector('#readings').innerHTML=`<div class="row"><b>Rep ${t}</b>
    ${ordered.length>1?'<small class="rank-key">Best <i></i> Worst · HR and pace combined</small>':''}</div>
    <table><thead><tr><th>Session</th><th>Rep</th><th>Max bpm</th><th>Avg bpm</th><th>/km</th><th>spm</th><th>Lap km</th><th>Lap duration</th><th>Lactate (mmol/L)</th><th class="temperature">Temperature</th></tr></thead><tbody>${picked.map((s,i)=>{
     const p=s.points[t],rank=rankStyle(scores[i])
     return `<tr><td><i style="background:${inks[i]}"></i>${s.date}</td>${p?`<td>${t}</td><td>${p.max_hr??'—'}</td><td${rank}>${fixed(p.hr,0)}</td><td${rank}>${clock(p.pace)}${p.reported?'*':''}</td><td>${fixed(p.cad,0)}</td><td>${fixed(p.km,2)}</td><td>${clock(p.duration)}</td><td>${p.lactate==null?'':fixed(p.lactate,1)}</td>
      <td class="temperature" data-band="${esc(p.temperature_label??'')}">${esc(p.temperature_label??'')}</td>`:`<td colspan="9">${t>=s.points.length?'Finished':'—'}</td>`}</tr>`
    }).join('')}</tbody></table>`
  }
  for(const svg of graphs){
   const k=svg.dataset.key,ticks=axes[k]
   if(!ticks.length){
    svg.innerHTML='<text x="50%" y="75" text-anchor="middle">No readings for this selection</text><g></g>'
    continue
   }
   const grid=comparisonGrid(ticks,v=>y(k,v),k==='hr'?String:clock)
   const step=Math.max(1,Math.ceil((last-first)/8))
   const labels=[]
   for(let n=first;n<=last;n+=step){
    if(n===first||last-n>=step)labels.push(n)
   }
   if(last!==first)labels.push(last)
   const ticksX=labels.map(n=>`<text x="${xPos(n)}%" y="151" text-anchor="middle">${n}</text>`).join('')
   const lines=picked.map((s,i)=>{
    let path='',markers='',prev=-2
    s.points.forEach((p,t)=>{
     if(p?.[k]==null)return
     const x=xPos(t),height=y(k,p[k]).toFixed(1)
     path+=(prev===t-1?'L':'M')+x+' '+height
     markers+=`<circle cx="${x}%" cy="${height}" r="${last-first>40?2:3.5}" fill="${inks[i]}"/>`
     prev=t
    })
    return `<svg width="100%" height="158" viewBox="0 0 100 158" preserveAspectRatio="none" overflow="visible"><path stroke="${inks[i]}" stroke-width="1.8" vector-effect="non-scaling-stroke" fill="none" d="${path}"/></svg>${markers}`
   }).join('')
   svg.innerHTML=grid+ticksX+lines+'<g></g>'
   cursor.line(svg)
  }
  inspect(cursor.value())
}
})()
