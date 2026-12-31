'use strict';
// Synthetic calendar and local API. No Garmin exports or recorded coordinates.
const demoFetch = (()=>{
  const day=86400000, first='2025-01-01', today='2026-12-27';
  const date=i=>new Date(Date.parse(first)+i*day).toISOString().slice(0,10);
  const count=(Date.parse(today)-Date.parse(first))/day+1;
  const series=(n,f)=>Array.from({length:n},(_,i)=>f(i));
  const {sin,cos,round,PI}=Math;
  const health=series(count,i=>({
    day:date(i),resting_hr:round(47+3*sin(i*.36)+2*sin(i*2.2)),
    hrv_ms:round(63+10*cos(i*.31)+6*sin(i*1.4)),
    sleep_score:round(82+9*sin(i*.48)+5*cos(i*1.9)),
    sleep_s:round(27500+2900*sin(i*.48)+1300*cos(i*1.9)),stress:round(29+7*cos(i*.22)+4*sin(i))
  }));
  const categories=[
    ['5K',5000,'Harbour 5K'],['10K',10000,'Greenway 10K'],
    ['half',21097.5,'Lakeside Half'],['marathon',42195,'Autumn Marathon']
  ];
  const names=['Willow Park','North Quay','Stonebridge','Lake Alder'];
  const runs=[];
  for(let i=0;i<count;i++){
    const weekday=new Date(date(i)).getUTCDay(),week=Math.floor((i+2)/7);
    if(weekday===1&&week%12!==9)continue;
    const race=weekday===0&&week%8===6;
    const [category,metres,name]=categories[Math.floor(week/8)%4];
    const long=weekday===0&&!race, reps=weekday===2||weekday===4;
    const treadmill=weekday===2||weekday===5;
    const pace=race?[215,225,237,253][categories.findIndex(c=>c[0]===category)]+week%5:
      long?286+round(12*sin(i)):reps?264:295+round(10*cos(i));
    const distance_m=race?metres:long?21000+week%10*1000:reps?14000:
      round((week%12===9?22+i%4:12+5*sin(week*.42)+i%5)*1000);
    const timer_s=round(pace*distance_m/1000), place=names[week%4];
    const title=race?name:long?place+' · Sunday long run':reps?'6×6 min · '+(treadmill?'Threshold':'Park repeats'):
      treadmill?'Easy aerobic · 1% incline':place+' · Easy miles';
    const description=race?'Steady start and a strong finish.':long?'Easy first half, picking up the pace on the way back.':
      reps?'Controlled efforts with one minute of jogging between reps.':'Comfortable effort throughout.';
    const avg_hr=race?166:reps?149:long?137:128;
    const fractions=race?[.02,.07,.29,.55,.07]:reps?[.2,.18,.5,.12,0]:[.62,.33,.05,0,0];
    const zones=Object.fromEntries(fractions.map((v,j)=>['I'+(j+1),v*timer_s]));
    // Include one partially classified and one unclassified session.
    if(i===count-4||i===count-1){
      const missing=i===count-1?1:0.25;
      for(const zone of Object.keys(zones))zones[zone]*=1-missing;
      zones.Unknown=timer_s*missing;
    }
    const run={id:i+1,activity_id:i+1,processing_id:1,day:date(i),title,description,place: treadmill?null:place,
      environment:treadmill?'treadmill':'outdoors',distance_m,timer_s,elapsed_s:timer_s,pace,avg_hr,
      max_hr:avg_hr+12,avg_cadence_spm:176,feel_raw:i%3?75:100,rpe_raw:race?90:reps?70:40,
      zones,reps,race,temperature_label:treadmill?'Warm':['Cool','Moderate','Very cool','Warm'][week%4]};
    if(race)Object.assign(run,{category,name,recorded_time_s:timer_s,official_time_s:week===94?null:timer_s-3});
    runs.push(run);
  }
  runs.reverse();
  const races=runs.filter(r=>r.race);
  const bests={};
  for(const r of races){
    if(r.official_time_s&&(!bests[r.category]||bests[r.category].seconds>r.official_time_s))
      bests[r.category]={...r,seconds:r.official_time_s};
  }
  function totals(list){
    const sum=f=>list.reduce((n,r)=>n+f(r),0);
    const zones=Object.fromEntries(series(5,i=>['I'+(i+1),sum(r=>r.zones['I'+(i+1)])]));
    zones.Unknown=sum(r=>r.zones.Unknown??0);
    return {zones,distance_m:sum(r=>r.distance_m),timer_s:sum(r=>r.timer_s),activities:list.length};
  }
  const years=[2026,2025].map(year=>{
    const rows=runs.filter(r=>r.day.startsWith(year));
    return {...totals(rows),year,first:rows.at(-1).day,last:rows[0].day};
  });
  function weeks(start,end){
    const rows=[];
    for(let t=Date.parse(start);t<=Date.parse(end);){
      const last=Math.min(Date.parse(end),t+((7-new Date(t).getUTCDay())%7)*day);
      const a=new Date(t).toISOString().slice(0,10),b=new Date(last).toISOString().slice(0,10);
      const within=r=>r.day>=a&&r.day<=b;
      const sum=totals(runs.filter(within)),days=health.filter(within),averages={},valid_days={};
      for(const key of Object.keys(days[0]).slice(1)){
        averages[key]=days.reduce((n,r)=>n+r[key],0)/days.length;
        valid_days[key]=days.length;
      }
      const zones={};
      for(const [k,duration_s] of Object.entries(sum.zones)){
        const f=duration_s/(sum.timer_s||1);
        zones[k]={duration_s,distance_m:f*sum.distance_m,time_pct:f*100,distance_pct:f*100};
      }
      rows.push({...sum,start:a,end:b,zoned_runs:sum.activities,averages,valid_days,zones});
      t=last+day;
    }
    return rows;
  }
  function recording(r,kind){
    const first_rep_s=r.reps?510+r.id%6*30:null;
    const treadmill=r.environment==='treadmill',warmth=treadmill?24:{'Very cool':11,Cool:15,Moderate:18,Warm:21}[r.temperature_label];
    const pace=j=>232+r.id%9-j*2+2*sin(j+r.id);
    const points=series(r.reps?6:Math.ceil(r.distance_m/1000),j=>{
      const speed=r.reps?pace(j):r.pace+4*cos(j);
      const duration=r.reps?360:speed*Math.min(1,r.distance_m/1000-j);
      const hr=r.reps?151+j*2+r.id%4:r.avg_hr+3*sin(j);
      return {lap:j+1,duration,pace:speed,km:duration/speed,hr,max_hr:round(hr+5),cad:176+j%6,
        lactate:r.reps&&j%3===2?1.4+j*.32:null,reported:r.reps&&treadmill,
        temperature_label:r.reps&&treadmill?['Moderate','Warm','Warm','Very warm'][(r.id+j)%4]:r.temperature_label};
    });
    if(kind==='laps')return {...r,points,aligned:r.reps};
    const reported=treadmill&&r.reps?points.map((p,j)=>{
      const start=first_rep_s+j*420;
      return [start,start+360,p.pace];
    }):[];
    let hr=94;
    const samples=series(r.timer_s+1,t=>{
      const elapsed=t-first_rep_s,j=Math.floor(elapsed/420);
      const work=r.reps&&j>=0&&j<6&&elapsed%420<360;
      hr+=((work?153+j*2+r.id%4:r.reps?126:r.avg_hr)-hr)/28;
      const seconds=(work?pace(j):r.reps?(j>=0&&j<6?370:307):r.pace)+4*sin(t*.11)+3*cos(t*.031);
      return [t,round(hr+sin(t*.17)),1000/seconds,round((work?182:170)+3*cos(t*.14)),warmth+1.4*sin(t/600)];
    });
    return {...r,samples,reported,first_rep_s,duration:r.timer_s};
  }
  function details(r){
    const height=d=>round(85+14*sin(d/1350+r.id)+8*cos(d/510)+3*sin(d/126));
    const profile=series(Math.ceil(r.distance_m/50)+1,i=>{
      const d=Math.min(r.distance_m,i*50);
      return [d,height(d)];
    });
    let ascent_m=0,descent_m=0;
    const splits=series(Math.ceil(r.distance_m/1000),i=>{
      const start=i*1000,end=Math.min(start+1000,r.distance_m);
      const time=d=>round(r.timer_s*d/r.distance_m+8*sin(PI*d/r.distance_m)*sin(d/820));
      const delta=height(end)-height(start),up=Math.max(0,delta)+5,down=up-delta;
      ascent_m+=up;descent_m+=down;
      return {split_number:i+1,distance_m:end-start,cumulative_s:time(end),split_s:time(end)-time(start),
        mean_hr:r.avg_hr+round(4*sin(i)),max_hr:r.avg_hr+7+round(3*sin(i)),
        mean_cadence_spm:176+round(4*cos(i)),ascent_m:up,descent_m:down};
    });
    return {...r,splits,profile,ascent_m,descent_m,elevation_source:'laps'};
  }
  // A fictional street grid stays available even with the network disconnected.
  const tile='data:image/svg+xml,'+encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="240" height="240">
    <rect width="240" height="240" fill="#e8e9df"/>
    <path fill="#cce3cb" d="M12 10h58v51H12zM140 125h68v50h-68z"/>
    <path d="M-10 105Q60 32 120 105T250 105" fill="none" stroke="#a9d9e7" stroke-width="17"/>
    <path stroke="#fff" stroke-width="4" d="M8 0v240M75 0v240M131 0v240M213 0v240M0 8h240M0 66h240M0 120h240M0 178h240M0 213h240"/>
    <path stroke="#f4cb8c" stroke-width="6" d="M0 240L240 0"/></svg>`);
  function route(r){
    const point=d=>{
      const a=d/r.distance_m*PI*2;
      return [240-182*cos(a)+12*sin(4*a),110+75*sin(a)+10*cos(5*a+r.id),d];
    };
    return {place:r.place,paths:[series(1001,i=>point(i*r.distance_m/1000))],
      markers:series(Math.floor(r.distance_m/1000),i=>[...point((i+1)*1000).slice(0,2),i+1]),
      background:{tiles:[{key:'8/128/128',x:0,y:0}],size:240,url:tile}};
  }
  function driftPulse(r,fraction){
    const progression=12-8*(r.id/count)+5*sin(r.id/22)+.28*(286-r.pace);
    return r.avg_hr+progression*fraction;
  }
  function driftTime(r,fraction){
    return r.timer_s*fraction*(1+.06*(1-fraction));
  }
  function driftSections(r){
    const warmup=2000/r.distance_m,third=(1-warmup)/3;
    const sections=series(3,i=>{
      const from=warmup+i*third,to=from+third;
      const duration=driftTime(r,to)-driftTime(r,from);
      const midpoint=(from+to)/2;
      const weightedFraction=midpoint-.01*third**2/(1.06-.12*midpoint);
      return {pace:1000*duration/(r.distance_m*third),hr:driftPulse(r,weightedFraction)};
    });
    const [first]=sections;
    return sections.map(s=>({...s,drift:1-(first.hr*first.pace)/(s.hr*s.pace)}));
  }
  function response(url){
    const {pathname,searchParams:q}=new URL(url,'https://demo.invalid');
    const start=q.get('start'),end=q.get('end');
    const within=r=>r.day>=start&&r.day<=end;
    switch(pathname){
      case '/api/coverage':return {first,last:today,today,history_start:first,days:count,runs:runs.length};
      case '/api/sync':return {enabled:false};
      case '/api/health':return health.filter(within);
      case '/api/training':return weeks(start,end);
      case '/api/training/years':return years;
      case '/api/form':return runs.filter(r=>within(r)&&r.reps).flatMap(r=>{
        const week=Math.floor((r.id+1)/7);
        if(week%3!==0)return [];
        const family=week%4===0?'480s/60':'360s/60';
        const work_length=week%4===0?480:360;
        const points=recording(r,'laps').points.slice(0,work_length===480?4:6).map((p,j)=>({
          rep:j+1,duration_s:work_length,recorded_pace_s_km:p.pace,
          max_hr:week%13===0?null:p.max_hr,temperature_label:p.temperature_label,
          pace:week%11===0?null:p.pace+8-0.12*week+3*cos(week),
          hr:week%13===0?null:p.hr-0.04*week+2*sin(week),
          lactate:j===2||(j===5&&week%5!==0)
            ? Math.round((2.55+j*.17-.009*week+.25*sin(week*.85+r.id%4))*10)/10 : null
        }));
        const incline_pct=r.environment==='treadmill'?(week%5===0?1:0):null;
        const title='Intervals - '+(work_length===480?r.title.replace('6×6 min','4×8 min'):r.title)+
          (incline_pct>0?' · 1% incline':'');
        return [{activity_id:r.id,day:r.day,local_time:r.environment==='treadmill'?'07:15':'17:40',
          title,environment:r.environment,incline_pct,family,basis:'s',work_length,points}];
      }).reverse();
      case '/api/workouts':return runs.filter(within);
      case '/api/long-runs/drift':return runs.filter(r=>within(r)&&r.environment!=='treadmill'&&r.distance_m>18000&&!r.reps).map(r=>{
        const sections=driftSections(r);
        const [,middle,last]=sections;
        return {day:r.day,pace:r.timer_s*1000/r.distance_m,middle:middle.drift,final:last.drift,
          temperature_label:r.temperature_label,section_hr:sections.map(s=>s.hr),section_pace:sections.map(s=>s.pace)};
      });
      case '/api/long-runs':return runs.filter(r=>within(r)&&r.distance_m>18000&&!r.reps);
      case '/api/races':return races.filter(within).map(details);
      case '/api/races/bests':return bests;
    }
    const [,,view,id,kind]=pathname.split('/');
    const r=runs.find(r=>r.id===Number(id));
    if(view==='workouts'&&r)return recording(r,kind);
    if(view==='races'&&r)return {route:route(r)};
    if(view==='long-runs'&&r){
      const steps=Math.ceil(r.timer_s/5);
      const drift_samples=series(steps+1,i=>{
        const fraction=i/steps;
        return [r.distance_m*fraction,driftTime(r,fraction),driftPulse(r,fraction)];
      });
      return {...details(r),drift_samples,drift_sections:driftSections(r),route:r.place?route(r):null};
    }
    throw Error('Missing demo fixture for '+pathname);
  }
  return async url=>({ok:true,json:async()=>response(url)});
})();

// Show an example comparison on first entry, then leave selections to the visitor.
const demoVisited=new Set();
new MutationObserver(()=>{
  const main=document.querySelector('main'),title=main.querySelector('h2')?.textContent;
  if(!title)return;
  const tips={
    Training:'Select a week or move the history slider',
    Intervals:'Try the scatter plot layers or compare more workouts',
    Sessions:'Align the recordings at the first rep',
    'Long runs':'Explore pace, heart rate and elevation on the same route',
    Races:'Expand a result to explore its course and splits',
    Health:'Choose 1M, 3M or 5M for daily readings'
  };
  document.querySelector('#demo-tip').textContent=tips[title]||'';
  const search=main.querySelector('#title-search');
  if(search&&!demoVisited.has(title)){
    demoVisited.add(title);
    search.value='6x6';
    search.dispatchEvent(new Event('input'));
    for(let i=0;i<2;i++)main.querySelector('.sessions input:not(:checked)')?.click();
  }
  if(title==='Races'||title==='Long runs'){
    main.querySelectorAll('.route-map a').forEach(a=>a.replaceWith('Illustrative map'));
    if(!demoVisited.has(title)){
      demoVisited.add(title);
      const row=main.querySelector('details');
      if(row)row.open=true;
    }
  }
}).observe(document.querySelector('main'),{childList:true,subtree:true});
