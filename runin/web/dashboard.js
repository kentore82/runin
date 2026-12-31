'use strict';
const main = document.querySelector('main');
const tabs = ['Training','Intervals','Lactate','Sessions','Long runs','Races','Health'];
const ranges = {'1M':1,'3M':3,'5M':5,'1Y':12,'All time':null};
const day = 86400000;
const esc = value => String(value).replaceAll('&','&amp;').replaceAll('<','&lt;')
  .replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
const iso = ms => new Date(ms).toISOString().slice(0,10);
function rangeStart(end,months){
  // Both API dates are inclusive. Clamp the prior boundary to its month's last day.
  const today=new Date(end);
  const year=today.getUTCFullYear(), month=today.getUTCMonth()-months;
  const lastDay=new Date(Date.UTC(year,month+1,0)).getUTCDate();
  return iso(Date.UTC(year,month,Math.min(today.getUTCDate(),lastDay)+1));
}
const date = (s,year=false) => new Date(s).toLocaleDateString('en-GB',
  {timeZone:'UTC',day:'numeric',month:'short',year:year?'numeric':undefined});
const span = w => w.start===w.end ? date(w.start,true) : date(w.start)+' – '+date(w.end,true);
const plural=(n,label)=>n+' '+label+(n===1?'':'s');
const fixed = (v,n=0,s='') => v==null ? '—' : v.toFixed(n)+s;
function clock(value) {
  if(value==null) return '—';
  const t=Math.round(value), pad=v=>String(v).padStart(2,'0');
  return (t>=3600?Math.floor(t/3600)+':'+pad(Math.floor(t/60)%60):Math.floor(t/60))+':'+pad(t%60);
}
const duration = s => s==null?'—':Math.floor(Math.round(s/60)/60)+'h '+String(Math.round(s/60)%60).padStart(2,'0')+'m';
const button = (attr,value,selected,text=value) =>
  `<button data-${attr}="${esc(value)}" aria-pressed="${selected}">${text}</button>`;
const empty = text=>`<p class="empty">${text}</p>`;
const colors=['var(--sea)','#508ec4','var(--rust)','#9468c0','#cf6376','#58864a','#378aae','#b77d23'];
const metrics=[
 ['distance_m','Distance',v=>fixed(v/1000,2,' km')],
 ['timer_s','Running time',duration],
 ['resting_hr','Resting HR',v=>fixed(v,1,' bpm')],
 ['hrv_ms','Overnight HRV',v=>fixed(v,1,' ms')],
 ['sleep_score','Sleep score',v=>fixed(v,1,' / 100')],
 ['sleep_s','Sleep duration',duration],
 ['stress','Daily stress',v=>fixed(v,1)]
];
const format=(m,v)=>v==null?'—':metrics[m][2](v);
const comparisons={Intervals:renderForm,Sessions:renderSessions}
let page=location.hash==='#lactate'?'Lactate':location.hash==='#races'?'Races':location.hash==='#long-runs'?'Long runs':location.hash==='#sessions'?'Sessions':['#form','#intervals'].includes(location.hash)?'Intervals':'Training',range='All time',unit='Time';
let data=[],index=0,request=0,start,end;
const tip=document.createElement('div');
tip.id='tooltip';
tip.hidden=true;
document.querySelector('#runin').append(tip);
function tooltip(e,text) {
  tip.textContent=text;
  tip.hidden=false;
  tip.style.left=Math.max(4,Math.min(innerWidth-tip.offsetWidth-6,e.clientX+10))+'px';
  tip.style.top=Math.max(4,e.clientY-tip.offsetHeight-12)+'px';
}
function healthPeriods(days) {
  if(!days.length) return [];
  const size=range==='1Y'?7:range==='All time'?28:1;
  const periods=[];
  for(let last=Date.parse(end);last>=Date.parse(start);last-=size*day){
    const first=Math.max(Date.parse(start),last-(size-1)*day);
    const rows=days.filter(d=>d.day>=iso(first)&&d.day<=iso(last));
    const item={start:iso(first),end:iso(last),valid_days:{},averages:{},observed:rows.length===1?rows[0].day:null};
    for(const [key] of metrics.slice(2)){
      const values=rows.map(r=>r[key]).filter(v=>v!=null);
      item.valid_days[key]=values.length;
      item.averages[key]=values.length?values.reduce((a,b)=>a+b,0)/values.length:null;
    }
    periods.unshift(item);
  }
  return periods;
}
const reading=(w,m)=>m<2?w[metrics[m][0]]:w.averages[metrics[m][0]];
const validCount=(w,m)=>m<2?w.activities:w.valid_days[metrics[m][0]];
const mileageBands=[
  [60000,'0–60','#8595a5'],[100000,'60–100','#438aca'],
  [120000,'100–120','#168a74'],[140000,'120–140','#db832e'],[Infinity,'140+','#bf4761']
];
function mileageColor(metres){
  return metres==null?'currentColor':mileageBands.find(([limit])=>metres<limit)[2];
}
function mileageLegend(){
  return `<div class="mileage"><b>Weekly distance (km)</b>${mileageBands.map(([,label,color])=>
    `<span><i class="swatch" style="background:${color}"></i>${label}</span>`).join('')}</div>`;
}
const seasons=[['Winter','#548dcc'],['Spring','#38a177'],['Summer','#d7ab32'],['Autumn','#ce763f']];
function weekInfo(w){
  // Thursday determines the ISO year and which season gets a boundary week.
  const start=new Date(w.start);
  const thursday=new Date(+start+(3-(start.getUTCDay()+6)%7)*day);
  const year=thursday.getUTCFullYear();
  const week=1+Math.floor((thursday-Date.UTC(year,0,1))/(7*day));
  const season=Math.floor(((thursday.getUTCMonth()+1)%12)/3);
  return {week,year,season};
}
function weeklyAxis(bottom){
  const weeks=data.map(weekInfo),n=weeks.length;
  const pos=i=>100*i/n+'%';
  let bands='',labels='';
  for(let i=0;i<n;i++){
    const {week,year,season}=weeks[i];
    labels+=`<text class="week-tick" x="${pos(i+.5)}" y="${bottom+20}" text-anchor="middle">${week}</text>`;
    if(i&&season===weeks[i-1].season)continue;
    let end=i+1;
    while(end<n&&weeks[end].season===season)end++;
    const [name,color]=seasons[season];
    const lastYear=weeks[end-1].year;
    const years=year===lastYear?year:year+'–'+String(lastYear).slice(-2);
    bands+=`<g class="season"><rect x="${pos(i)}" width="${pos(end-i)}" y="${bottom+29}" height="23" fill="${color}" opacity=".23"/>
      <rect x="${pos(i)}" width="${pos(end-i)}" y="${bottom+29}" height="3" fill="${color}"/>
      <text x="${pos((i+end)/2)}" y="${bottom+45}" text-anchor="middle" data-name="${name}" data-years="${years}">${name}</text></g>`;
  }
  return `<g class="time-axis"><text x="-7" y="${bottom+20}" text-anchor="end">Wk</text>${labels}${bands}</g>`;
}
// Keep all weeks inspectable even when there is only room to label some.
function fitWeeklyAxes(){
  for(const svg of main.querySelectorAll('.weekly-history [data-trend]')){
    const ticks=svg.querySelectorAll('.week-tick');
    const stride=Math.max(1,Math.ceil(ticks.length*17/svg.clientWidth));
    ticks.forEach((tick,i)=>tick.style.display=i%stride?'none':'');
    for(const band of svg.querySelectorAll('.season')){
      const width=band.querySelector('rect').getBoundingClientRect().width;
      const text=band.querySelector('text'),{name,years}=text.dataset;
      text.textContent=width>108?name+' '+years:width>53?name:width>28?name.slice(0,3):'';
    }
  }
}
new ResizeObserver(fitWeeklyAxes).observe(main);

