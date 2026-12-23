'use strict';
// Administration UI: per-record deletion and separate, guarded full reset.
const maintenanceKinds={upload:'Загрузки Excel',organization:'Дочерние общества',field:'Месторождения',well:'Скважины',operation:'Операции гидроразрыва пласта (ГРП)',report:'Лабораторные отчёты'};
let maintenanceBusy=false;
function adminButton(label,fn,cls){const b=el('button',cls||null,label);b.type='button';b.onclick=fn;return b;}
function countWord(n,one,few,many){const last=n%10,teen=n%100;return teen>=11&&teen<=14?many:last===1?one:last>=2&&last<=4?few:many;}
function rowWord(n){return countWord(n,'строка','строки','строк');}
function tableWord(n){return countWord(n,'таблица','таблицы','таблиц');}
function resetCountText(tables,rows){return 'Очистке '+(tableWord(tables)==='таблица'?'подлежит ':'подлежат ')+tables.toLocaleString('ru-RU')+' '+tableWord(tables)+' ('+rows.toLocaleString('ru-RU')+' '+rowWord(rows)+').';}
async function openMaintenance(defaultKind='upload',start=0){
 if(maintenanceBusy)return;
 const token=++requestToken,p=$('content');$('selection').textContent='Управление БД';$('crumb').textContent='База данных ГРП / Управление БД';p.replaceChildren(el('h2',null,'Управление базой данных'));document.querySelector('main').scrollTop=0;
 const records=el('section','panel'),danger=el('section','panel reset-zone');p.append(records,danger);
 try{
 records.append(el('h3',null,'Информация о записях'));
 const selectKind=el('select');selectKind.setAttribute('aria-label','Тип записи');for(const [k,v] of Object.entries(maintenanceKinds)){if(k==='operation'&&!data.objects.operation?.length)continue;selectKind.append(new Option(v,k));}selectKind.value=[...selectKind.options].some(o=>o.value===defaultKind)?defaultKind:'upload';records.append(selectKind);
 const body=el('div');records.append(body);let seq=0;
 async function show(offset=0){const n=++seq,kind=selectKind.value;body.replaceChildren(el('p','sub','Чтение записей…'));try{const result=await api('/api/maintenance/records?kind='+encodeURIComponent(kind)+'&offset='+offset+'&limit=50');if(token!==requestToken||n!==seq)return;body.replaceChildren(el('p','sub','Всего: '+result.total+' · показано '+(result.total?offset+1:0)+'–'+(offset+result.rows.length)));
 if(!result.rows.length)body.append(el('p','empty','Нет записей.'));
 else{const wrap=el('div','tablewrap'),t=el('table','management-table'),thead=el('thead'),hr=el('tr');for(const h of ['ID','Наименование / номер','Принадлежность / сведения','Действие'])hr.append(el('th',null,h));thead.append(hr);t.append(thead);const tb=el('tbody');for(const r of result.rows){const tr=el('tr'),label=[r.organization,r.field,r.well?'скв. '+r.well:null,r.pad?'куст '+r.pad:null,r.report_number?'отчёт '+r.report_number:null,r.report_date,r.operation_date,r.purpose?purposeNames[r.purpose]||r.purpose:null,r.status?({validated:'Формат проверен',rejected:'Есть ошибки',published:'Опубликовано'}[r.status]||r.status):null].filter(Boolean).join(' / ');tr.append(el('td',null,r.id),el('td',null,r.name),el('td',null,label||'—'));const cell=el('td'),b=adminButton('Удалить',async()=>{if(maintenanceBusy)return;maintenanceBusy=true;b.disabled=true;let done=false;try{done=await deleteRecordUI(kind,r.id);if(done){await load();toast(done.warning||'Запись удалена.');}}catch(e){toast(e.message);}finally{maintenanceBusy=false;b.disabled=false;if(done)await openMaintenance(kind,Math.max(0,offset-(result.rows.length===1?50:0)));}},'danger');if(r.status==='published'){b.disabled=true;b.title='Опубликованная загрузка защищена';}if(kind==='upload'&&['rejected','failed'].includes(r.status))cell.append(adminButton('Ошибки',()=>showFailedImport(r.id,r.name,kind)));cell.append(b);tr.append(cell);tb.append(tr);}t.append(tb);wrap.append(t);body.append(wrap);}
 const nav=el('div','link-form');const prev=adminButton('← Назад',()=>show(Math.max(0,offset-50))),next=adminButton('Далее →',()=>show(offset+50));prev.disabled=offset===0;next.disabled=offset+50>=result.total;if(result.total>50){nav.append(prev,next);body.append(nav);}
 }catch(e){if(token===requestToken&&n===seq)body.replaceChildren(el('p','error',e.message));}}
 selectKind.onchange=()=>show();await show(start);
 danger.append(el('h3',null,'Полная очистка базы данных'));
 const reset=adminButton('Очистить базу данных полностью',async()=>{
  if(maintenanceBusy)return;
  maintenanceBusy=true;reset.disabled=true;
  let snapshot;
  try{snapshot=await api('/api/maintenance/overview');}catch(e){toast(e.message);return;}finally{maintenanceBusy=false;reset.disabled=false;}
  if(token!==requestToken)return;
  const total=Object.values(snapshot.counts).reduce((a,b)=>a+b,0),dialog=$('resetmodal'),confirm=$('resetdo'),cancel=$('resetcancel'),error=$('reseterror');
  $('resetcount').textContent=resetCountText(Object.keys(snapshot.counts).length,total);error.hidden=true;error.textContent='';confirm.disabled=total===0;cancel.disabled=false;dialog.showModal();cancel.focus();
  confirm.onclick=async()=>{
   if(maintenanceBusy||confirm.disabled)return;
   maintenanceBusy=true;confirm.disabled=cancel.disabled=true;error.hidden=false;error.textContent='Выполняется очистка…';
   let result;try{result=await postJSON('/api/maintenance/reset',{confirmation:'ОЧИСТИТЬ GRP',counts:snapshot.counts});}
   catch(e){error.textContent=e.message+' Закройте окно и подтвердите очистку заново.';return;}
   finally{maintenanceBusy=false;cancel.disabled=false;}
   dialog.close();queue=[];drawQueue();await load();select('root');await openMaintenance();toast(result?.warning||'База данных очищена.');
  };
 },'danger');danger.append(reset);
 }catch(e){if(token===requestToken)records.replaceChildren(el('p','error',e.message));}
}
async function showFailedImport(id,name,kind){
 const active=++requestToken,p=$('content');p.replaceChildren(el('h2',null,'Ошибки загрузки · '+name));const back=adminButton('Вернуться к записям',()=>openMaintenance(kind));p.append(back);const body=el('section','panel');p.append(body);
 async function page(offset=0){body.replaceChildren(el('p','sub','Загрузка замечаний…'));try{const r=await api('/api/imports/'+id+'?kind=issues&offset='+offset+'&limit=50');if(active!==requestToken)return;body.replaceChildren();if(r.rows.length)table(body,r.rows.map(x=>({'Уровень':x.severity==='error'?'Ошибка':'Предупреждение','Лист / ячейка':[x.sheet,x.cell].filter(Boolean).join(' / ')||'—','Описание':x.message})));else body.append(el('p','sub','Файл не прошёл проверку. Попробуйте загрузить исправленный файл.'));cleanPager(body,offset,r.total,page);}catch(e){if(active===requestToken)body.replaceChildren(el('p','error',e.message));}}
 await page();
}
$('dbmanage').onclick=()=>openMaintenance();$('resetcancel').onclick=()=>{if(!maintenanceBusy)$('resetmodal').close();};$('resetmodal').addEventListener('cancel',e=>{if(maintenanceBusy)e.preventDefault();});
// Read-only template catalogue in the original separate dialog. Search inside
// the selected group; downloads never mutate or reset the import queue.
let guideRows=[],guideRequest=0;
const templateDescriptions={report:'Паспорт отчёта, состав воды, рецептуры и реагенты.',hydration:'Измерения вязкости во времени при гидратации.',temperature:'Зависимость вязкости от температуры.',sst:'Устойчивость жидкости при изменении скорости сдвига.',stability:'Стабильность жидкости и время распада по рецептурам.',rcp:'Результаты испытаний RCP.',journal:'Сводный журнал лабораторных испытаний по скважинам и датам.'};
function templateSearchText(row){return [row.filename,row.label,row.section,row.instructions,...(row.keywords||[]),...row.sheets.flatMap(s=>[s.name,s.label,...s.columns.map(c=>c.header)])].filter(Boolean).join(' ').toLocaleLowerCase('ru').replace(/ё/g,'е');}
function renderTemplateRows(){
 const panel=$('templatecatalog'),query=$('templatesearch').value.trim().toLocaleLowerCase('ru').replace(/ё/g,'е').split(/\s+/).filter(Boolean);
 const rows=guideRows.filter(row=>query.every(term=>templateSearchText(row).includes(term)));
 $('templatecount').textContent=rows.length+' / '+guideRows.length;
 panel.replaceChildren();
 if(!rows.length){panel.append(el('p','section-empty-message','Ничего не найдено. Попробуйте другое название файла, листа или показателя.'));return;}
 let lastGroup='';
 for(const row of rows){
  const label=row.kind==='operation'?(workflowSections[row.operation_section]?.[0]||row.section):row.id==='water-history'?'История исследований источников воды':row.id==='journal'?'Журнал лабораторных испытаний':'Стационарные лабораторные исследования и рабочие рецептуры';
  if((importGroup==='all'||importGroup==='auto')||importMode==='operation'){if(lastGroup!==label){panel.append(el('h3','template-group-title',label));lastGroup=label;}}
  const item=el('div','template-item'),top=el('div','template-top'),info=el('div','template-info');
  info.append(el('strong',null,row.filename),el('p','hint',templateDescriptions[row.id]||row.label));
  if(row.kind==='operation')info.append(el('p','hint',row.sheets.slice(1).map(s=>s.label||s.name).join(' · ')));
  const a=el('a','download-link template-single-download');a.href=templateLibraryURL(row.id);a.download='';a.title='Скачать '+row.filename;a.setAttribute('aria-label',a.title);a.innerHTML='<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/></svg>';top.append(info,a);item.append(top);
  const d=el('details','mapping-block template-rules');d.append(el('summary',null,'Столбцы и правила заполнения'),el('p','hint',row.instructions),el('p','hint','* — обязательные поля соответствующей заполненной таблицы.'));
  for(const sh of row.sheets){d.append(el('h4',null,sh.name));const list=el('div','template-columns');for(const col of sh.columns)list.append(el('span',col.required?'required-column':'optional-column',col.header+(col.required?' *':'')));d.append(list);}
  item.append(d);panel.append(item);
 }
}
async function renderTemplateGuide(){
 const generation=++guideRequest,group=importGroup==='auto'?'all':importGroup,p=$('templatecatalog');guideRows=[];$('templatecount').textContent='';p.replaceChildren(el('p','sub','Загрузка шаблонов…'));
 try{const rows=await api('/api/template-library?'+new URLSearchParams({group}));if(generation!==guideRequest||!$('templatemodal').open)return;guideRows=rows;renderTemplateRows();}
 catch(e){if(generation!==guideRequest)return;p.replaceChildren(el('p','error',e.message));const retry=el('button',null,'Повторить');retry.onclick=renderTemplateGuide;p.append(retry);}
}
$('templatesearch').oninput=renderTemplateRows;
$('opentemplates').onclick=()=>{if(running)return;const d=$('templatemodal');if(d.open)return;$('templatesearch').value='';d.showModal();$('templatetitle').focus({preventScroll:true});d.querySelector('.import-body').scrollTop=0;renderTemplateGuide();};
$('templateclose').onclick=()=>$('templatemodal').close();
$('templatemodal').addEventListener('close',()=>{++guideRequest;if($('importmodal').open)$('opentemplates').focus({preventScroll:true});});
