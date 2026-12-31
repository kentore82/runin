'use strict';

let lactateSurface = 'Treadmill';

const lactateValue = value => fixed(value, 1, ' mmol/L');
const lactatePace = value => value == null ? '—' : clock(value)+'/km';
const lactateHR = value => fixed(value, 0, ' bpm');

const lactateTimelineBottom = 178;

function lactateScale(values, bottom){
  const first = Math.min(1,Math.floor(Math.min(...values)));
  const last = Math.max(4,Math.ceil(Math.max(...values)));
  const y = value => bottom-(bottom-25)*(value-first)/(last-first);
  const major = Array.from({length:last-first+1},(_,i)=>first+i);
  const half = major.slice(0,-1).map(value=>value+0.5);
  const minor = (bottom-25)/(last-first)>=25
    ? major.slice(0,-1).flatMap(value=>[0.2,0.4,0.6,0.8].map(offset=>value+offset))
    : [];
  return {y, labels:half.map(value=>`<line x1="48" x2="376" y1="${y(value)}" y2="${y(value)}" class="lactate-gridline lactate-y-half"/>`).join('')+
    major.map(value=>`<line x1="48" x2="376" y1="${y(value)}" y2="${y(value)}" class="lactate-gridline"/>
    <text x="40" y="${y(value)+4}" text-anchor="end">${value}</text>`).join('')+
    minor.map(value=>`<line x1="44" x2="48" y1="${y(value)}" y2="${y(value)}" class="lactate-gridline lactate-y-minor"/>`).join('')};
}

function lactateTrendCurve(points, scaleX, y, color, metric){
  let start = Infinity, end = -Infinity;
  let count = 0, meanX = 0, meanLog = 0, covariance = 0, variance = 0;
  for(const {x,lactate} of points){
    if(lactate<=0)continue;
    start = Math.min(start,x);
    end = Math.max(end,x);
    count++;
    const log = Math.log(lactate), dx = x-meanX;
    meanX+=dx/count;
    meanLog+=(log-meanLog)/count;
    covariance+=dx*(log-meanLog);
    variance+=dx*(x-meanX);
  }
  if(!variance)return '';
  const slope = covariance/variance;
  const nodes = Array.from({length:33},(_,i)=>{
    const x = start+(end-start)*i/32;
    return `${i?'L':'M'}${scaleX(x)},${y(Math.exp(meanLog+slope*(x-meanX)))}`;
  });
  const shape = `d="${nodes.join(' ')}" fill="none" vector-effect="non-scaling-stroke"`;
  return `<path ${shape} stroke="${color}" class="lactate-fit-line"/>
    <path ${shape} data-lactate-fit="${metric}" data-fit-from="${scaleX(start)}" data-fit-to="${scaleX(end)}"
      data-fit-value-from="${start}" data-fit-value-to="${end}" data-fit-log-start="${meanLog+slope*(start-meanX)}" data-fit-log-end="${meanLog+slope*(end-meanX)}"/>`;
}

function showLactateFit(event, curve){
  const matrix = curve.getScreenCTM();
  if(!matrix)return;
  const x = new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse()).x;
  const from = Number(curve.dataset.fitFrom), to = Number(curve.dataset.fitTo);
  const fraction = Math.max(0,Math.min(1,(x-from)/(to-from)));
  const start = Number(curve.dataset.fitLogStart), end = Number(curve.dataset.fitLogEnd);
  const valueFrom = Number(curve.dataset.fitValueFrom), valueTo = Number(curve.dataset.fitValueTo);
  const value = valueFrom+(valueTo-valueFrom)*fraction;
  const xLabel = curve.dataset.lactateFit==='pace'?'Pace '+lactatePace(value):'Mean HR '+lactateHR(value);
  tooltip(event,xLabel+' · Estimated lactate '+lactateValue(Math.exp(start+(end-start)*fraction)));
}