function weekBar(i,value,y){
  const width=Math.min(76/data.length,9),left=100*(i+.5)/data.length-width/2;
  const metres=data[i].distance_m;
  // Time uses the same proportional colour bands as the distance bar.
  let base=0,segments='';
  for(const [limit,,color] of mileageBands){
    const top=metres>0?value*Math.min(1,limit/metres):value;
    segments+=`<rect x="${left}%" width="${width}%" y="${y(top)}" height="${y(base)-y(top)}" fill="${color}"/>`;
    if(top>=value)break;
    base=top;
  }
  return `<g class="week-bar">${segments}</g>`;
}
function trend(m){
  const values=data.map(w=>reading(w,m)), valid=values.filter(v=>v!=null);
  const color=colors[m], bars=m<2, n=values.length;
  const showWeekAxis=m===1||(m===0&&!data.some(w=>w.timer_s!=null));
  const lo=valid.length?Math.min(...valid):0, hi=valid.length?Math.max(...valid):0;
  const pad=Math.max(m===5?60:1,(hi-lo)*.15);
  const step=m===0?10000:3600;
  const intervals=Math.max(1,Math.ceil(hi/step));
  const low=bars?0:lo-pad,high=bars?intervals*step:hi+pad;
  const ticks=bars?Array.from({length:intervals+1},(_,i)=>i*step):[high,low];
  const bottom=bars?12+Math.max(130,intervals*16):82;
  const x=i=>(100*(i+.5)/n)+'%', y=v=>bottom-(bottom-12)*(v-low)/(high-low);
  const axis=v=>m===0?v/1000:m===1?v/3600:m===5?(v/3600).toFixed(1)+'h':Math.round(v);
  const label=metrics[m][1],v=values[index];
  const barColor=i=>bars?mileageColor(data[i].distance_m):color;
  const points=values.map((value,i)=>{
    if(value==null)return '';
    if(bars)return weekBar(i,value,y);
    const prev=values[i-1];
    return (prev==null?'':`<line x1="${x(i-1)}" x2="${x(i)}" y1="${y(prev)}" y2="${y(value)}" stroke="${color}" stroke-width="2"/>`)+
      `<circle cx="${x(i)}" cy="${y(value)}" r="${n>60?2:4}" fill="${color}"/>`;
  }).join('');
  return `<div class="entry trend"><div><b>${label}${bars?(m===0?' (km)':' (h)'):''}</b><big style="color:${color}">${format(m,v)}</big>
    <small>${plural(validCount(data[index],m),m<2?'run':'day')}</small></div>
    <div class="plot">${!valid.length?empty('No readings'):`<svg data-trend="${m}" height="${bottom+(showWeekAxis?58:12)}" role="img" aria-label="${label} history">
      ${ticks.map(t=>`<text x="-7" y="${y(t)+4}" text-anchor="end" fill="currentColor" font-size="11">${axis(t)}</text><line x2="100%" y1="${y(t)}" y2="${y(t)}" stroke="var(--line)"/>`).join('')}
      ${showWeekAxis?weeklyAxis(bottom):''}
      ${points}<line x1="${x(index)}" x2="${x(index)}" y1="4" y2="${bottom+8}" stroke="currentColor" stroke-dasharray="3 4"/>
      ${v==null?'':`<circle cx="${x(index)}" cy="${y(v)}" fill="${barColor(index)}" r="6" stroke="var(--paper)" stroke-width="2"/>`}
    </svg>`}</div></div>`;
}
function history(list) {
  return `<section class="${page==='Training'?'weekly-history':''}"><div id="charts"><div class="row"><h3>${page==='Training'?'Weekly history':'Health history'}</h3>
    <b>${span(data[index])}</b></div>
    ${data[index].observed && data[index].start!==data[index].end?`<p class="subtitle">One observation · ${date(data[index].observed,true)}</p>`:''}
    <small>${page==='Training'?'Select a week on either chart. Time bars use the same distance proportions.':'Select a date on any chart. Gaps indicate missing observations.'}</small>
    ${page==='Training'?mileageLegend():''}
    ${list.map(trend).join('')}
    <div class="range"><span>${date(data[0].start,true)}</span><span>${date(data.at(-1).end,true)}</span></div>
    </div><label class="chart-controls">Inspect period<input type="range" min="0" max="${data.length-1}" value="${index}" aria-valuetext="${span(data[index])}"></label></section>`;
}
const zoneColors={I1:'#358e83',I2:'#548dcc',I3:'#c99b34',I4:'#dd7841',I5:'#bb5377',Unknown:'#829195'};
function zones(w){
  const byTime=unit==='Time';
  const entries=Object.entries(zoneColors).map(([name,color])=>{
    const z=w.zones[name];
    if(!z)return null;
    const amount=byTime?z.duration_s:z.distance_m;
    return {name,color,amount,value:byTime?clock(amount):fixed(amount/1000,2,' km'),pct:byTime?z.time_pct:z.distance_pct};
  }).filter(z=>z&&(z.name!=='Unknown'||z.amount>0));
  return `<section><div class="row"><h3>Intensity zones</h3><div>${['Time','km'].map(u=>button('unit',u,unit===u)).join('')}</div></div>
    ${entries.length?`<div class="bar">${entries.filter(z=>z.amount).map(z=>`<span title="${z.name} · ${z.value}" style="background:${z.color};flex:${z.amount}"></span>`).join('')}</div>
    <div class="grid zones">${entries.map(z=>`<div><span class="swatch" style="background:${z.color}"></span><b>${z.name}</b> <small>${fixed(z.pct,1,'%')}</small><big>${z.value}</big></div>`).join('')}</div>`:empty('No zone data for this week.')}
    ${w.unallocated_m||w.overcount_m||w.zoned_runs<w.activities||w.missing_distances?`<p class="rust">${w.zoned_runs} of ${w.activities} runs zoned · ${fixed(w.unallocated_m,1)} m unallocated · ${fixed(w.overcount_m,1)} m overcount · ${w.missing_distances} distances missing</p>`:''}</section>`;
}
let recentHealth=[];
function statusTrend(values){
  const valid=values.filter(Number.isFinite);
  if(!valid.length)return '';
  const low=Math.min(...valid), high=Math.max(...valid);
  const points=values.map((v,i)=>Number.isFinite(v)
    ? [6+i*14,high===low?22:36-28*(v-low)/(high-low)] : null);
  const path=points.map((p,i)=>p?(points[i-1]?'L':'M')+p:'').join(' ');
  return `<svg viewBox="0 0 110 44" aria-hidden="true">
    <path d="${path}" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>
    ${points.map((p,i)=>p?`<circle cx="${p[0]}" cy="${p[1]}" r="${i===7?4:2.3}" fill="currentColor">
      <title>${values[i]}</title></circle>`:'').join('')}
  </svg>`;
}
function todayStatus(){
  const byDay=new Map(recentHealth.map(row=>[row.day,row]));
  const days=Array.from({length:8},(_,i)=>byDay.get(iso(Date.parse(end)-(7-i)*day)));
  const metrics=[
    ['resting_hr','Resting HR','bpm','pulse'],
    ['hrv_ms','Overnight HRV','ms','variability'],
    ['sleep_score','Sleep score','/ 100','sleep']
  ];
  return `<section class="today">
    <div class="row"><h3>Today’s status</h3><small>${date(end,true)} · Garmin</small></div>
    <div class="readings">${metrics.map(([key,label,unit,style])=>{
      const values=days.map(row=>row?.[key]);
      const current=values.at(-1);
      const prior=values.slice(0,-1).filter(Number.isFinite);
      const average=prior.length?prior.reduce((a,b)=>a+b,0)/prior.length:null;
      return `<div class="reading ${style}">
        <div><b>${label}</b>
          <div class="measurement">${fixed(current)} <small>${current==null?'Pending':unit}</small></div>
          <small>Prior 7-day avg · ${fixed(average,1)}</small>
        </div>${statusTrend(values)}
      </div>`;
    }).join('')}</div>
  </section>`;
}

