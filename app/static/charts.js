'use strict';
const chartKinds={water_history:'Состав воды по датам · реестр',water_season:'Сезонность по месяцам · реестр',season:'Минерализация по датам · лабораторные отчёты',mineral_hydration:'Зависимость вязкости линейного геля от минерализации воды',hydration:'Зависимость вязкости от времени гидратации',temperature:'Зависимость вязкости от температуры',sst:'Тест на чувствительность к сдвигу (SST)',stability:'Тест на стабильность жидкости ГРП',breakdown:'Время снижения вязкости до заданного значения',rcp:'Испытания RCP',injection_pump:'Нагнетательный тест · давление, расход, проппант',mini_pump:'Калибровочный тест · давление, расход, проппант',main_pump:'Основной ГРП · давление, расход, проппант',displacement:'Замещение · давление и расход',pump_volume:'Закачка · накопленные объём и масса проппанта',pump_chem:'Подача химических реагентов',pump_chem_volume:'Накопленный объём химических реагентов',pressure_falloff:'Падение давления и производная',design_volume:'Дизайн и редизайн · объём по шагам',design_concentration:'Дизайн и редизайн · концентрация по шагам',plan_fact_volume:'Программа закачки · объём план/факт',plan_fact_concentration:'Программа закачки · концентрация план/факт',redesign_fact_volume:'Редизайн/факт · объём по шагам',redesign_fact_concentration:'Редизайн/факт · концентрация по шагам',fracture_width:'Профили ширины трещины · дизайн/редизайн/факт',fracture_conductivity:'Профили проводимости · дизайн/редизайн/факт',fracture_height:'Профили высоты трещины',fracture_growth:'Развитие геометрии трещины',horner:'Определение пластового давления · метод Хорнера',pressure_correlation:'Корреляция давлений · основной ГРП',stress_profile:'Вертикальный профиль напряжений',conductivity_map:'Карта проводимости · дизайн/редизайн/факт',survey:'Инклинометрия',custom:'Произвольный график'};
const waterCharts=new Set(['water_history','water_season']);
const labCharts=new Set(['season','mineral_hydration','hydration','temperature','sst','stability','breakdown','rcp','custom']);