function lactatePlot(rows, label, axis, xValue, formatX, color, {controls='', trendMetric}={}){
  const points = rows.filter(row=>Number.isFinite(xValue(row)));
  const visible = points.filter(point=>!point.paceBandHidden);
  const header = `<div class="lactate-chart-heading"><h3>${label}</h3><small><span class="lactate-point-count">${plural(visible.length,'reading')}</span> · Lactate (mmol/L)</small></div>`;
  if(!points.length)return `<section>${header}${empty('No paired readings for this chart.')}</section>`;

  const xValues = points.map(xValue);
  const left = Math.min(...xValues), right = Math.max(...xValues);
  const x = value => right===left?212:48+328*(value-left)/(right-left);
  const bottom = controls?lactateTimelineBottom:202;
  const {y,labels} = lactateScale(visible.map(row=>row.lactate),bottom);
  const clipId = label.toLowerCase().replaceAll(' ','-')+'-trend-clip';
  const curve = trendMetric?lactateTrendCurve(visible.map(row=>({x:xValue(row),lactate:row.lactate})),x,y,color,trendMetric):'';
  const xTicks = new Map();
  for(let i=0;i<=4;i++){
    const value = left+(right-left)*i/4;
    const label = formatX(value);
    if(!xTicks.has(label))xTicks.set(label,value);
  }
  return `<section class="lactate-chart${controls?' lactate-timeline':''}">${header}${controls}
    <svg viewBox="0 0 424 ${bottom+(axis?46:27)}" role="img" aria-label="${label}">
      ${curve?`<defs><clipPath id="${clipId}"><rect x="48" y="25" width="328" height="${bottom-25}"/></clipPath></defs>`:''}
      <g class="lactate-y-ticks">${labels}</g>
      ${Array.from(xTicks,([label,value])=>`<g class="lactate-x-tick">
        <line x1="${x(value)}" x2="${x(value)}" y1="${bottom}" y2="${bottom+6}" class="lactate-gridline"/>
        <text x="${x(value)}" y="${bottom+19}" text-anchor="middle">${label}</text>
      </g>`).join('')}
      ${axis?`<text x="212" y="${bottom+38}" text-anchor="middle">${axis}</text>`: ''}
      ${curve?`<g class="lactate-fit-lines" clip-path="url(#${clipId})">${curve}</g>`:''}
      ${points.map(row=>`<circle cx="${x(xValue(row))}" cy="${y(row.lactate)}" r="4.5" fill="${row.paceBandColor ?? color}" opacity=".8"
        data-lactate-point="${esc(row.activity+':'+row.rep)}" ${controls?`data-pace-band="${row.paceBand}" data-lactate-value="${row.lactate}" data-temperature="${esc(row.temperature_label || 'Unknown')}" ${row.paceBandHidden?'style="display:none"':''}`:''}>
        <title>${date(row.day,true)} · Rep ${row.rep} · ${lactateValue(row.lactate)} · ${lactatePace(row.pace)} · ${lactateHR(row.hr)}</title>
      </circle>`).join('')}
    </svg></section>`;
}

function lactateTimeline(rows){
  const width = 3;
  const paced = rows.filter(row=>Number.isFinite(row.pace))
    .map(row=>({...row,paceBand:Math.floor(Math.round(row.pace)/width)*width}));
  const counts = new Map();
  for(const {paceBand} of paced)counts.set(paceBand,(counts.get(paceBand) ?? 0)+1);
  const bands = [...counts.keys()].sort((a,b)=>a-b);
  const defaultBand = bands.reduce((best,band)=>counts.get(band)>counts.get(best)?band:best,bands[0]);
  const bandColors = new Map(bands.map((band,i)=>[band,colors[i%colors.length]]));
  const controls = `<div class="lactate-pace-bands" role="group" aria-label="Pace bands">
    ${bands.map(band=>`<button type="button" aria-pressed="${band===defaultBand}" data-toggle-pace-band="${band}">
      <i class="swatch" style="background:${bandColors.get(band)}"></i>
      ${clock(band)+'–'+clock(band+width-1)+'/km'}
    </button>`).join('')}
    <button type="button" data-toggle-all-pace-bands>Clear all</button>
  </div>
  <div class="lactate-pace-bands lactate-temperatures" role="group" aria-label="Temperature categories"></div>`;
  const points = paced.map(row=>({...row,paceBandColor:bandColors.get(row.paceBand),
    paceBandHidden:row.paceBand!==defaultBand}));
  return lactatePlot(points,'Lactate over time','',row=>Date.parse(row.day),
    value=>date(iso(Math.round(value/day)*day),true),'var(--sea)',{controls});
}