let years=[];
const annualTime=seconds=>seconds==null?'—':Math.round(seconds/3600);
function annualComparison(){
  if(!years.length)return '';
  const annualZones=Object.keys(zoneColors).filter(zone=>zone!=='Unknown');
  return `<section class="annual">
    <div class="row"><h3>Year by year</h3><small>All imported runs · Time in hours</small></div>
    <div class="detail"><table aria-label="Annual running totals">
     <thead><tr><th>Year</th><th>Distance (km)</th><th>Running time</th>
      ${annualZones.map(zone=>`<th><span class="swatch" style="background:${zoneColors[zone]}"></span>${zone}</th>`).join('')}
     </tr></thead>
     <tbody>${years.map(y=>`<tr>
      <th scope="row">${y.year} <small>${date(y.first)} – ${date(y.last)}</small></th>
      <td class="sea">${y.distance_m==null?'—':Math.round(y.distance_m/1000)}</td>
      <td class="sea">${annualTime(y.timer_s)}</td>
      ${annualZones.map(zone=>`<td>${annualTime(y.zones[zone])}</td>`).join('')}
     </tr>`).join('')}</tbody>
    </table></div>
  </section>`;
}
function training(){
  const w=data[index];
  return `<div id="week-info"><h2>Training</h2>${todayStatus()}${annualComparison()}<div class="row weekly-heading"><h3>Training week</h3><select id="week" aria-label="Training week">${data.map((p,i)=>
    `<option value="${i}" ${i===index?'selected':''}>${span(p)}${p.partial?' · Partial':''}${p.activities?'':' · No runs'}</option>`).reverse().join('')}</select></div>
    <small>Monday–Sunday · ${w.activities} imported run${w.activities===1?'':'s'} · Includes warm-up, recoveries and cooldown</small>
    <section class="grid stats">${metrics.slice(0,6).map(([k,title],m)=>`<div class="stat"><small>${m>1?'Avg ':''}${title}</small>
      <big class="${m<2?'sea':''}">${format(m,reading(w,m))}</big>${m>1?`<small>${plural(validCount(w,m),'valid day')}</small>`:''}</div>`).join('')}</section>
    ${zones(w)}</div>${history([0,1])}`;
}
function table(head,rows){
  return `<div class="detail"><table><thead><tr>${head.map(h=>'<th>'+h+'</th>').join('')}</tr></thead><tbody>
    ${rows.map(row=>'<tr>'+row.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;
}
function raceMinutes(seconds){
  if(seconds==null)return '—';
  const t=Math.round(seconds);
  return Math.floor(t/60)+':'+String(t%60).padStart(2,'0');
}
function raceProfile(race){
  const points=race.profile;
  if(!points?.length)return '';
  const metres=points.at(-1)[0],km=metres/1000;
  if(!metres)return '';
  const heights=points.map(p=>p[1]).filter(Number.isFinite);
  const min=Math.min(...heights),max=Math.max(...heights);
  const step=[1,2,5,10,20,25,50,100,200,500].find(n=>n*4>=max-min)||Math.ceil((max-min)/4);
  const low=Math.floor(min/step)*step;
  const high=Math.max(low+step,Math.ceil(max/step)*step);
  const x=d=>100*d/metres, y=h=>8+116*(high-h)/(high-low);
  const ticks=Array.from({length:(high-low)/step+1},(_,i)=>low+i*step);
  let line='',area='',start=null,end;
  function closeArea(){
    if(start!=null)area+='L'+end+' 124H'+start+'Z';
    start=null;
  }
  for(const [d,h] of points){
    if(h==null){closeArea();continue;}
    end=x(d).toFixed(5);
    const part=(start==null?'M':'L')+end+' '+y(h).toFixed(2);
    line+=part;
    area+=part;
    if(start==null)start=end;
  }
  closeArea();
  const marks=Array.from({length:Math.floor(km)+1},(_,k)=>{
    const pos=x(k*1000)+'%';
    return `<g class="km-mark ${k%5===0?'major':'minor'}">
      <line x1="${pos}" x2="${pos}" y1="8" y2="124"/>
      <text x="${pos}" y="142" text-anchor="middle">${k}</text></g>`;
  }).join('');
  return `<div class="race-profile ${km>25?'long':km>12?'medium':''}">
    <div class="row"><b>Elevation profile <small>(m)</small></b><small>${km.toFixed(2)} km · Watch altitude</small></div>
    <div class="canvas"><svg class="trace" height="152" role="img" aria-label="Elevation from ${min} to ${max} metres over ${km.toFixed(2)} kilometres">
      ${comparisonGrid(ticks,y,String)}
      <svg height="124" viewBox="0 0 100 124" preserveAspectRatio="none">
        <path d="${area}" fill="var(--sea)" opacity=".14"/>
        <path d="${line}" fill="none" stroke="var(--sea)" stroke-width="1.8" vector-effect="non-scaling-stroke"/>
      </svg>
      ${marks}<text x="100%" dx="14" y="142">km</text>
    </svg></div></div>`;
}
function splitDetails(r,showBlocks=['10K','half','marathon'].includes(r.category)){
  if(!r.splits.length)return raceProfile(r)+empty('No kilometre splits available.');
  return `${raceProfile(r)}
        <small>${r.elevation_source==='estimated'?'Estimated from watch altitude and scaled to Garmin totals':r.elevation_source==='laps'?'Elevation from Garmin laps':'Elevation unavailable'}</small>
        ${raceTable(r,showBlocks)}`;
}
function raceTable(race,showBlocks){
  const headers=['Km','Split (min:sec/km)','Elapsed (hh:mm:ss)'];
  if(showBlocks)headers.push('5 km split (min:sec)');
  headers.push('Elevation (m)','Avg HR (bpm)','Max HR (bpm)','Cadence (steps/min)');
  const rows=race.splits.map((s,i)=>{
    const km=s.distance_m<999.99?fixed(s.distance_m,1,' m'):s.split_number;
    const pace=s.distance_m>0 && s.split_s!=null?s.split_s*1000/s.distance_m:null;
    const row=[km,raceMinutes(pace),clock(s.cumulative_s)];
    if(showBlocks){
      let block='';
      if(s.split_number%5===0 && s.distance_m>=999.99){
        const start=i===4?0:race.splits[i-5]?.cumulative_s;
        if(start!=null && s.cumulative_s!=null)block=raceMinutes(s.cumulative_s-start);
      }
      row.push(block);
    }
    return row.concat(elevation(s),fixed(s.mean_hr),fixed(s.max_hr),fixed(s.mean_cadence_spm));
  });
  return table(headers,rows);
}
function elevation(split){
  if(split.ascent_m==null || split.descent_m==null)return '—';
  const metres=Math.round(split.ascent_m-split.descent_m);
  return (metres>0?'+':'')+metres;
}
const raceCategories=Object.entries({'5K':'5K','10K':'10K',half:'Half marathon',marathon:'Marathon'});
let officialOnly=false,personalBests={};
function bestCards(){
  return `<div class="pb-heading"><b>All-time PBs</b> <small>· Official results only</small></div>
    <div class="grid personal-bests">${raceCategories.map(([key,label])=>{
      const best=personalBests[key];
      return `<div class="pb"><b>${label}</b>
        <big class="sea">${best?clock(best.seconds):'—'}</big>
        ${best?`<small>${date(best.day,true)}${best.distance_m?' · '+clock(best.seconds*1000/best.distance_m)+'/km':''}</small>
          <div title="${esc(best.name)}">${esc(best.name)}</div>`:'<small>No official result</small>'}
      </div>`;
    }).join('')}</div>`;
}
function longRunDrift({drift_samples:samples=[],drift_sections:sections=[],profile=[],distance_m}){
  const length=profile.at(-1)?.[0]??distance_m;
  if(!(length>2000))return null;
  const step=(length-2000)/3;
  const bounds=[2000,2000+step,2000+2*step,length];
  const points=[];
  let previous;
  for(const [distance,time,hr] of samples){
    if(!Number.isFinite(distance)||!Number.isFinite(time))continue;
    const current=[distance,time,hr];
    if(previous){
      const [from,start,bpm]=previous,dt=time-start,span=distance-from;
      if(dt>0&&dt<=10&&span>0&&span/dt<=12&&hr>0&&bpm>0){
        const pace=1000*dt/span;
        points.push([(from+distance)/2,(bpm+hr)/2,pace,span/2]);
      }else if(points.length&&points.at(-1)!==null)points.push(null);
    }
    previous=current;
  }
  if(!points.length)return null;
  return {length,bounds,points,drift:sections.slice(1).map(s=>s.drift),averages:sections};
}

const driftPercent=new Intl.NumberFormat('en',{style:'percent',signDisplay:'exceptZero',
  minimumFractionDigits:1,maximumFractionDigits:1});
function driftChart(drift){
  if(!drift)return '';
  const {length,bounds,points,averages}=drift;
  const x=d=>100*d/length;
  const bands=bounds.slice(0,-1).map((d,i)=>
    `<rect x="${x(d)}" width="${x(bounds[i+1])-x(d)}" y="8" height="116"
      fill="${['var(--sea)','var(--rust)','var(--sea)'][i]}" opacity="${i===2?.2:.1}"/>`).join('');
  const charts=[['Heart rate (bpm)',1,8,46,'var(--rust)'],['Pace (min/km)',2,82,124,'var(--sea)']];
  const paths=charts.map(([,index,top,bottom,color])=>{
    let low=Infinity,high=-Infinity;
    for(const point of points){
      if(point){low=Math.min(low,point[index]);high=Math.max(high,point[index]);}
    }
    const y=v=>bottom-4-(bottom-top-20)*(v-low)/Math.max(1,high-low);
    let path='',move=true;
    for(const point of points){
      if(!point){move=true;continue;}
      path+=(move?'M':'L')+x(point[0]).toFixed(4)+' '+y(point[index]).toFixed(2);
      move=false;
    }
    return `<path d="${path}" fill="none" stroke="${color}" stroke-width="1.5" vector-effect="non-scaling-stroke"/>`;
  }).join('');
  const labels=bounds.slice(0,-1).map((_,i)=>{
    const average=averages[i];
    const centre=x((bounds[i]+bounds[i+1])/2)+'%';
    const value=drift.drift[i-1];
    const heading=i===0?'Reference':value==null?'Drift —':driftPercent.format(value)+' drift';
    const pace=average?.pace!=null?raceMinutes(average.pace)+'/km':'— /km';
    const hr=fixed(average?.hr,0,' bpm');
    return `<text text-anchor="middle" pointer-events="none">
      <tspan x="${centre}" y="55" font-weight="700">${heading}</tspan>
      <tspan x="${centre}" y="68">${pace}</tspan>
      <tspan x="${centre}" y="81">${hr}</tspan>
    </text>`;
  }).join('');
  return `<div class="race-profile drift-profile">
    <div class="row"><b>Pace and heart rate</b><small>Drift relative to the first third after the 2 km warm-up</small></div>
    <div class="canvas"><svg class="trace" height="152" role="img" aria-label="Pace and heart rate by distance">
      <svg height="124" viewBox="0 0 100 124" preserveAspectRatio="none">${bands}${paths}</svg>
      ${labels}
      ${charts.map(([label,,,,color],i)=>`<text x="6" y="${21+74*i}" fill="${color}">${label}</text>`).join('')}
    </svg></div></div>`;
}

function longRunStats(r){
  const band=esc(r.temperature_label??'');
  const stats=[
    ['Date',date(r.day,true)],['Distance',fixed(r.distance_m/1000,2,' km')],
    ['Running time',clock(r.timer_s)],['Elapsed',clock(r.elapsed_s)],
    ['Avg pace',r.timer_s?raceMinutes(r.timer_s*1000/r.distance_m)+'/km':'—'],
    ['Avg HR',fixed(r.avg_hr,0,' bpm')],['Max HR',fixed(r.max_hr,0,' bpm')],
    ['Avg cadence',fixed(r.avg_cadence_spm,0,' spm')],
    ['Ascent',fixed(r.ascent_m,0,' m')],['Descent',fixed(r.descent_m,0,' m')],
    ['Temperature',`<span class="temperature" data-band="${band}">${band}</span>`]
  ];
  return `<div class="grid run-stats">${stats.map(([label,value])=>
    `<div><small>${label}</small><br><b>${value}</b></div>`).join('')}</div>`;
}
async function showDriftTrend(box){
  try{
    const runs=await get('/api/long-runs/drift?start='+start+'&end='+end);
    if(!box.isConnected)return;
    if(!runs.length){
      box.querySelector('.drift-trend-plot').textContent='No long runs with enough pulse and pace data in this period.';
      return;
    }
    const rail=box.querySelector('.drift-pace-rail');
    const faster=rail.querySelector('[data-trend-faster]');
    const slower=rail.querySelector('[data-trend-slower]');
    const windowLabel=box.querySelector('[data-trend-window-label]');
    const temperatureButtons=[...box.querySelectorAll('[data-trend-temperature]')];
    const unknownTemperature='Unknown';
    const temperatures=new Set();
    for(const button of temperatureButtons){
      button.disabled=false;
      if(button.dataset.trendTemperature===unknownTemperature){
        button.hidden=!runs.some(run=>run.temperature_label==null);
      }
    }
    const legend=[...box.querySelectorAll('[data-drift-series]')];
    const paces=runs.map(r=>r.pace);
    const defaultFaster=285,defaultSlower=305;
    const min=Math.floor(Math.min(defaultFaster,...paces));
    const max=Math.ceil(Math.max(defaultSlower,...paces));
    for(const handle of [faster,slower]){
      handle.min=min;
      handle.max=max;
      handle.disabled=false;
    }
    faster.value=defaultFaster;
    slower.value=defaultSlower;
    for(const button of legend)button.disabled=false;
    const plot=box.querySelector('.drift-trend-plot');
    function draw(){
      const lower=Number(faster.value),upper=Number(slower.value);
      const position=pace=>100*(pace-min)/(max-min)+'%';
      rail.style.setProperty('--faster',position(lower));
      rail.style.setProperty('--slower',position(upper));
      faster.setAttribute('aria-valuetext',raceMinutes(lower)+' min/km');
      slower.setAttribute('aria-valuetext',raceMinutes(upper)+' min/km');
      windowLabel.textContent=`${raceMinutes(lower)}–${raceMinutes(upper)} /km`;
      const selected=runs.filter(run=>run.pace>=lower&&run.pace<=upper&&
        (!temperatures.size||temperatures.has(run.temperature_label??unknownTemperature)))
        .sort((a,b)=>a.day.localeCompare(b.day));
      if(!selected.length){
        plot.textContent='No long runs match these filters.';
        return;
      }
      const ts=selected.map(r=>Date.parse(r.day));
      const first=ts[0],last=ts.at(-1);
      const x=t=>first===last?50:2+96*(t-first)/(last-first);
      const spanDays=(last-first)/day;
      const intervals=Math.min(6,spanDays);
      const dateTicks=Array.from({length:intervals+1},(_,i)=>
        first+(intervals?Math.round(i*spanDays/intervals)*day:0));
      const dateGrid=dateTicks.map(time=>{
        const position=x(time)+'%';
        return `<line x1="${position}" x2="${position}" y1="16" y2="144" stroke="currentColor" opacity=".12"/>`;
      }).join('');
      const dates=dateTicks.map((time,i)=>{
        const position=x(time)+'%';
        const endTick=i===0||i===intervals;
        const compact=intervals<=3||endTick||i===Math.round(intervals/2);
        const anchor=!intervals?'middle':i===0?'start':i===intervals?'end':'middle';
        return `<g class="drift-date-tick">
          <line x1="${position}" x2="${position}" y1="144" y2="150" stroke="currentColor" opacity=".5"/>
          <text class="${compact?'':'drift-date-extra'}" x="${position}" y="166" text-anchor="${anchor}">${date(time,endTick)}</text>
        </g>`;
      }).join('');
      const segments=[['reference','First third'],['middle','Middle third'],['final','Final third']];
      const active=new Set(legend.filter(button=>button.getAttribute('aria-pressed')==='true')
        .map(button=>button.dataset.driftSeries));
      function chart(title,unit,series,{includeZero=false,showDates=false}={}){
        const values=series.flatMap(s=>s.values);
        const lo=Math.min(...values),hi=Math.max(...values);
        const low=includeZero?Math.min(0,lo):lo;
        const high=includeZero?Math.max(0,hi):hi;
        const step=Math.max(1,Math.ceil((high-low)/4));
        const bottom=Math.floor(low/step)*step;
        const top=Math.max(bottom+step,Math.ceil(high/step)*step);
        const y=value=>16+128*(top-value)/(top-bottom);
        const grid=Array.from({length:(top-bottom)/step+1},(_,i)=>{
          const value=bottom+i*step,height=y(value);
          return `<line x1="0" x2="100%" y1="${height}" y2="${height}" stroke="currentColor" opacity="${value===0?.5:.18}"/>
            <text x="0" dx="-5" y="${height+4}" text-anchor="end">${value}${unit}</text>`;
        }).join('');
        const traces=series.filter(s=>s.visible).map(({key,label,values,format,sectionIndex})=>{
          const dots=values.map((value,i)=>
            `<circle cx="${x(ts[i])}%" cy="${y(value)}" r="5.5" stroke="transparent" stroke-width="7" pointer-events="all" data-trend-run="${i}">
               <title>${label} · ${selected[i].day} · ${raceMinutes(selected[i].section_pace[sectionIndex])}/km · ${format(value)}</title>
             </circle>`).join('');
          const line=values.slice(1).map((value,i)=>
            `<line x1="${x(ts[i])}%" y1="${y(values[i])}" x2="${x(ts[i+1])}%" y2="${y(value)}"
              stroke="currentColor" stroke-width="1.5" opacity=".65" pointer-events="none"/>`).join('');
          return `<g class="drift-series ${key}" fill="currentColor">${line}${dots}</g>`;
        }).join('');
        return `<div class="canvas"><svg height="${showDates?174:152}" role="img" aria-label="${title}" data-trend-chart>
          ${grid}${dateGrid}${traces}${showDates?dates:''}
          <line class="trend-date-cursor" y1="16" y2="144" stroke="currentColor" opacity=".55" visibility="hidden"/>
        </svg></div>`;
      }
      const driftData=segments.slice(1).map(([key,label],i)=>({
        key,label,sectionIndex:i+1,visible:active.has(key),values:selected.map(run=>100*run[key]),
        format:value=>driftPercent.format(value/100)+' drift'
      }));
      const pulseData=segments.map(([key,label],i)=>({
        key,label,sectionIndex:i,visible:active.has(key),values:selected.map(run=>run.section_hr[i]),
        format:value=>fixed(value,0,' bpm')
      }));
      plot.innerHTML='<h4>Heart rate drift</h4>'+
        chart('Long-run heart rate drift by date','%',driftData,{includeZero:true})+
        '<h4>Average heart rate (bpm)</h4>'+
        chart('Average heart rate by section and date','',pulseData,{showDates:true})+
        `<small>${plural(selected.length,'run')}</small>`;
      const cursors=plot.querySelectorAll('.trend-date-cursor');
      for(const svg of plot.querySelectorAll('[data-trend-chart]')){
        svg.onpointermove=event=>{
          const rect=svg.getBoundingClientRect();
          if(!rect.width)return;
          const point=event.target.closest('[data-trend-run]');
          const position=100*(event.clientX-rect.left)/rect.width;
          let index=point?Number(point.dataset.trendRun):0;
          if(!point){
            for(let i=1;i<ts.length;i++){
              if(Math.abs(x(ts[i])-position)<Math.abs(x(ts[index])-position))index=i;
            }
          }
          for(const cursor of cursors){
            const coordinate=x(ts[index])+'%';
            cursor.setAttribute('x1',coordinate);
            cursor.setAttribute('x2',coordinate);
            cursor.setAttribute('visibility','visible');
          }
        };
        svg.onpointerleave=()=>{
          for(const cursor of cursors)cursor.setAttribute('visibility','hidden');
        };
      }
    }
    for(const button of temperatureButtons){
      button.onclick=()=>{
        const category=button.dataset.trendTemperature;
        if(!category)temperatures.clear();
        else if(!temperatures.delete(category))temperatures.add(category);
        for(const option of temperatureButtons){
          const value=option.dataset.trendTemperature;
          option.setAttribute('aria-pressed',value?temperatures.has(value):temperatures.size===0);
        }
        draw();
      };
    }
    faster.oninput=()=>{
      faster.value=Math.min(Number(faster.value),Number(slower.value)-1);
      draw();
    };
    slower.oninput=()=>{
      slower.value=Math.max(Number(slower.value),Number(faster.value)+1);
      draw();
    };
    for(const button of legend){
      button.onclick=()=>{
        button.setAttribute('aria-pressed',button.getAttribute('aria-pressed')==='false');
        draw();
      };
    }
    draw();
  }catch{
    box.querySelector('.drift-trend-plot').textContent='Unable to load the heart rate drift trend.';
  }
}

function longRuns(){
  const months=new Map();
  for(const run of data){
    const month=run.day.slice(0,7);
    if(!months.has(month))months.set(month,[]);
    months.get(month).push(run);
  }
  main.innerHTML=`<h2>Long runs</h2>
    <section class="drift-trend">
      <h3>Trends</h3>
      <div class="drift-trend-controls">
        <div class="drift-pace-range" role="group" aria-label="Pace range">
          <div class="row"><b>Pace range</b><output data-trend-window-label></output></div>
          <div class="drift-pace-rail">
            <input type="range" data-trend-faster aria-label="Fastest pace" disabled>
            <input type="range" data-trend-slower aria-label="Slowest pace" disabled>
          </div>
        </div>
        <div class="drift-temperature" role="group" aria-label="Temperature category">
          <b>Temperature</b>
          <div class="drift-temperature-options">
            <button type="button" data-trend-temperature="" aria-pressed="true" disabled>All categories</button>
            ${['Very cool','Cool','Moderate','Warm','Very warm','Hot','Unknown'].map(label=>
              `<button type="button" class="temperature" data-band="${label}" data-trend-temperature="${label}"
                aria-pressed="false" ${label==='Unknown'?'hidden':''} disabled>${label}</button>`).join('')}
          </div>
        </div>
        <div class="drift-trend-legend" role="group" aria-label="Shared trend legend">
          <button type="button" class="drift-series reference" data-drift-series="reference" aria-pressed="true" disabled>First third</button>
          <button type="button" class="drift-series middle" data-drift-series="middle" aria-pressed="true" disabled>Middle third</button>
          <button type="button" class="drift-series final" data-drift-series="final" aria-pressed="true" disabled>Final third</button>
        </div>
      </div>
      <p><small>Whole-run average pace · Drift relative to the first third after the 2 km warm-up</small></p>
      <div class="drift-trend-plot" aria-live="polite">Loading trend…</div>
    </section>`+([...months].map(([month,runs])=>{
    const name=new Date(month+'-01').toLocaleDateString('en-GB',{month:'long',timeZone:'UTC'});
    return `<section class="long-runs"><h3>${month.slice(0,4)} - ${name}</h3>
      ${runs.map(r=>`<details class="entry race" data-run="${r.activity_id}">
        <summary><span class="run-date"><time datetime="${r.day}">${date(r.day,true)}</time>
          ${r.place?`<small>${esc(r.place)}</small>`:''}</span>
          <span><b>${esc(r.title)}</b>${r.description?`<span class="run-description">${esc(r.description)}</span>`:''}</span>
          <b class="run-distance sea">${fixed(r.distance_m/1000,2,' km')}</b>
        </summary><div></div></details>`).join('')}
    </section>`;
  }).join('')||empty('No long runs in this period.'));
  showDriftTrend(main.querySelector('.drift-trend'));
  for(const entry of main.querySelectorAll('[data-run]')){
    entry.ontoggle=async ()=>{
      if(!entry.open||entry.dataset.loaded)return;
      const body=entry.lastElementChild;
      entry.dataset.loaded='true';
      body.textContent='Loading workout…';
      try{
        const run=await get('/api/long-runs/'+entry.dataset.run);
        const drift=longRunDrift(run);
        body.innerHTML=longRunStats(run)+routeMap(run.route)+driftChart(drift)+splitDetails(run,true);
        if(run.route)linkRoute(body,run,drift);
        else if(drift)linkDistanceCharts(body,drift.length);
      }catch{
        delete entry.dataset.loaded;
        body.textContent='Unable to load workout. Close and reopen to retry.';
      }
    };
  }
}
function races(){
  return `<div class="row"><h2>Races</h2>${button('official','Official only',officialOnly)}</div>
    ${bestCards()}
    <small>Race history · Select a result for the route and kilometre splits</small>`+
    raceCategories.map(([key,label])=>{
      const results=data.filter(r=>r.category===key&&(!officialOnly||r.official_time_s!=null));
      return `<section><div class="row"><h3>${label}</h3><small>${results.length} race${results.length===1?'':'s'}</small></div>
        ${results.map(r=>`<details class="entry race" data-race="${r.activity_id}"><summary><span class="row"><span><b>${esc(r.name)}</b><br><small>${date(r.day,true)} · ${fixed(r.avg_hr)} bpm</small></span>
        <span><b class="sea">${clock(r.official_time_s??r.recorded_time_s)}</b> · ${clock(r.official_pace_s_km??(r.distance_m && r.recorded_time_s?r.recorded_time_s*1000/r.distance_m:null))}/km
        <br><small>${r.official_time_s?'Official':'Unofficial · Garmin'} · km splits</small></span></span></summary>
        ${splitDetails(r)}</details>`).join('')||'<small>No imported results in this period.</small>'}</section>`;
    }).join('');
}
function render(){
  tip.hidden=true;
  if(page==='Training'){main.innerHTML=training();fitWeeklyAxes();}
  if(comparisons[page])comparisons[page](data);
  if(page==='Long runs')longRuns();
  if(page==='Lactate')renderLactate(data);
  if(page==='Races'){
    main.innerHTML=races();
    for(const entry of main.querySelectorAll('[data-race]')){
      entry.ontoggle=async ()=>{
        if(!entry.open)return;
        entry.ontoggle=null;
        const id=entry.dataset.race;
        try{
          const {route}=await get('/api/races/'+id+'/route');
          if(!route||!entry.isConnected)return;
          const race=data.find(r=>String(r.activity_id)===id);
          entry.querySelector('summary').insertAdjacentHTML('afterend',routeMap(route));
          linkRoute(entry,{route,profile:race.profile});
        }catch{
          entry.querySelector('summary').insertAdjacentHTML('afterend','<small>Route unavailable.</small>');
        }
      };
    }
  }
  if(page==='Health')main.innerHTML='<h2>Health</h2><small>'+
    (range==='All time'?'28-day averages':range==='1Y'?'7-day averages':'Daily values')+
    ' · Available readings only</small>'+(data.length?history([2,3,4,5,6]):empty('No health readings for this period.'));
}
async function get(url){
  const response=await fetch(url);
  if(!response.ok)throw new Error('Request failed');
  return response.json();
}
async function load(){
  const ticket=++request;
  document.title='runin · '+page;
  document.querySelector('#tabs').innerHTML=tabs.map(t=>button('page',t,t===page)).join('');
  document.querySelector('.period').innerHTML=Object.keys(ranges).map(r=>button('range',r,r===range)).join('');
  main.innerHTML='Loading…';
  tip.hidden=true;
  try{
    const c=await get('/api/coverage');
    if(ticket!==request)return;
    document.querySelector('#coverage').textContent=`${plural(c.runs,'run')} · ${plural(c.days,'health day')}`+
      (c.first?` · ${date(c.first,true)} – ${date(c.last,true)}`:'');
    end=c.today;
    start=ranges[range]?rangeStart(end,ranges[range]):c.first||end;
    if(start<c.history_start)start=c.history_start;
    const recentStart=iso(Date.parse(end)-7*day);
    const [rows,bests,annual,recent]=await Promise.all([
      get('/api/'+(comparisons[page]?'workouts':page==='Lactate'?'form':page.toLowerCase().replace(' ','-'))+'?start='+start+'&end='+end),
      page==='Races'?get('/api/races/bests'):null,
      page==='Training'?get('/api/training/years'):null,
      page==='Training'?get('/api/health?start='+(recentStart<c.history_start?c.history_start:recentStart)+'&end='+end):null
    ]);
    if(ticket!==request)return;
    if(bests)personalBests=bests;
    if(annual)years=annual;
    if(recent)recentHealth=recent;
    data=page==='Health'?healthPeriods(rows):rows;
    index=Math.max(0,data.findLastIndex(w=>page==='Training'?w.activities:Object.values(w.valid_days||{}).some(Boolean)));
    render();
  }catch{
    if(ticket===request)main.innerHTML='<section>Unable to load local data. <button data-retry>Retry</button></section>';
  }
}
function pick(i){
  index=i;
  const active=document.activeElement?.matches('input[type=range]');
  render();
  if(active)main.querySelector('input').focus({preventScroll:true});
}
function chartIndex(svg,e){
  const rect=svg.getBoundingClientRect();
  return Math.max(0,Math.min(data.length-1,Math.floor((e.clientX-rect.left)/rect.width*data.length)));
}
document.addEventListener('click',e=>{
  const svg=e.target.closest('[data-trend]');
  if(svg){pick(chartIndex(svg,e));return;}
  const el=e.target.closest('button');
  if(!el)return;
  const d=el.dataset;
  if(d.page||d.range||'retry' in d){
    if(d.page)page=d.page;
    if(d.range)range=d.range;
    load();return;
  }
  if(d.official){officialOnly=!officialOnly;render();}
  if(d.unit){unit=d.unit;render();}
  if(d.surface&&page==='Lactate'){
    renderLactate(data,d.surface);
    main.querySelector('[data-surface][aria-pressed="true"]').focus();
  }else if(d.surface&&comparisons[page])comparisons[page](data,d.surface);
});
main.onchange=e=>{
  if(e.target.id==='week')pick(Number(e.target.value));
};
main.oninput=e=>{
  if((page==='Training'||page==='Health')&&e.target.type==='range'){
    const input=e.target;
    index=Number(input.value);
    // Keep the original slider mounted during drag.
    const holder=document.createElement('div');
    holder.innerHTML=page==='Training'?training():history([2,3,4,5,6]);
    for(const part of holder.querySelectorAll('#week-info,#charts')){
      main.querySelector('#'+part.id).replaceWith(part);
    }
    if(page==='Training')fitWeeklyAxes();
    input.setAttribute('aria-valuetext',span(data[index]));
  }
};
main.onpointermove=e=>{
  const fit=e.target.closest('[data-lactate-fit]');
  const marker=e.target.closest('[data-tip]');
  const svg=e.target.closest('[data-trend]');
  if(fit)showLactateFit(e,fit);
  else if(marker)tooltip(e,marker.dataset.tip);
  else if(svg){
    const w=data[chartIndex(svg,e)],m=Number(svg.dataset.trend);
    const prefix=m<2?'Week '+weekInfo(w).week+' · '+seasons[weekInfo(w).season][0]+' · ':'';
    tooltip(e,prefix+span(w)+' · '+format(m,reading(w,m)));
  }else tip.hidden=true;
};
main.onpointerleave=()=>tip.hidden=true;
main.onfocusin=e=>{
  if(e.target.dataset.tip){
    const {left,top}=e.target.getBoundingClientRect();
    tooltip({clientX:left,clientY:top},e.target.dataset.tip);
  }
};
main.onfocusout=()=>tip.hidden=true;
load();

const syncButton=document.querySelector('#sync');
const syncLabel=document.querySelector('#sync-status');
let syncTimeout,wasBusy=false;
async function checkSync(){
  clearTimeout(syncTimeout);
  try{
    const s=await get('/api/sync');
    syncButton.hidden=!s.enabled;
    syncButton.disabled=s.active;
    const last=s.last?'Last import '+new Date(s.last).toLocaleString('en-GB',{
      timeZone:s.timezone,day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'
    })+' '+s.timezone:'Partial import';
    syncLabel.textContent=' · '+last+(s.active?' · Syncing…':'')+
      (s.pending?' · '+s.pending+' pending':'')+(s.failed?' · '+s.failed+' failed':'')+
      (s.error?' · Sync needs attention':'');
    if(wasBusy&&!s.active)load();
    wasBusy=s.active;
  }catch{
    syncLabel.textContent=' · Sync status unavailable';
  }
  syncTimeout=setTimeout(checkSync,wasBusy?5000:30000);
}
syncButton.onclick=async()=>{
  clearTimeout(syncTimeout);
  syncButton.disabled=true;
  try{
    const r=await fetch('/api/sync',{method:'POST',headers:{'X-Runin-Sync':'1'}});
    if(!r.ok)throw new Error();
    wasBusy=true;
    syncLabel.textContent=' · Sync queued…';
  }catch{
    syncLabel.textContent=' · Unable to queue sync';
  }
  syncTimeout=setTimeout(checkSync,1500);
};
checkSync();
