'use strict';
// Plot the selected source only. Fetch further pages on demand.
const tablePlot=(()=>{
 const number=v=>{
  if(typeof v==='number')return Number.isFinite(v)?v:null;
  if(typeof v!=='string')return null;
  const s=v.trim().replace(/\u00a0/g,'').replace(',','.');
  return /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(s)&&Number.isFinite(+s)?+s:null;
 };
 function date(v){
  const s=String(v??'').trim().replace(/^(\d\d)\.(\d\d)\.(\d{4})$/,'$3-$2-$1').split('T')[0];
  return /^\d{4}-\d\d-\d\d$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s?s:null;
 }
 const index='№ записи';
 function labRow(values,category){
  const names={unit:'Ед. изм.',name:category==='water'?'Показатель':'Реагент',value:'Значение',series:'Серия',recipe_block:'Рецептура'};
  const row={};
  for(const [k,v] of Object.entries(values)){
   if(k==='value'&&values.comparator&&values.comparator!=='=')continue;
   if(k==='value'&&v&&typeof v==='object'){
    row['Концентрация от']=v.min;row['Концентрация до']=v.max;
   }else row[names[k]||fieldLabel(k)]=v;
  }
  if(values.test_time){
   const t=/^(\d+):([0-5]\d):([0-5]\d(?:[.,]\d+)?)$/.exec(values.test_time);
   if(t)row['Время испытания, мин']=+t[1]*60+(+t[2])+number(t[3])/60;
  }
  return row;
 }
 function model(rows,kind){
  const keys=[...new Set(rows.flatMap(r=>Object.keys(r)))];
  const nums=keys.filter(k=>!/^№|^строка|^номер|^id$|_id$|^лист$|^партия|^скважина/i.test(k)&&rows.some(r=>number(r[k])!==null));
  const dates=keys.filter(k=>/дат/i.test(k)&&rows.some(r=>date(r[k])));
  const label=keys.find(k=>/^(показатель|реагент|материал|наименование|название)$/i.test(k));
  const unit=keys.find(k=>/^ед\.?( изм|иниц)/i.test(k));
  const find=(arr,re)=>arr.find(k=>re.test(k));
  const x=(keys.includes('Вязкость (исх.)')&&(find(nums,/^Время испытания, мин$/)||index))||(kind==='temperature'&&find(nums,/температур/i))||dates[0]||find(nums,/^время(,| |$)|^расстояние|^глубина|^log|^шаг$/i)||label||(nums.length>1?nums[0]:index);
  const y=nums.filter(k=>k!==x);
  const target=find(y,/^давление закачки|^общая минерализация|^вязкость,|^вязкость \(исх/i)||find(y,/минерализац|вязкость|^давление|^значение|^концентрация|^подача|^проводимость/i)||y[0]||nums[0];
  return {xs:[...new Set([...dates,...nums,...(label?[label]:[]),index])],ys:nums,x:x===target?index:x,y:target,dates,label,unit};
 }
 function series(rows,m,x,y,u){
  const groups=new Map(),bar=x===m.label,dated=m.dates.includes(x);
  rows.forEach((r,i)=>{
   if(m.unit&&String(r[m.unit]||'—')!==u)return;
   const a=x===index?i+1:bar?r[x]:dated?date(r[x]):number(r[x]),b=number(r[y]);
   if(a==null||a===''||b===null)return;
   const key=bar?'':['Месторождение','Источник','Серия','Рецептура','Реагент'].filter(k=>k!==x&&k!==y&&r[k]!=null).map(k=>r[k]).join(' · ');
   if(!groups.has(key))groups.set(key,[]);
   groups.get(key).push([bar?String(a)+(r['Рецептура']?' · '+r['Рецептура']:'')+' ('+(i+1)+')':a,b,i+1]);
  });
  const title=y+(u&&u!=='—'?', '+u:'');
  const curves=Array.from(groups,([key,points])=>{
   if(dated)points.sort((a,b)=>a[0].localeCompare(b[0]));
   return {label:title+(key?' ('+key+')':''),axis:'left',mode:bar?'bar':dated||x===index?'scatter':'line',points};
  });
  if(curves.length===1&&/^Вязкость,/.test(y)&&!bar){
   for(const [prefix,reference] of [['Нижняя граница',1],['Верхняя граница',3]]){
    const k=Object.keys(rows[0]).find(k=>k.startsWith(prefix));
    if(!k)continue;
    const points=curves[0].points.map(([a,b,i])=>[a,number(rows[i-1][k]),i]);
    if(points.every(p=>p[1]!==null))curves.push({axis:'left',label:k,points,reference,mode:'dash'});
   }
   if(curves.length===3)curves[0].outside=curves[0].points.filter((p,i)=>p[1]<curves[1].points[i][1]||p[1]>curves[2].points[i][1]);
  }
  return {axes:[x,title],curves};
 }
 function display(host,rows,kind){
  if(kind==='Карта проводимости'){
   const points=rows.map((r,i)=>[...Object.values(r).slice(0,3).map(number),i+1]).filter(p=>!p.includes(null));
   if(points.length){host.replaceChildren();drawChart(host,{curves:[{mode:'heatmap',points,label:kind}]},'custom');return;}
  }
  const m=model(rows,kind);
  if(!m.y){
   const keys=[...new Set(rows.flatMap(r=>Object.keys(r)))].filter(k=>rows.some(r=>typeof r[k]==='string'&&r[k].trim()));
   if(!keys.length){host.replaceChildren(el('p','hint','Нет заполненных значений для графика.'));return;}
   const group=el('select'),label=el('label',null,'Группировать по'),area=el('div');
   for(const k of keys)group.append(new Option(k,k));
   group.value=keys.find(k=>/^(состояние|результат|причина|раздел|производитель)$/i.test(k))||keys[0];
   label.append(group);host.replaceChildren(label,area);
   group.onchange=()=>{
    const counts=new Map();
    for(const r of rows){
     const key=String(r[group.value]??'').trim()||'Без значения';
     counts.set(key,(counts.get(key)||0)+1);
    }
    const points=Array.from(counts,([k,v],i)=>[k,v,i+1]);
    area.replaceChildren(el('p','sub',points.map(([k],i)=>'№ '+(i+1)+' — '+k).join(' · ')));
    drawChart(area,{axes:[group.value,'Количество записей'],curves:[{label:'Количество записей',mode:'bar',axis:'left',points}]},'custom');
   };
   group.onchange();return;
  }
  const controls=el('div','link-form plot-fields'),area=el('div');
  host.replaceChildren(controls,area);
  function choice(name,opts,v){
   const label=el('label',null,name),s=el('select');
   for(const k of opts)s.append(new Option(k,k));
   s.value=v;label.append(s);controls.append(label);return s;
  }
  const x=choice('Ось X',m.xs,m.x),y=choice('Ось Y',m.ys,m.y);
  const units=m.unit?[...new Set(rows.map(r=>String(r[m.unit]||'—')))]:[];
  const unit=units.length?choice('Ед. изм.',units,units.find(k=>/мг\/л/i.test(k)&&rows.some(r=>r[m.unit]===k&&number(r[m.y])!==null))||String(rows.find(r=>number(r[m.y])!==null)?.[m.unit]||'—')):null;
  function show(){
   area.replaceChildren();
   const j=series(rows,m,x.value,y.value,unit?.value);
   if(!j.curves.length){area.append(el('p','hint','Нет совместных значений для выбранных осей и единицы измерения.'));return;}
   if(x.value===m.label)area.append(el('p','sub',[...new Set(j.curves.flatMap(c=>c.points.map(p=>p[0])))].map((k,i)=>'№ '+(i+1)+' — '+k).join(' · ')));
   drawChart(area,j,'custom');
  }
  x.onchange=y.onchange=show;if(unit)unit.onchange=show;show();
 }
 async function pages(first,url,host){
  const rows=[...first.rows];
  while(rows.length<first.total){
   if(!host.isConnected)return [];
   const j=await api(url(rows.length));
   if(!j.rows.length||j.total!==first.total)throw Error('Таблица изменилась. Откройте раздел повторно.');
   rows.push(...j.rows);
  }
  return rows;
 }
 function attach(wrap,load,kind){
  const bar=el('div','plot-switch'),data=el('button',null,'Данные'),chart=el('button',null,'График'),host=el('div','inline-plot');
  wrap.before(bar);bar.append(data,chart);wrap.after(host);
  let busy=false,ready=false;
  async function toggle(on){
   data.setAttribute('aria-pressed',String(!on));chart.setAttribute('aria-pressed',String(on));
   wrap.hidden=on;host.hidden=!on;
   if(!on||ready||busy)return;
   busy=true;host.replaceChildren(el('p','sub','Чтение измерений…'));
   try{const rows=await load(host);if(host.isConnected){display(host,rows,kind);ready=true;}}
   catch(e){host.replaceChildren(el('p','error',e.message));}finally{busy=false;}
  }
  data.onclick=()=>toggle(false);chart.onclick=()=>toggle(true);toggle(false);
 }
 return {attach,pages,labRow,display,model,series,number,date};
})();
function sectionTemplate(title,n){
 const category=n.category;
 let id;
 if(n.kind==='water_history')id='water-history';
 else if(n.kind==='journal')id='journal';
 else if(n.kind==='workflow_hub')id='op-water';
 else if(['workflow','workflow_leaf'].includes(n.kind))id='op-'+n.section;
 else if(['category','lab_alias'].includes(n.kind)&&category!=='pdf')
  id=['water','recipes','chem'].includes(category)?'report':category==='experiments'?null:category;
 else if(n.kind==='report')id='report';
 const groups={lab:'report',lab_reports:'report',lab_recipes:'recipes',lab_water:'all',stage:'operation',operation:'operation',operations:'operation',workflow_group:'op:'+n.id.split(':').pop()};
 const links=el('div','link-form');
 if(['sst','rcp','stability','experiments'].includes(category)){
  for(const [key,name] of [['brookfield','Brookfield'],['grace','GRACE']]){
   const file=el('a','water-download','Шаблон '+name);
   file.download='';file.href='/api/template-library/instrument/'+key+'/'+category;links.append(file);
  }
  title.classList.add('plot-heading');title.append(links);
 }
 if(!id&&!Object.hasOwn(groups,n.kind))return;
 const query=new URLSearchParams();
 if(id?.startsWith('op-')&&n.row?.well_id&&n.stage!=null){
  query.set('well',n.row.well_id);query.set('operation',n.row.id);query.set('stage',n.stage);
 }
 const a=el('a','water-download',id?'Скачать шаблон Excel':'Скачать шаблоны ZIP');
 a.download='';a.href='/api/template-library/'+(id?'file/'+encodeURIComponent(id)+'?'+query:'archive?group='+groups[n.kind]);
 title.classList.add('plot-heading');links.prepend(a);title.append(links);
}