function enableLactatePaceBands(controls){
  const chart = controls.closest('.lactate-chart');
  const dots = [...chart.querySelectorAll('[data-pace-band]')];
  const count = chart.querySelector('.lactate-point-count');
  const buttons = [...controls.querySelectorAll('[data-toggle-pace-band]')];
  const bulk = controls.querySelector('[data-toggle-all-pace-bands]');
  const selected = new Set(buttons.filter(button=>button.getAttribute('aria-pressed')==='true')
    .map(button=>button.dataset.togglePaceBand));
  const temperatures = chart.querySelector('.lactate-temperatures');
  const hiddenTemperatures = new Set();
  let availableTemperatures = [];
  const temperatureOrder = ['Very cool','Cool','Moderate','Warm','Very warm','Hot','Unknown'];

  function updatePoints(){
    const visible = [];
    for(const dot of dots){
      const show = selected.has(dot.dataset.paceBand)&&!hiddenTemperatures.has(dot.dataset.temperature);
      dot.style.display=show?'':'none';
      if(show)visible.push(dot);
    }
    if(visible.length){
      const {y,labels} = lactateScale(visible.map(dot=>Number(dot.dataset.lactateValue)),lactateTimelineBottom);
      chart.querySelector('.lactate-y-ticks').innerHTML=labels;
      for(const dot of visible)dot.setAttribute('cy',y(Number(dot.dataset.lactateValue)));
    }
    count.textContent=plural(visible.length,'reading');
    if(!availableTemperatures.length)return;
    for(const item of temperatures.querySelectorAll('[data-lactate-temperature]')){
      item.setAttribute('aria-pressed',!hiddenTemperatures.has(item.dataset.lactateTemperature));
    }
    temperatures.querySelector('[data-toggle-all-temperatures]').textContent =
      availableTemperatures.every(label=>hiddenTemperatures.has(label))?'Show all':'Clear all';
  }

  function renderTemperatures(){
    const present = new Set(dots.filter(dot=>selected.has(dot.dataset.paceBand)).map(dot=>dot.dataset.temperature));
    availableTemperatures = temperatureOrder.filter(label=>present.has(label));
    temperatures.innerHTML = availableTemperatures.length?`<span>Temperature</span>
      ${availableTemperatures.map(label=>`<button type="button" data-lactate-temperature="${label}">
        <span class="temperature" data-band="${label}">${label}</span>
      </button>`).join('')}
      <button type="button" data-toggle-all-temperatures></button>`:'';
    updatePoints();
  }

  controls.onclick = event=>{
    const button = event.target.closest('button');
    if(!button)return;
    const band = button.dataset.togglePaceBand;
    if(button===bulk){
      if(selected.size)selected.clear();
      else for(const item of buttons)selected.add(item.dataset.togglePaceBand);
    }else if(selected.has(band))selected.delete(band);
    else selected.add(band);

    for(const item of buttons)item.setAttribute('aria-pressed',selected.has(item.dataset.togglePaceBand));
    bulk.textContent=selected.size?'Clear all':'Show all';
    renderTemperatures();
  };
  temperatures.onclick = event=>{
    const button = event.target.closest('button');
    if(!button)return;
    const label = button.dataset.lactateTemperature;
    if('toggleAllTemperatures' in button.dataset){
      const showAll = availableTemperatures.every(item=>hiddenTemperatures.has(item));
      for(const item of availableTemperatures){
        if(showAll)hiddenTemperatures.delete(item);
        else hiddenTemperatures.add(item);
      }
    }else if(hiddenTemperatures.has(label))hiddenTemperatures.delete(label);
    else hiddenTemperatures.add(label);
    updatePoints();
  };
  renderTemperatures();
}

const lactateScatterCharts = {
  pace: {title:'Lactate vs pace',axis:'Effective pace (min/km)',formatX:value=>clock(value),color:'var(--sea)',
    limitId:'lactate-max-pace',limitLabel:'Slowest pace',formatLimit:lactatePace,lactateId:'lactate-max-reading'},
  hr: {title:'Lactate vs heart rate',axis:'Mean rep HR (bpm)',formatX:value=>fixed(value),color:'var(--rust)',
    limitId:'lactate-max-hr',limitLabel:'Highest HR',formatLimit:lactateHR,lactateId:'lactate-max-hr-reading'}
};