const postJSON=(url,body)=>api(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
// A single confirmation style for all deletion entry points. The server verifies the preview token.
let deleteDialogBusy=false;
function confirmDeletion(title,description,groups=[],action=null){
 const d=$('deletemodal'),ok=$('deletedo'),cancel=$('deletecancel'),error=$('deleteerror');
 if(d.open)return Promise.resolve(false);
 $('deletetitle').textContent=title;$('deletedescription').textContent=description;
 const list=$('deletegroups');list.replaceChildren();list.hidden=!groups.length;
 for(const g of groups){const row=el('div','delete-group');row.append(el('span',null,g.label),el('strong',null,g.count));list.append(row);}
 error.hidden=true;error.textContent='';ok.disabled=cancel.disabled=false;
 return new Promise(resolve=>{let success=false;const close=()=>{d.removeEventListener('close',close);resolve(success);};d.addEventListener('close',close);
 cancel.onclick=()=>{if(!deleteDialogBusy)d.close();};
 ok.onclick=async()=>{if(deleteDialogBusy)return;deleteDialogBusy=true;ok.disabled=cancel.disabled=true;
 try{const result=action?await action():null;success=result||true;d.close();}catch(e){error.textContent=e.message;error.hidden=false;}finally{deleteDialogBusy=false;cancel.disabled=false;}
 };d.showModal();cancel.focus();});
}
$('deletemodal').addEventListener('cancel',e=>{if(deleteDialogBusy)e.preventDefault();});
async function deleteRecordUI(kind,id){
 const url='/api/maintenance/delete-plan/'+encodeURIComponent(kind)+'/'+id,plan=await api(url);
 const message=['upload','stage_file','water_registry_file'].includes(kind)?'Удалить «'+plan.name+'» и данные этой загрузки? Другие загрузки и объекты не будут удалены.':kind==='operation'?'Удалить «'+plan.name+'»? Связанные отчёты не будут удалены.':'Удалить «'+plan.name+'» и все связанные с объектом данные?';
 return confirmDeletion('Подтверждение удаления',message,[],()=>postJSON(url,{confirmation:'УДАЛИТЬ',token:plan.token}));
}
async function deleteJobUI(id){try{const done=await deleteRecordUI('upload',id);if(!done)return;await load();await openMaintenance();toast(done.warning||'Запись удалена.');}catch(e){toast(e.message);}}
async function deleteObjectUI(n){try{const done=await deleteRecordUI(n.kind,n.row.id);if(!done)return;await load();select(n.parent||'root');toast(done.warning||'Объект удалён.');}catch(e){toast(e.message);}}
$('charts').onclick=()=>{const r=ancestors(selected).find(n=>n.kind==='report');openCharts('stability',r?.row.id);};
function openCharts(initial='stability',reportId=null){
 const token=++requestToken,p=$('content');p.replaceChildren(el('h2',null,'Графики'));$('crumb').textContent='База данных ГРП / Графики';$('selection').textContent='Графики';
 const controls=el('section','panel chart-controls'),grid=el('div','chart-grid'),result=el('section','panel chart-result');result.hidden=true;let request=0,items=[];
 function dropdown(values,defaultValue){const select=el('select');for(const [v,l] of values)select.append(new Option(l,v));select.value=defaultValue??values[0]?.[0];return select;}
 function lab(label,control){control.setAttribute('aria-label',label);const l=el('label');l.append(el('span',null,label),control);return l;}
 const kind=dropdown(Object.entries(chartKinds),initial),field=dropdown([['','Все месторождения'],...data.objects.field.map(r=>[r.id,ancestors('field:'+r.id).slice(1).map(n=>n.label).join(' / ')])]),well=dropdown([['','Все скважины']]),operation=dropdown([['','Все операции']]),report=dropdown([['','Все отчёты']]),stage=dropdown([['','Все стадии']]);
 const from=el('input'),to=el('input'),oldFrom=el('input'),oldTo=el('input'),compare=el('input');from.type=to.type=oldFrom.type=oldTo.type='date';compare.type='checkbox';
 const dateGrid=el('div','chart-date-grid'),compareLabel=el('label','chart-compare-toggle'),oldGrid=el('div','chart-date-grid');compareLabel.append(compare,el('span',null,'Сравнить с другим периодом'));oldGrid.append(lab('Сравнение · дата с',oldFrom),lab('Сравнение · дата по',oldTo));oldGrid.hidden=true;
 dateGrid.append(lab('Дата с',from),lab('Дата по',to),compareLabel);
 const waterParameter=dropdown(waterHeaders.slice(5,14).map(v=>[v,v]),waterHeaders[8]);
 const context=ancestors(selected),selectedWell=context.find(n=>n.kind==='well'),selectedOperation=context.find(n=>n.kind==='operation');
 if(selectedWell)field.value=selectedWell.row.field_id;
 if(reportId){const f=ancestors('report:'+reportId).find(n=>n.kind==='field');field.value=f?.row.id??'';}
 function replaceOptions(control,label,options,preferred=control.value){control.replaceChildren(new Option(label,''),...options.map(([id,text])=>new Option(text,id)));control.value=[...control.options].some(o=>o.value===String(preferred))?String(preferred):'';}
 function filterWells(preferred=well.value){replaceOptions(well,'Все скважины',data.objects.well.filter(w=>!field.value||String(w.field_id)===field.value).map(w=>[w.id,displayLabel('well',w)]),preferred);if(!well.value&&well.options.length===2)well.selectedIndex=1;}
 function filterOperations(preferred=operation.value){const wells=new Set(data.objects.well.filter(w=>(!field.value||String(w.field_id)===field.value)&&(!well.value||String(w.id)===well.value)).map(w=>w.id));replaceOptions(operation,'Все операции',data.objects.operation.filter(o=>wells.has(o.well_id)).map(o=>[o.id,displayLabel('operation',o)]),preferred);
  replaceOptions(stage,'Все стадии',[...new Set((data.objects.stages||[]).filter(s=>!operation.value||String(s.operation_id)===operation.value).map(s=>s.number))].sort((a,b)=>a-b).map(n=>[n,n?'Стадия № '+n:'Общие документы']));}
 function filterReports(preferred=report.value){
  const reports=data.objects.report.filter(r=>(!field.value||String(ancestors('report:'+r.id).find(n=>n.kind==='field')?.row.id)===field.value)&&(!well.value||String(r.well_id)===well.value)&&(!operation.value||String(r.operation_id)===operation.value));
  const title=r=>displayLabel('report',r);
  replaceOptions(report,'Все отчёты · сравнение по датам',reports.sort((a,b)=>String(b.report_date).localeCompare(String(a.report_date))).map(r=>[r.id,title(r)]),preferred);
 }
 filterWells(selectedWell?.row.id??'');filterOperations(selectedOperation?.row.id??'');filterReports(reportId??'');
 const x=dropdown([['elapsed_min','Время, мин']]),y=dropdown([['viscosity_mpas','Вязкость, сП']]),customMode=dropdown([['scatter','Точки'],['line','Линия']]);
 const preset=dropdown([['600','600 сП'],['400','400 сП'],['200','200 сП'],['100','100 сП'],['custom','Другой порог']],'100'),breakSource=dropdown([['measurements','Расчёт по измерениям'],['journal','Зарегистрировано в журнале']],'journal');
 const threshold=el('input'),hold=el('input'),shear=el('input');for(const v of [threshold,hold,shear]){v.type='number';v.min='0';v.step='any';v.placeholder='Указать';}hold.min='0.001';
 const customBox=el('div','chart-grid'),breakBox=el('div','chart-grid');
 customBox.append(lab('Ось X',x),lab('Ось Y',y),lab('Тип графика',customMode));
 const customThreshold=lab('Другой порог, сП',threshold),holdBox=lab('Удержание ниже порога, мин',hold),shearBox=lab('Скорость сдвига, с⁻¹ (±1)',shear);
 breakBox.append(lab('Источник времени распада',breakSource),lab('Порог вязкости',preset),customThreshold,holdBox,shearBox);
 const reportBox=lab('Отчёт',report),stageBox=lab('Стадия',stage),waterBox=lab('Показатель воды',waterParameter),operationBox=lab('Операция',operation);
 const groups=[
  ['Исследования воды','water_history water_season season'],
  ['Лабораторные испытания','stability sst hydration temperature rcp'],
  ['Анализ испытаний','mineral_hydration breakdown'],
  ['Проектирование','design_volume design_concentration survey'],
  ['Диагностические операции','displacement injection_pump mini_pump pressure_falloff horner'],
  ['Закачка и реагенты','main_pump pump_volume pump_chem pump_chem_volume pressure_correlation'],
  ['Геометрия трещины','fracture_width fracture_conductivity fracture_height fracture_growth conductivity_map stress_profile'],
  ['План и факт','plan_fact_volume plan_fact_concentration redesign_fact_volume redesign_fact_concentration'],
  ['Другие графики','custom']
 ].map(([label,keys])=>[label,keys.split(' ')]);
 const group=dropdown(groups.map(([label])=>[label,label]),groups.find(([,keys])=>keys.includes(initial))?.[0]);
 function populate(preferred){
  const keys=groups.find(([label])=>label===group.value)[1];
  kind.replaceChildren(...keys.map(k=>new Option(chartKinds[k],k)));
  kind.value=keys.includes(preferred)?preferred:keys[0];
 }
 populate(initial);
 group.onchange=()=>{populate();kind.onchange();};
 function toggle(text){
  const box=el('input'),label=el('label','chart-check');box.type='checkbox';label.append(box,el('span',null,text));return [box,label];
 }
 const [limits,limitBox]=toggle('Показать допустимые отклонения');
 const [units,unitBox]=toggle('Brookfield · подтверждаю сП, °C, с⁻¹ и время ЧЧ:ММ:СС или интервал ММ:СС');
 const fact=dropdown([['','Выберите измерения']]),factBox=lab('Фактическая серия',fact);
 const ref=dropdown([['','Выберите эталон']]),method=dropdown([['columns','Границы из Excel'],['absolute','Допуск ± сП'],['percent','Допуск ± %']]);
 const width=el('input'),minute=el('input');
 for(const input of [minute,width]){input.type='number';input.min='0';input.step='any';}
 minute.value='20';
 const timeBox=lab('Время гидратации, мин',minute),refBox=lab('Эталонная серия',ref),methodBox=lab('Границы',method),widthBox=lab('Величина допуска',width);
 grid.append(lab('Группа графиков',group),lab('График',kind),lab('Месторождение',field),lab('Скважина',well),operationBox,reportBox,stageBox,waterBox);
 const go=el('button','primary','Построить'),nav=el('div','link-form');nav.append(go);grid.append(timeBox,limitBox,refBox,factBox,methodBox,widthBox,unitBox);controls.append(grid,dateGrid,oldGrid,customBox,breakBox,nav);p.append(controls,result);
 function relevant(d){const k=kind.value;if(k==='custom')return true;if(k==='hydration')return d.target==='hydration_curve'||(d.purpose==='hydration'&&['grace_detail','brookfield','normalized_measurement'].includes(d.target));if(k==='mineral_hydration')return d.target==='hydration_curve';if(k==='temperature')return d.target==='temperature_curve';if(['stability','breakdown'].includes(k))return ['stability','recipe','recipe_1_0','recipe_2_2','combined'].includes(d.purpose)&&['grace_detail','brookfield','normalized_measurement'].includes(d.target);if(['sst','rcp'].includes(k))return d.purpose===k&&['grace_detail','brookfield','normalized_measurement'].includes(d.target);return false;}
 function visibility(){
  timeBox.hidden=kind.value!=='mineral_hydration';
  limitBox.hidden=!['hydration','temperature'].includes(kind.value);
  factBox.hidden=refBox.hidden=methodBox.hidden=limitBox.hidden||!limits.checked;
  widthBox.hidden=refBox.hidden||method.value==='columns';
  unitBox.hidden=!items.some(d=>d.target==='brookfield'&&relevant(d))||(kind.value==='breakdown'&&breakSource.value==='journal');
  const isWater=waterCharts.has(kind.value),isLab=labCharts.has(kind.value);reportBox.hidden=!isLab;stageBox.hidden=isLab||isWater;waterBox.hidden=!isWater;operationBox.hidden=isWater;
  customBox.hidden=kind.value!=='custom';breakBox.hidden=kind.value!=='breakdown';
  const journal=kind.value==='breakdown'&&breakSource.value==='journal';preset.options[4].disabled=journal;if(journal&&preset.value==='custom')preset.value='100';
  customThreshold.hidden=preset.value!=='custom'||journal;holdBox.hidden=shearBox.hidden=journal;
 }
 function clearResult(){result.replaceChildren();result.hidden=true;}
 let loading=false,building=false,catalogReady=false;
 function updateControls(){go.disabled=loading||building||!catalogReady;}
 kind.onchange=()=>{visibility();refreshCatalog();};
 for(const c of [units,minute,limits,ref,fact,method,width,breakSource,preset,x,y,customMode,threshold,hold,shear])c.onchange=()=>{visibility();if(building){request++;building=false;updateControls();}clearResult();};
 visibility();
 const scope=()=>({field_id:field.value?Number(field.value):null,well_id:well.value?Number(well.value):null,operation_id:!operationBox.hidden&&operation.value?Number(operation.value):null,report_id:!reportBox.hidden&&report.value?Number(report.value):null,date_from:from.value||null,date_to:to.value||null});
 async function refreshCatalog(){
  const seq=++request;loading=true;building=false;catalogReady=false;items=[];units.checked=false;visibility();updateControls();clearResult();
  try{
   if(!labCharts.has(kind.value)){catalogReady=true;return;}
   const q=new URLSearchParams(Object.entries(scope()).filter(([k,v])=>v!==null));
   const j=await api('/api/charts/catalog?'+q);if(token!==requestToken||seq!==request)return;items=j.catalog||[];catalogReady=true;
   replaceOptions(fact,'Выберите измерения',items.filter(relevant).map(d=>[d.id,d.label]));
   replaceOptions(ref,'Выберите эталон',items.filter(d=>d.target===kind.value+'_curve').map(d=>[d.id,d.label]));
   visibility();
   for(const axis of [x,y]){const old=axis.value;axis.replaceChildren(...Object.entries(j.fields||{}).map(([v,l])=>new Option(l,v)));if([...axis.options].some(o=>o.value===old))axis.value=old;}
  }catch(e){if(token===requestToken&&seq===request){result.hidden=false;result.replaceChildren(el('p','error',e.message));}}
  finally{if(seq===request){loading=false;updateControls();}}
 }
 field.onchange=()=>{filterWells('');filterOperations('');filterReports('');refreshCatalog();};well.onchange=()=>{filterOperations('');filterReports('');refreshCatalog();};operation.onchange=()=>{filterOperations(operation.value);filterReports('');refreshCatalog();};report.onchange=from.onchange=to.onchange=stage.onchange=waterParameter.onchange=refreshCatalog;compare.onchange=()=>{oldGrid.hidden=!compare.checked;clearResult();};oldFrom.onchange=oldTo.onchange=clearResult;
 function visibleNote(note){return !/^Отчёт ID \d+: в истории импорта есть расхождения/.test(note)&&note!=='Эталон не выбран. Оценка допуска отключена.';}
 go.onclick=async()=>{
  const seq=++request;building=true;updateControls();result.hidden=false;result.replaceChildren(el('p','sub','Построение по данным PostgreSQL…'));
  try{
   const val=i=>i.value===''?null:Number(i.value),selected=items.filter(relevant).map(d=>d.id);
   const useLimits=!refBox.hidden;
   if(useLimits&&!ref.value)throw Error('Выберите отдельную эталонную серию.');
   if(useLimits&&(!fact.value||fact.value===ref.value))throw Error('Выберите фактическую серию, отличную от эталона.');
   if(useLimits&&compare.checked)throw Error('Для проверки допуска выберите основной период и отключите сравнение периодов.');
   if(!widthBox.hidden&&!(val(width)>0))throw Error('Укажите положительный допуск.');
   if(!timeBox.hidden&&(minute.value===''||!minute.validity.valid))throw Error('Укажите время гидратации в минутах.');
   const payload={...scope(),hydration_min:timeBox.hidden?20:val(minute),reference_id:useLimits?ref.value:null,tolerance_mode:method.value,tolerance:widthBox.hidden?null:val(width),kind:kind.value,stage:!stageBox.hidden&&stage.value!==''?Number(stage.value):null,water_parameter:!waterBox.hidden?waterParameter.value:null,selected:useLimits?[fact.value]:selected,confirmed_brookfield:!unitBox.hidden&&units.checked,custom_mode:customMode.value,
    threshold:preset.value==='custom'?val(threshold):Number(preset.value),breakdown_source:breakSource.value,hold:holdBox.hidden?null:val(hold),shear:shearBox.hidden?null:val(shear),x:x.value,y:y.value};
   if(compare.checked&&(!well.value||!oldFrom.value||!oldTo.value||oldFrom.value>oldTo.value||((reportBox.hidden||!report.value)&&!from.value&&!to.value)))throw Error('Для сравнения выберите скважину, основной отчёт или период и обе даты сравнения.');
   const j=await postJSON('/api/charts',payload);
   if(compare.checked){
    const previous={...payload,report_id:null,date_from:oldFrom.value,date_to:oldTo.value};
    if(labCharts.has(kind.value)){const params=new URLSearchParams(Object.entries(previous).filter(([k,v])=>['field_id','well_id','operation_id','date_from','date_to'].includes(k)&&v!==null));const catalog=await api('/api/charts/catalog?'+params);previous.selected=(catalog.catalog||[]).filter(relevant).map(d=>d.id);}
    const past=await postJSON('/api/charts',previous),label=oldFrom.value+' — '+oldTo.value;
    for(const c of past.curves)j.curves.push({...c,history:true,label:c.label+' · сравнение '+label});
    j.records.push(...past.records);j.notes=[...(j.notes||[]),...(past.curves.length?[]:['За период сравнения нет данных.'])];
   }
   if(token!==requestToken||seq!==request)return;
   result.replaceChildren(el('h3',null,chartKinds[kind.value]));drawChart(result,j,kind.value);
   for(const n of (j.notes||[]).filter(visibleNote))result.append(el('p','sub',n));
   if(j.records.length){const d=el('details','mapping-block');d.open=true;d.append(el('summary',null,'Расчётные и исходные значения'));table(d,j.records.map(r=>Object.fromEntries(Object.entries(r).map(([k,v])=>[({series:'Серия',break_min:'Время распада, мин',threshold:'Порог, сП',hold:'Удержание, мин',shear:'Сдвиг, с⁻¹',status:'Состояние',mineralization:'Минерализация, мг/л',viscosity:'Вязкость, сП',hydration_min:'Гидратация, мин',method:'Метод',source:'Источник',date:'Дата отбора',value:'Значение',original_name:'Файл',report_id:'ID отчёта',job_id:'Загрузка',field:'Месторождение',well:'Скважина',row:'Строка',sheet:'Лист',report_number:'Номер отчёта',report_date:'Дата отчёта',purpose:'Назначение',season:'Сезон'}[k]||k),displayValue(v)]))));result.append(d);}
  }catch(e){if(token===requestToken&&seq===request)result.replaceChildren(el('p','error',e.message));}
  finally{if(seq===request){building=false;updateControls();}}
 };
 refreshCatalog();
}
function drawConductivity(parent,j){
 const all=j.curves.flatMap(c=>c.points),xs=[...new Set(all.map(p=>p[0]))].sort((a,b)=>a-b),ys=[...new Set(all.map(p=>p[1]))].sort((a,b)=>a-b),max=Math.max(...all.map(p=>p[2])),min=Math.min(...all.map(p=>p[2]));
 const ns='http://www.w3.org/2000/svg',svg=(tag,attrs,text)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);if(text!==undefined)n.textContent=text;return n;};
 const color=v=>{const t=max===min?.5:(v-min)/(max-min);return 'hsl('+Math.round(235*(1-t))+' 80% 47%)';};
 const scale=el('div','conductivity-scale');scale.append(el('span',null,'Проводимость, мД·м · '+min));const band=el('span','conductivity-band');scale.append(band,el('span',null,max));parent.append(scale);
 // Shared extents and common colour range for every version. Missing cells remain white.
 const extent=a=>a.length===1?[a[0]-.5,a[0]+.5]:[a[0]-(a[1]-a[0])/2,a.at(-1)+(a.at(-1)-a.at(-2))/2];
 const [xmin,xmax]=extent(xs),[ymin,ymax]=extent(ys),W=700,H=340,L=90,T=15,R=25,B=50,dx=W-L-R,dy=H-T-B;
 const X=v=>L+(v-xmin)/(xmax-xmin)*dx,Y=v=>T+(v-ymin)/(ymax-ymin)*dy;
 const bounds=(a,i)=>[i===0?extent(a)[0]:(a[i-1]+a[i])/2,i===a.length-1?extent(a)[1]:(a[i]+a[i+1])/2];
 for(const c of j.curves){
  const box=el('section','conductivity-card');box.append(el('h4',null,(c.history?'История · ':'')+c.label));const g=svg('svg',{viewBox:'0 0 '+W+' '+H,role:'img','aria-label':c.label});box.append(g);
  g.append(svg('rect',{x:L,y:T,width:dx,height:dy,fill:'#fff',stroke:'#9aafbe'}));
  for(const [x,y,val,src] of c.points){const a=bounds(xs,xs.indexOf(x)),b=bounds(ys,ys.indexOf(y));const rect=svg('rect',{x:X(a[0]),y:Y(b[0]),width:X(a[1])-X(a[0]),height:Y(b[1])-Y(b[0]),fill:color(val),stroke:'#ffffff30','stroke-width':.5});rect.append(svg('title',{},'X '+x+' м · TVD '+y+' м · '+val+' мД·м · '+src));g.append(rect);}
  for(let i=0;i<=5;i++){const x=xmin+(xmax-xmin)*i/5,y=ymin+(ymax-ymin)*i/5;g.append(svg('text',{x:X(x),y:H-B+18,'text-anchor':'middle','font-size':12,fill:'#42566b'},Math.round(x)),svg('text',{x:L-8,y:Y(y)+4,'text-anchor':'end','font-size':12,fill:'#42566b'},Math.round(y)));}
  g.append(svg('text',{x:L+dx/2,y:H-8,'text-anchor':'middle','font-size':13},'Расстояние от скважины, м'),svg('text',{x:18,y:T+dy/2,transform:'rotate(-90 18 '+(T+dy/2)+')','text-anchor':'middle','font-size':13},'Глубина TVD, м'));parent.append(box);
 }
}
function compactCaptions(curves){
 const groups=new Map();
 for(const c of curves)if(c.dimensions){
  const key=c.dimensions.length;
  if(!groups.has(key))groups.set(key,c.dimensions.map(()=>new Set()));
  c.dimensions.forEach((v,i)=>groups.get(key)[i].add(v));
 }
 const counts=new Map();
 const captions=curves.map(c=>{
  if(!c.dimensions)return c.reference?c.label.split(' · ')[0]:c.legend||c.label;
  const fields=groups.get(c.dimensions.length);
  const extra=c.dimensions.filter((v,i)=>v&&fields[i].size>1);
  const name=c.metric+(extra.length?' ('+extra.join(' · ')+')':'');
  counts.set(name,(counts.get(name)||0)+1);
  return name;
 });
 return captions.map((name,i)=>counts.get(name)>1?curves[i].label:name);
}
let chartSerial=0;
function drawChart(parent,j,kind){
 const clipId='chart-viewport-'+(++chartSerial);
 const captions=compactCaptions(j.curves);
 if(!j.curves.length)return;
 if(j.curves[0].mode==='heatmap'){drawConductivity(parent,j);return;}
 const legend=el('div','chart-legend'),toolbar=el('div','link-form chart-tools'),plot=el('div','chart-plot'),tip=el('p','sub','Колесо над осью — масштаб этой оси; левая кнопка — перемещение. Над графиком колесо прокручивает страницу.'),lineList=el('div','link-form');parent.append(toolbar,legend,plot,tip,lineList);
 const join=el('input'),joinLabel=el('label','chart-check');
 join.type='checkbox';join.checked=kind!=='mineral_hydration'&&(kind!=='custom'||j.curves.some(c=>c.mode==='line'));
 joinLabel.append(join,el('span',null,'Соединять точки линиями'));
 if(!j.curves.some(c=>c.mode==='bar')){
  if(!j.curves.some(c=>c.points.length>1&&!c.reference)){
   join.checked=false;join.disabled=true;
   joinLabel.title='Для линии нужны хотя бы две точки одной серии';
  }
  toolbar.append(joinLabel);
 }
 join.onchange=()=>draw();
 const colors=['#2166ac','#274aa8','#563b9c','#8556a7','#c17b19','#147d92','#9b4f73','#64748b'];const active=j.curves.map(()=>true);const palette=j.curves.map((c,i)=>c.norm?'#9a5706':c.reference?(c.reference===2?'#155e59':'#399186'):c.axis==='right'?['#d04444','#a84a1a','#a64388'][(c.group??i)%3]:c.axis==='shear'?['#25834b','#137d84','#67922d'][(c.group??i)%3]:colors[(c.group??i)%colors.length]);
 let view=null,home=null,drag=null,mode='pan',guides=[],drawn=null,frame=0;const W=1040,H=500,L=92,T=32,B=92;
 const NS='http://www.w3.org/2000/svg';function svg(tag,attrs={},txt){const n=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);if(txt!==undefined)n.textContent=txt;return n;}
 const g=svg('svg',{viewBox:`0 0 ${W} ${H}`,role:'img','aria-label':'Инженерный график'});plot.append(g);
 const fmt=v=>Number(v.toPrecision(7)).toLocaleString('ru-RU');const clone=o=>JSON.parse(JSON.stringify(o));
 function redraw(){if(!frame)frame=requestAnimationFrame(()=>{frame=0;draw();});}
 function button(text,fn){const b=el('button',null,text);b.onclick=fn;toolbar.append(b);return b;}
 function zoom(f,rx=.5,ry=.5,axis=null){if(!view)return;function scale(a,r){const mid=a[0]+(a[1]-a[0])*r;const lo=mid+(a[0]-mid)*f,hi=mid+(a[1]-mid)*f;return Number.isFinite(lo)&&Number.isFinite(hi)&&hi>lo&&hi-lo>Number.EPSILON*Math.max(1,Math.abs(mid))*32?[lo,hi]:a;}const next=scale(view.x,rx);if((!axis||axis==='x')&&(!drawn?.dates||next.every(v=>Math.abs(v)<8.64e15)))view.x=next;if(!drawn?.bar)for(const a of Object.keys(view.y))if(!axis||axis===a)view.y[a]=scale(view.y[a],ry);redraw();}
 button('＋',()=>zoom(.75));button('−',()=>zoom(1/.75));button('Весь график',()=>{view=null;draw();});
 const buttons={};for(const [k,l] of [['pan','Перемещение'],['h','Горизонтальная линия'],['v','Вертикальная линия']])buttons[k]=button(l,()=>{mode=k;for(const [key,b] of Object.entries(buttons))b.classList.toggle('primary',key===mode);g.style.cursor=mode==='pan'?'grab':'crosshair';});buttons.pan.classList.add('primary');
 button('Убрать линии',()=>{guides=[];showGuides();draw();});
 const axis=el('select');axis.setAttribute('aria-label','Ось горизонтальной линии');for(const [k,l] of [['left','Основная Y'],['right','Правая Y'],['shear','Дополнительная Y']])axis.append(new Option(l,k));axis.style.width='auto';toolbar.append(axis);
 function showGuides(){lineList.replaceChildren();guides.forEach((v,i)=>{const b=el('button',null,(v.kind==='v'?'X':v.axis==='left'?'Y':v.axis==='right'?'Правая Y':'Дополнительная Y')+' = '+(v.kind==='v'&&drawn?.dates?new Date(v.value).toISOString().slice(0,10):fmt(v.value))+' ×');b.onclick=()=>{guides.splice(i,1);showGuides();draw();};lineList.append(b);});}
 j.curves.forEach((c,i)=>{const checkbox=el('input');checkbox.type='checkbox';checkbox.checked=true;const label=el('label','chart-check');const sw=el('span','chart-swatch');sw.style.background=palette[i];sw.style.opacity=c.history?'.42':'1';label.title=c.label;
 const caption=captions[i];
 label.append(checkbox,sw,el('span',null,caption));checkbox.onchange=()=>{active[i]=checkbox.checked;view=null;draw();};legend.append(label);});
 function minmax(vals,zero=false){let a=Infinity,b=-Infinity;for(const v of vals){if(v<a)a=v;if(v>b)b=v;}if(zero){a=Math.min(0,a);b=Math.max(0,b);}if(a===b){const d=a===0?1:Math.abs(a)*.1;a-=d;b+=d;}return[a,b];}
 function draw(){g.replaceChildren();drawn=null;const cs=j.curves.filter((_,i)=>active[i]);if(!cs.length){view=null;return;}const R=cs.some(c=>c.axis==='shear')?178:cs.some(c=>c.axis==='right')?100:38,pw=W-L-R,ph=H-T-B;const all=cs.flatMap(c=>c.points),bar=cs[0].mode==='bar',dates=!bar&&typeof all[0][0]==='string';const categories=bar?[...new Set(all.map(p=>p[0]))]:[];const categoryIndex=new Map(categories.map((v,i)=>[v,i+.5]));const num=v=>bar?categoryIndex.get(v):dates?Date.parse(v+'T00:00:00Z'):Number(v);const ranges={};for(const a of ['left','right','shear']){const vals=cs.filter(c=>c.axis===a).flatMap(c=>c.points.map(p=>p[1]));if(vals.length)ranges[a]=minmax(vals,bar||a==='shear');}let xr=bar?[0,categories.length]:minmax(all.map(p=>num(p[0])));if(dates&&all.every(p=>p[0]===all[0][0]))xr=[num(all[0][0])-86400000,num(all[0][0])+86400000];if(j.curves.some(c=>c.reference||c.norm)){
 const pad=([a,b],k)=>[a-(b-a)*k,b+(b-a)*k];
 xr=pad(xr,.018);ranges.left=pad(ranges.left,.045);
 }home={x:xr,y:ranges};if(!view)view=clone(home);const [xmin,xmax]=view.x;const Xn=v=>L+(v-xmin)/(xmax-xmin)*pw;const X=v=>Xn(num(v));const Y=(v,a)=>T+ph-(v-view.y[a][0])/(view.y[a][1]-view.y[a][0])*ph;const text=(x,y,t,attrs={})=>g.append(svg('text',{x,y,fill:'#42566b','font-size':12,...attrs},t));const line=(x1,y1,x2,y2,attrs={})=>g.append(svg('line',{x1,y1,x2,y2,stroke:'#b9c9d8',...attrs}));
 for(let k=0;k<=5;k++){const yy=T+ph*k/5;line(L,yy,L+pw,yy,{stroke:'#dce4ec'});for(const a of Object.keys(view.y)){const [lo,hi]=view.y[a],v=hi-(hi-lo)*k/5;text(a==='left'?L-10:a==='right'?L+pw+9:L+pw+92,yy+4,fmt(v),{'text-anchor':a==='left'?'end':'start',fill:a==='right'?'#d04444':a==='shear'?'#25834b':'#42566b'});}}
 for(let k=0;k<=5;k++){const v=xmin+(xmax-xmin)*k/5,xx=Xn(v);line(xx,T,xx,T+ph,{stroke:'#e8edf2'});if(!bar)text(xx,T+ph+20,dates?new Date(v).toISOString().slice(0,10):fmt(v),{'text-anchor':'middle'});}
 if(bar)categories.forEach((v,i)=>{const x=X(v);if(x>=L&&x<=L+pw)text(x,T+ph+20,'№ '+(i+1),{'text-anchor':'middle'});});
 line(L,T,L,T+ph,{stroke:'#526b83'});line(L,T+ph,L+pw,T+ph,{stroke:'#526b83'});text(L+pw/2,H-16,j.axes[0],{'text-anchor':'middle','font-size':14});if(view.y.left)text(18,T+ph/2,j.axes[1],{transform:`rotate(-90 18 ${T+ph/2})`,'text-anchor':'middle','font-size':14});if(view.y.right)text((view.y.shear?L+pw+61:W-15),T+ph/2,j.axes[2],{transform:`rotate(90 ${(view.y.shear?L+pw+61:W-15)} ${T+ph/2})`,'text-anchor':'middle',fill:'#d04444'});if(view.y.shear)text(W-16,T+ph/2,j.axes[3],{transform:`rotate(90 ${W-16} ${T+ph/2})`,'text-anchor':'middle',fill:'#25834b'});
 const defs=svg('defs'),clip=svg('clipPath',{id:clipId});clip.append(svg('rect',{x:L,y:T,width:pw,height:ph}));defs.append(clip);g.append(defs);const curves=svg('g',{'clip-path':'url(#'+clipId+')'});g.append(curves);const hits=[];
 const low=cs.find(c=>c.reference===1),high=cs.find(c=>c.reference===3);
 if(low&&high){
  const poly=low.points.concat([...high.points].reverse()).map(([x,y])=>X(x)+','+Y(y,'left')).join(' ');
  curves.append(svg('polygon',{points:poly,fill:'#139a84',opacity:.12}));
 }
 for(const c of cs.sort((a,b)=>(b.history?2:b.reference?1:0)-(a.history?2:a.reference?1:0))){const col=palette[j.curves.indexOf(c)],pts=c.points;let path='',marks='';for(let i=0;i<pts.length;i++){const [x,y,src]=pts[i],xx=X(x),yy=Y(y,c.axis);if(!Number.isFinite(xx)||!Number.isFinite(yy))continue;const sx=xx.toFixed(2),sy=yy.toFixed(2);path+=i===0?`M${sx} ${sy}`:c.mode==='step'?`H${sx}V${sy}`:`L${sx} ${sy}`;if(xx>=L&&xx<=L+pw&&yy>=T&&yy<=T+ph){hits.push({xx,yy,x,y,src,c});if(!bar&&!c.norm)marks+=`M${sx} ${sy}h.01`;}
 if(c.norm){curves.append(svg('path',{d:`M${xx} ${yy-7}L${xx+7} ${yy}L${xx} ${yy+7}L${xx-7} ${yy}Z`,fill:'#fff3df',stroke:'#9a5706','stroke-width':2.5}));}
 if(bar){const bw=Math.min(50,pw/(xmax-xmin)*.6);curves.append(svg('rect',{x:xx-bw/2,y:Math.min(yy,Y(0,c.axis)),width:bw,height:Math.max(1,Math.abs(Y(0,c.axis)-yy)),fill:col}));}}
 if((c.reference||join.checked)&&['line','dash','step','scatter'].includes(c.mode)&&pts.length>1)curves.append(svg('path',{d:path,opacity:c.history?.32:1,stroke:col,fill:'none','stroke-width':c.mode==='dash'?1.5:2,'stroke-dasharray':c.mode==='dash'?'7 5':c.history?'5 4':'none'}));if(marks)curves.append(svg('path',{d:marks,stroke:col,'stroke-width':pts.length>80?3.5:8,'stroke-linecap':'round',fill:'none',opacity:c.history?.22:.8}));}
 for(const c of cs)if(c.outside?.length){
  const marks=c.outside.map(([x,y])=>'M'+X(x)+' '+Y(y,c.axis)+'h.01').join('');
  curves.append(svg('path',{d:marks,stroke:'#cf1536','stroke-width':9,'stroke-linecap':'round',opacity:c.history?.48:1,fill:'none'}));
 }
 for(const v of guides){if(v.kind==='v'){const x=Xn(v.value);curves.append(svg('line',{x1:x,x2:x,y1:T,y2:T+ph,stroke:'#444','stroke-dasharray':'7 4','stroke-width':1.5}));}else if(view.y[v.axis]){const y=Y(v.value,v.axis);curves.append(svg('line',{x1:L,x2:L+pw,y1:y,y2:y,stroke:'#444','stroke-dasharray':'7 4','stroke-width':1.5}));}}
 const cursor=svg('g',{'pointer-events':'none','clip-path':'url(#'+clipId+')'}),vline=svg('line',{stroke:'#8296a8','stroke-dasharray':'3 4'}),hline=svg('line',{stroke:'#8296a8','stroke-dasharray':'3 4'}),dot=svg('circle',{r:5,stroke:'#1c334b',fill:'#fff','stroke-width':2});cursor.append(vline,hline,dot);cursor.setAttribute('visibility','hidden');g.append(cursor);drawn={pw,ph,bar,dates,hits,cursor,vline,hline,dot};for(const o of axis.options)o.disabled=!view.y[o.value];if(!view.y[axis.value])axis.value=Object.keys(view.y)[0];g.style.cursor=mode==='pan'?'grab':'crosshair';}
 function position(e){const pt=g.createSVGPoint();pt.x=e.clientX;pt.y=e.clientY;return pt.matrixTransform(g.getScreenCTM().inverse());}
 function inside(p){return drawn&&p.x>=L&&p.x<=L+drawn.pw&&p.y>=T&&p.y<=T+drawn.ph;}
 function dataX(p){return view.x[0]+(p.x-L)/drawn.pw*(view.x[1]-view.x[0]);}function dataY(p,a){return view.y[a][1]-(p.y-T)/drawn.ph*(view.y[a][1]-view.y[a][0]);}
 g.addEventListener('wheel',e=>{const p=position(e);if(!drawn||!view||inside(p))return;let axis=null;const right=L+drawn.pw,bottom=T+drawn.ph;
 if(p.x>=L&&p.x<=right&&p.y>bottom&&p.y<=H)axis='x';
 else if(p.y>=T&&p.y<=bottom){if(p.x<L&&p.x>=0&&view.y.left)axis='left';else if(p.x>right&&p.x<=W)axis=view.y.shear&&p.x>right+83?'shear':view.y.right?'right':view.y.shear?'shear':null;}
 if(!axis||(drawn.bar&&axis!=='x'))return;e.preventDefault();zoom(Math.exp(Math.max(-500,Math.min(500,e.deltaY))*.0015),(p.x-L)/drawn.pw,1-(p.y-T)/drawn.ph,axis);},{passive:false});
 g.addEventListener('pointerdown',e=>{if(e.button!==0)return;const p=position(e);if(!inside(p))return;e.preventDefault();if(mode!=='pan'&&e.button===0){if(mode==='v'&&drawn.bar){tip.textContent='Вертикальная линия недоступна на категориальной оси.';return;}guides.push({kind:mode,axis:axis.value,value:mode==='v'?dataX(p):dataY(p,axis.value)});showGuides();draw();return;}drag={p,view:clone(view)};g.setPointerCapture(e.pointerId);g.style.cursor='grabbing';});
 g.addEventListener('pointermove',e=>{if(!drawn)return;const p=position(e);if(drag){const dx=-(p.x-drag.p.x)/drawn.pw,dy=(p.y-drag.p.y)/drawn.ph;function shift(a,f){const d=(a[1]-a[0])*f;return [a[0]+d,a[1]+d];}const next=shift(drag.view.x,dx);if(!drawn.dates||next.every(v=>Math.abs(v)<8.64e15))view.x=next;if(!drawn.bar)for(const a of Object.keys(view.y))view.y[a]=shift(drag.view.y[a],dy);redraw();return;}const d=drawn;if(!inside(p)){d.cursor.setAttribute('visibility','hidden');return;}let best=null,dist=Infinity;for(const h of d.hits){const k=(h.xx-p.x)**2+(h.yy-p.y)**2;if(k<dist){dist=k;best=h;}}d.cursor.setAttribute('visibility','visible');for(const [n,attrs] of [[d.vline,{x1:p.x,x2:p.x,y1:T,y2:T+d.ph}],[d.hline,{x1:L,x2:L+d.pw,y1:p.y,y2:p.y}],[d.dot,{cx:best?.xx??p.x,cy:best?.yy??p.y,visibility:best&&dist<225?'visible':'hidden'}]])for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);const xx=dataX(p);tip.textContent=best&&(dist<225||d.bar)?best.c.label+' | X: '+(typeof best.x==='number'?fmt(best.x):best.x)+' | Y: '+fmt(best.y)+(best.src!=null?' | Источник: '+best.src:''):'X: '+(d.dates?new Date(xx).toISOString().slice(0,10):fmt(xx))+' | Y: '+Object.keys(view.y).map(a=>a+': '+fmt(dataY(p,a))).join(' · ');});
 function end(){drag=null;g.style.cursor=mode==='pan'?'grab':'crosshair';}g.addEventListener('pointerup',end);g.addEventListener('pointercancel',end);g.addEventListener('lostpointercapture',end);g.addEventListener('pointerleave',()=>drawn?.cursor.setAttribute('visibility','hidden'));g.addEventListener('dblclick',e=>{if(mode==='pan'){e.preventDefault();view=null;draw();}});
 draw();
 const details=el('details','mapping-block'),total=j.curves.reduce((n,c)=>n+c.points.length,0);details.append(el('summary',null,'Все данные графика · '+total.toLocaleString('ru-RU')+' точек'));const choose=el('select'),body=el('div'),pageSize=200;for(const [i,c] of j.curves.entries())choose.append(new Option(c.label+' · '+c.points.length+' точек',i));const csv=el('button',null,'Скачать все точки CSV');csv.onclick=()=>{const quote=v=>{let s=String(v??'');if(typeof v==='string'&&/^[=+@\-\t\r]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"';};const parts=['\ufeffСерия;Ось;X;Y;Источник\r\n'];for(const c of j.curves)for(const p of c.points)parts.push([c.label,c.axis,...p].map(quote).join(';')+'\r\n');const url=URL.createObjectURL(new Blob(parts,{type:'text/csv;charset=utf-8'}));const a=el('a');a.href=url;a.download='grp-chart-all-points.csv';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);};details.append(choose,csv,body);function page(offset=0){const c=j.curves[Number(choose.value)];body.replaceChildren(el('p','sub','Точки '+(offset+1)+'–'+Math.min(offset+pageSize,c.points.length)+' из '+c.points.length));table(body,c.points.slice(offset,offset+pageSize).map(p=>({X:displayValue(p[0]),Y:displayValue(p[1]),'Строка / метод':displayValue(p[2])})));const nav=el('div','link-form');for(const [l,o,disabled] of [['Первая',0,offset===0],['Назад',Math.max(0,offset-pageSize),offset===0],['Далее',offset+pageSize,offset+pageSize>=c.points.length],['Последняя',Math.floor((c.points.length-1)/pageSize)*pageSize,offset+pageSize>=c.points.length]]){const b=el('button',null,l);b.disabled=disabled;b.onclick=()=>page(o);nav.append(b);}body.append(nav);}choose.onchange=()=>page();details.addEventListener('toggle',()=>{if(details.open&&!body.children.length)page();});parent.append(details);
}