function enableLactateScatterLimits(chart, rows, metric){
  const paired = rows.filter(row=>Number.isFinite(row[metric]));
  const {limitId,limitLabel,formatLimit,lactateId} = lactateScatterCharts[metric];
  const limits = [
    {id:limitId,label:limitLabel,step:1,value:row=>Math.round(row[metric]),format:formatLimit},
    {id:lactateId,label:'Highest lactate',step:0.1,value:row=>Math.round(row.lactate*10)/10,format:lactateValue}
  ].map(limit=>{
    const values = paired.map(limit.value);
    return {...limit,min:Math.min(...values),max:Math.max(...values)};
  }).filter(limit=>limit.min<limit.max);
  if(!limits.length)return;

  const heading = chart.querySelector('.lactate-chart-heading');
  heading.insertAdjacentHTML('afterend',`<div class="lactate-scatter-limits">${limits.map(({id,label,step,min,max,format})=>`
    <div class="lactate-pace-cutoff">
      <label for="${id}">${label}</label>
      <output for="${id}">${format(max)}</output>
      <input id="${id}" type="range" min="${min}" max="${max}" step="${step}" value="${max}" aria-valuetext="${format(max)}">
      <button type="button" disabled>Show all</button>
    </div>`).join('')}</div><div class="lactate-scatter-body"></div>`);

  const plot = chart.querySelector('.lactate-scatter-body');
  plot.append(chart.querySelector('svg'));
  const count = heading.querySelector('.lactate-point-count');
  const template = document.createElement('template');

  function updatePlot(){
    const visible = paired.filter(row=>limits.every(limit=>limit.value(row)<=Number(limit.slider.value)));
    template.innerHTML = lactateScatterPlot(visible,metric);
    plot.replaceChildren(template.content.querySelector('svg, .empty'));
    count.textContent=plural(visible.length,'reading');
  }

  for(const limit of limits){
    const slider = limit.slider = chart.querySelector('#'+limit.id);
    const controls = slider.parentElement;
    const output = controls.querySelector('output');
    const reset = controls.querySelector('button');
    slider.oninput = ()=>{
      const value = Number(slider.value);
      output.value=limit.format(value);
      slider.setAttribute('aria-valuetext',output.value);
      reset.disabled=value===limit.max;
      updatePlot();
    };
    reset.onclick = ()=>{
      slider.value=limit.max;
      slider.oninput();
      slider.focus();
    };
  }
}

function lactateScatterPlot(rows, metric){
  const {title,axis,formatX,color} = lactateScatterCharts[metric];
  return lactatePlot(rows,title,axis,row=>row[metric],formatX,color,{trendMetric:metric});
}

function linkLactateCharts(timeline, scatterPlots){
  let highlighted = [];
  function highlight(dot){
    for(const point of highlighted)point.classList.remove('lactate-highlighted');
    const key = dot?.dataset.lactatePoint;
    highlighted = key?[dot,...scatterPlots.querySelectorAll(`[data-lactate-point="${CSS.escape(key)}"]`)]:[];
    for(const point of highlighted)point.classList.add('lactate-highlighted');
  }
  timeline.onpointerover = event=>highlight(event.target.closest('[data-lactate-point]'));
  timeline.onpointerleave = ()=>highlight(null);
}

const lactateSortColumns = {
  lactate: {label:'Lactate',unit:'mmol/L',value:row=>row.lactate},
  pace: {label:'Avg pace',unit:'min/km',value:row=>row.pace ?? row.recorded_pace_s_km},
  hr: {label:'Avg HR',unit:'bpm',value:row=>row.hr}
};

function lactateSessionTitle(title){
  const separator = title?.indexOf(' - ') ?? -1;
  return (separator<0?title:title.slice(separator+3))?.trim() || 'Untitled workout';
}

function lactateTableRows(rows, grouped){
  return rows.map((row,i)=>`<tr class="${grouped&&rows[i-1]?.activity!==row.activity?'lactate-session-start':''}"
    style="--session-color:${colors[row.sessionIndex%colors.length]}">
    <td>${date(row.day,true)}${row.local_time?' · '+esc(row.local_time):''}</td>
    <td>${esc(lactateSessionTitle(row.title))}</td>
    <td>${row.rep}</td><td><b>${fixed(row.lactate,1)}</b></td>
    <td>${clock(lactateSortColumns.pace.value(row))}</td><td>${fixed(row.hr)}</td><td>${fixed(row.max_hr)}</td>
    <td class="temperature" data-band="${esc(row.temperature_label ?? '')}">${esc(row.temperature_label ?? '')}</td>
  </tr>`).join('');
}

function lactateTable(rows){
  const heading = key=>{
    const {label,unit} = lactateSortColumns[key];
    return `<th scope="col"><button type="button" data-lactate-sort="${key}">
      ${label} <span aria-hidden="true">↕</span><small class="lactate-unit">${unit}</small></button></th>`;
  };
  return `<div class="lactate-table"><table><thead><tr>
    <th scope="col">Date</th><th scope="col">Session</th><th scope="col">Rep</th>
    ${heading('lactate')}${heading('pace')}${heading('hr')}<th scope="col">Max HR<small class="lactate-unit">bpm</small></th>
    <th scope="col">Temperature</th>
    </tr></thead><tbody>${lactateTableRows(rows,true)}</tbody></table></div>`;
}

function enableLactateSort(table, rows){
  let sortKey, direction;
  const buttons = table.querySelectorAll('[data-lactate-sort]');
  const body = table.querySelector('tbody');
  for(const button of buttons){
    button.onclick = ()=>{
      const key = button.dataset.lactateSort;
      direction = key===sortKey?(direction==='ascending'?'descending':null):'ascending';
      sortKey = direction?key:null;
      const value = lactateSortColumns[key].value;
      const sorted = direction?rows.slice().sort((a,b)=>{
        const first = value(a), second = value(b);
        if(first==null)return second==null?0:1;
        if(second==null)return -1;
        return direction==='ascending'?first-second:second-first;
      }):rows;
      for(const control of buttons){
        const active = control===button&&direction;
        if(active)control.parentElement.setAttribute('aria-sort',direction);
        else control.parentElement.removeAttribute('aria-sort');
        control.querySelector('span').textContent=active?(direction==='ascending'?'↑':'↓'):'↕';
      }
      body.innerHTML=lactateTableRows(sorted,!direction);
    };
  }
}

async function showLactateDescription(session, container){
  try{
    const {description} = await get('/api/workouts/'+session.activity_id+'/laps');
    if(container.isConnected)container.textContent=description || '';
  }catch{
    if(container.isConnected)container.textContent='Workout description unavailable.';
  }
}

function renderLactate(sessions, surface=lactateSurface){
  lactateSurface = surface;
  const measured = sessions.filter(session=>session.environment===surface.toLowerCase()&&
    session.points.some(point=>Number.isFinite(point.lactate)));
  const latest = measured.at(-1);
  main.innerHTML = `<div class="row"><h2>Lactate</h2>
    <div class="switch" role="group" aria-label="Surface">
      ${['Treadmill','Outdoors'].map(value=>button('surface',value,surface===value)).join('')}
    </div></div>`;
  if(!latest){
    main.insertAdjacentHTML('beforeend',empty('No linked lactate readings for this surface in this period.'));
    return;
  }
  const rows = measured.slice().reverse().flatMap(({activity_id,day,local_time,title,incline_pct,points},sessionIndex)=>points
    .filter(point=>Number.isFinite(point.lactate))
    .map(point=>({...point,day,local_time,title,incline_pct,activity:activity_id,sessionIndex})));
  const graphRows = surface==='Treadmill'?rows.filter(row=>!(row.incline_pct>0)):rows;
  const scatterMetrics = Object.keys(lactateScatterCharts);
  main.insertAdjacentHTML('beforeend',`
    <section class="lactate-latest">
      <h3>Latest workout with lactate</h3>
      <p class="subtitle"><b>${esc(latest.title || 'Untitled workout')}</b> · ${date(latest.day,true)}</p>
      <div class="run-description"></div>
      <ul class="lactate-bubbles" aria-label="Measured reps">
        ${latest.points.filter(point=>Number.isFinite(point.lactate)).map(point=>`<li>
          <small>Rep ${point.rep}</small>
          <big>${lactateValue(point.lactate)}</big>
          <dl>
            <div><dt>Avg pace</dt><dd>${lactatePace(point.pace ?? point.recorded_pace_s_km)}</dd></div>
            <div><dt>Avg HR</dt><dd>${lactateHR(point.hr)}</dd></div>
            <div><dt>Max HR</dt><dd>${lactateHR(point.max_hr)}</dd></div>
          </dl>
        </li>`).join('')}
      </ul>
    </section>
    ${graphRows.length<rows.length?'<p class="subtitle"><small>Graphs exclude treadmill workouts with a recorded incline above 0%.</small></p>':''}
    ${lactateTimeline(graphRows)}
    <div class="lactate-pairs">
      ${scatterMetrics.map(metric=>lactateScatterPlot(graphRows,metric)).join('')}
    </div>
    <details class="lactate-readings" open><summary>View measured reps</summary>
      ${lactateTable(rows)}
    </details>`);
  const scatterPlots = main.querySelector('.lactate-pairs');
  scatterMetrics.forEach((metric,i)=>enableLactateScatterLimits(scatterPlots.children[i],graphRows,metric));
  const paceBands = main.querySelector('.lactate-pace-bands');
  if(paceBands){
    enableLactatePaceBands(paceBands);
    linkLactateCharts(main.querySelector('.lactate-timeline svg'),scatterPlots);
  }
  enableLactateSort(main.querySelector('.lactate-table'),rows);
  showLactateDescription(latest,main.querySelector('.lactate-latest .run-description'));
}
