'use strict';
const workflowSections={
 water:['Входной контроль воды, реагентов и материалов','shield'],
 design:['Проектирование ГРП · исходный дизайн','design'],
 equipment:['Подготовительные работы','equipment'],
 quality:['Полевой контроль качества · ЛКК','clipboard'],
 injection:['Замещение и нагнетательный тест','pressure'],
 mini:['Калибровочные тесты · мини-ГРП','pulse'],
 redesign:['Редизайн после тестовых закачек','revision'],
 main:['Основной ГРП · фактические данные','pump'],
 field:['Полевой отчёт и материальный баланс','table'],
 acceptance:['Акты и технологический контроль','checkdoc'],
 post_control:['Контроль после ГРП · при осложнениях','alert'],
 final:['Итоговый инженерный отчёт','report'],
 comparison:['Сопоставление редизайна и фактического ГРП','compare']
};
const workflowGroups=[
 ['water'],['design'],
 ['preparation','Подготовка к ГРП и полевой контроль','equipment',['equipment','quality']],
 ['diagnostics','Диагностические операции и редизайн','pulse',['injection','mini','redesign']],
 ['main'],
 ['reporting','Итоговая документация','report',['field','acceptance','post_control','final']],
 ['comparison']
];
function workflowTree(k,well,o){
 const root=k+':ops';
 add(root,k,'Операции и стадии ГРП','operations','operations',well);
 for(const op of o.operation.filter(x=>x.well_id===well.id)){
  const id='operation:'+op.id;
  add(id,root,displayLabel('operation',op),'operations','operation',op);
  const files=(o.stage_files||[]).filter(f=>f.operation_id===op.id);
  const nums=[...new Set([...(o.stages||[]).filter(t=>t.operation_id===op.id).map(t=>t.number),...files.map(f=>f.stage)])].filter(x=>x>0).sort((a,b)=>a-b);
  function stageTree(number){
   const parent=id+':stage:'+number;
   add(parent,id,'Стадия № '+number,'stage','stage',op,{stage:number});
   function phaseTree(section,groupParent){
    const [label,ico]=workflowSections[section],records=files.filter(f=>f.section===section&&f.stage===number);
    const phase=(number?parent:id)+':'+section;
    add(phase,groupParent,label,ico,'workflow',op,{stage:number,section,records,sectionState:workflowState(records,null,true,stageFailed(op.id,number,section,null))});
    for(const leaf of (data.workflow_leaves?.[section]||[]).filter(l=>l.kind!=='documents')){
     const sources=leaf.kind==='documents'?records:records.filter(f=>f.dataset_summary?.tables?.[leaf.key]?.rows>0||(!f.dataset_rows&&f.leaf===leaf.key));
     add(phase+':'+leaf.key,phase,leaf.label,leaf.icon,'workflow_leaf',op,{stage:number,section,leaf,records:sources,sectionState:workflowState(sources,leaf.key,leaf.kind==='documents',stageFailed(op.id,number,section,leaf.key))});
    }
    const phaseNode=nodes.get(phase);phaseNode.sectionState=mergeProblemState(phaseNode.sectionState,phaseNode.children.map(id=>nodes.get(id).sectionState));
   }
   for(const g of workflowGroups){
    if(g.length===1){phaseTree(g[0],parent);continue;}
    const group=parent+':group:'+g[0],records=files.filter(f=>f.stage===number&&g[3].includes(f.section));
    add(group,parent,g[1],g[2],'workflow_group',op,{stage:number,sectionState:workflowState(records)});
    for(const section of g[3])phaseTree(section,group);const groupNode=nodes.get(group);groupNode.sectionState=mergeProblemState(groupNode.sectionState,groupNode.children.map(id=>nodes.get(id).sectionState));
   }
  }
  nums.forEach(stageTree);
 }
 add(k+':model',k,'Моделирование','model','model',well);
}
function inputControlLinks(k,well){
 const parent=k+':lab:water';
 for(const leaf of (data.workflow_leaves?.water||[])){
  if(!['Партии реагентов','Показатели партии','Пески и проппанты','Антиседиментационные добавки','Паспорта материалов','Испытания материалов'].includes(leaf.key))continue;
  const targets=[...nodes.values()].filter(n=>n.kind==='workflow_leaf'&&n.row.well_id===well.id&&n.section==='water'&&n.leaf.key===leaf.key);
  const records=targets.flatMap(n=>n.records);
  add(parent+':incoming:'+leaf.key,parent,leaf.label,leaf.icon,'workflow_hub',well,{leaf,targets:targets.map(n=>n.id),sectionState:mergeProblemState(workflowState(records,leaf.key),targets.map(t=>t.sectionState))});
 }
}
function workflowHubView(parent,n){
 const targets=n.targets.map(id=>nodes.get(id)).filter(Boolean);
 if(!targets.length){
  const panel=el('section','panel');parent.append(panel);panel.append(el('p','section-empty-message','Данные сюда не подгружены. Создайте операцию ГРП.'));
  const button=el('button','primary','Открыть операции и стадии ГРП');button.onclick=()=>select('well:'+n.row.id+':ops');panel.append(button);return;
 }
 const sources=targets.flatMap(t=>t.records.map(r=>({record:r,scope:t})));
 if(sources.length){workflowLeaf(parent,targets[0],requestToken,n,sources);for(const t of targets.filter(t=>t.sectionState==='error'&&!t.records.length)){const errorPanel=diagnosticsHost(parent);errorPanel.append(el('strong',null,t.row.operation_key+' · '+(t.stage?'Стадия № '+t.stage:'Общие документы')));workflowIssues(errorPanel,t,[],requestToken);}return;}
 const panel=el('section','panel water-panel');parent.append(panel);panel.append(sourceHeader('Excel',[],null).head,el('p','section-empty-message','Данные сюда не подгружены. Используйте «Импорт файлов».'));
 for(const t of targets.filter(t=>t.sectionState==='error'))workflowIssues(diagnosticsHost(parent),t,[],requestToken);
}
function stageCreator(parent,n){
 const form=el('form','link-form'),number=el('input'),submit=el('button','primary'),status=el('p','sub');
 number.type='number';number.min=1;number.max=9999;number.step=1;number.required=true;number.placeholder='Номер стадии МГРП';
 number.setAttribute('aria-label','Номер стадии МГРП');submit.textContent='Создать стадию';form.append(number,submit);parent.append(form,status);
 form.onsubmit=async e=>{
  e.preventDefault();submit.disabled=true;
  try{
   const r=await postJSON('/api/wells/'+n.row.well_id+'/operations/'+n.row.id+'/stages',{number:Number(number.value)});
   parent.closest('dialog')?.close();await load();select(n.id+':stage:'+r.number);
  }catch(err){status.textContent=err.message;submit.disabled=false;}
 };
}
function workflowView(parent,n){
 if(n.kind==='workflow_leaf')workflowLeaf(parent,n,requestToken);
 if(n.kind==='model'){const box=el('section','panel');box.append(el('h3',null,'Модель скважины · КиберФрак'),el('p','sub','Здесь будут храниться дизайн скважины, параметры модели и результаты расчётов. Загрузка моделей пока недоступна.'));parent.append(box);}
}
function stageFailed(operation,stage,section,leaf){
 return (data.objects.stage_failures||[]).some(f=>f.operation_id===operation&&Number(f.stage)===stage&&f.section===section&&(!leaf||leaf==='documents'||f.leaf===leaf));
}
function mergeProblemState(base,states){
 return states.includes('error')?'error':states.includes('warning')&&base!=='error'?'warning':base;
}
function workflowState(records,leaf=null,documents=false,failed=false){
 if(!records.length)return failed?'error':'empty';
 const withWarnings=records.filter(f=>!isAutoStageFile(f)&&((leaf&&leaf!=='documents'?(f.dataset_summary?.tables?.[leaf]?.warnings||0):(f.dataset_summary?.warnings||0))>0||!f.dataset_rows));
 if(withWarnings.some(f=>!contentReviewed(f.content_review)))return 'warning';
 if(documents||records.some(f=>isAutoStageFile(f)||(leaf?(f.dataset_summary?.tables?.[leaf]?.rows||0)>0:(f.dataset_rows||0)>0)))return withWarnings.length?'reviewed':'available';
 if(records.every(f=>isAutoStageFile(f)||contentReviewed(f.content_review)))return 'reviewed';
 return 'staged';
}
function waterRegistryState(registries){
 if(!registries.length)return 'empty';
 if(registries.some(r=>r.errors>0))return 'error';
 const withWarnings=registries.filter(r=>r.warnings>0||r.outside>0||r.uncertain>0);
 if(withWarnings.some(r=>!contentReviewed(r.content_review)))return 'warning';
 if(withWarnings.length&&registries.every(r=>!((r.warnings>0||r.outside>0||r.uncertain>0)&&!contentReviewed(r.content_review))))return 'reviewed';
 if(registries.some(r=>r.recognized&&r.row_count>0))return 'available';
 return 'staged';
}
const workflowSourceSelection=new Map(),workflowHubSelection=new Map(),labAliasSelection=new Map(),labAliasSourceSelection=new Map();
async function workflowIssues(parent,n,warnings,token,originalOnly=false,totalWarnings=warnings.length,file=null){
 if(file&&isAutoStageFile(file)){originalOnly=false;totalWarnings=0;warnings=[];}
 const reviewed=file&&contentReviewed(file.content_review),attention=!reviewed&&(totalWarnings>0||originalOnly);
 const slot=el('div','workflow-diagnostics-slot');parent.append(slot);
 const current=()=>token===requestToken&&slot.isConnected;
 let attempts=[];
 // Only ask the server for failure details when the tree records a rejected upload.
 if(stageFailed(n.row.id,n.stage,n.section,n.leaf?.key||null)){
  slot.append(el('p','sub','Загрузка замечаний…'));
  try{
   const args=new URLSearchParams({stage:String(n.stage),section:n.section,leaf:n.leaf?.key||''});
   const result=await api('/api/wells/'+n.row.well_id+'/operations/'+n.row.id+'/issues?'+args);
   if(!current())return;attempts=result.attempts||[];
  }catch(e){if(current())slot.replaceChildren(el('h3',null,'Ошибки и предупреждения'),el('p','error',e.message));return;}
 }
 if(!current())return;slot.replaceChildren();
 if(!attention&&!attempts.length){quietDiagnostics(slot,!!(file||n.records.length));return;}
 const details=el('details','water-issues '+(attempts.length?'blocked-issues':'pending-issues')),summary=el('summary',null,'Ошибки и предупреждения · '+(attempts.length?'Ошибка загрузки':'Требуется проверка')),body=el('div','water-issue-body');
 details.append(summary,body);slot.append(details);
 if(attention){
  if(warnings.length)table(body,warnings.map(w=>({'Лист':w.sheet,'Строка':w.row??'—','Предупреждение':w.message})));
  if(totalWarnings>warnings.length)body.append(el('p','hint','Подробности предупреждений доступны в таблицах данного этапа.'));
  if(file)documentReviewActions(body,'stage_file',file.id,file.document_id,file.content_review,async()=>{if(current())await load();},'Проверьте исходный документ и замечания. Подтверждение не является инженерным утверждением данных.');
 }
 if(attempts.length){
   body.append(el('h4',null,'История отклонённых загрузок (последние 20)'));
   table(body,attempts.map(x=>({'Дата':new Date(x.occurred_at).toLocaleString('ru-RU'),'Файл':x.details.name,'Причина':x.details.message})));
 }
}
function workflowLeaf(parent,n,token,hub=null,sourceContexts=null){
 const records=sourceContexts?sourceContexts.map(s=>s.record):n.records,viewId=hub?.id||n.id;
 const panel=el('section','panel water-panel workflow-leaf-panel');parent.append(panel);
 if(!records.length){panel.append(el('p','section-empty-message','Данные сюда не подгружены. Прикрепите заполненный шаблон Excel или исходный документ.'));workflowIssues(diagnosticsHost(parent),n,[],token);return;}
 const saved=workflowSourceSelection.get(viewId),first=records.find(r=>String(r.id)===saved)||records.find(r=>r.dataset_summary?.tables?.[n.leaf.key]?.rows>0)||records[0];
 function scopeFor(r){return sourceContexts?.find(s=>s.record.id===r.id)?.scope||n;}
 const options=records.map(r=>{const scope=scopeFor(r),duplicates=records.filter(f=>f.original_name===r.original_name).length>1,location=scope.row.operation_key+' · '+(scope.stage?'Стадия № '+scope.stage:'Общие документы');return {key:r.id,name:r.original_name+(duplicates?(hub?' · '+location+' · № '+r.id:' · № '+r.id):''),title:r.original_name+' · '+location};});
 const {head,picker,actions,label}=sourceHeader('Excel',options,first.id),download=el('a','water-download'),remove=el('button','danger','Удалить файл');
 picker.setAttribute('aria-label','Источник этапа');actions.append(download,remove);panel.append(head);
 const notice=el('div'),target=el('div'),diagnostics=el('section','panel diagnostics-panel');panel.append(notice,target);let generation=0;
 function current(version){return token===requestToken&&version===generation&&panel.isConnected;}
 async function show(offset=0){
  const version=++generation,r=records.find(x=>String(x.id)===picker.value);
  if(!r)return;
  const scope=scopeFor(r);workflowSourceSelection.set(viewId,picker.value);if(hub){workflowHubSelection.set(hub.id,scope.id);workflowSourceSelection.set(scope.id,picker.value);$('crumb').textContent=ancestors(hub.id).map(x=>x.label).join(' / ')+' · '+scope.row.operation_key+' / '+(scope.stage?'Стадия № '+scope.stage:'Общие документы');}
  const excel=/\.xls[xmb]?$/i.test(r.original_name);
  label.textContent=excel?'Источник (Excel)':r.original_name.toLowerCase().endsWith('.pdf')?'Источник (PDF)':'Источник (файл)';
  download.textContent=excel?'Скачать загруженный Excel':'Скачать оригинал';download.prepend(icon('file'));download.href='/api/stage-files/'+r.id;download.download='';
  notice.replaceChildren();target.replaceChildren();diagnostics.replaceChildren();
  const structured=n.leaf.kind==='table'&&r.dataset_rows&&r.dataset_summary?.tables?.[n.leaf.key]?.rows;
  remove.onclick=async()=>{try{if(await deleteRecordUI('stage_file',r.id))await load();}catch(e){toast(e.message);}};
  if(!structured){
   const head=el('div','water-table-head');head.append(el('strong',null,'Исходный документ'),el('span','hint','1 файл'));target.append(head);
   table(target,[{'Файл':r.original_name,'Дата загрузки':new Date(r.created_at).toLocaleString('ru-RU'),'Данные':r.dataset_rows?'STAGING · '+r.dataset_rows+' строк':'Оригинал'}]);
   if(r.dataset_rows)notice.append(el('p','hint','Таблицы этого Excel доступны в соответствующих подразделах этапа.'));
   else if(!isAutoStageFile(r))notice.append(el('p','hint','Оригинал сохранён. Автоматическое распознавание содержимого не выполнялось.'));
   if(r.original_name.toLowerCase().endsWith('.txt'))channelView(target,r.id);
   if(!diagnostics.isConnected)parent.append(diagnostics);workflowIssues(diagnostics,scope,[],token,!r.dataset_rows,r.dataset_summary?.warnings||0,r);return;
  }
  target.append(el('p','sub','Загрузка таблицы…'));
  try{
   const url='/api/stage-files/'+r.id+'/dataset/table?'+new URLSearchParams({sheet:n.leaf.key,offset:String(offset),limit:'50'});
   const j=await api(url);if(!current(version))return;target.replaceChildren();
   const title=el('div','water-table-head');title.append(el('strong',null,'Лист: '+j.name),el('span','hint',j.total+' записей'));target.append(title);
   table(target,j.rows.map(row=>Object.fromEntries([['Строка Excel',row.row],...j.columns.map((h,i)=>[h,row.values[i]??''])])));
   const wrap=target.querySelector('.tablewrap');if(wrap){wrap.classList.add('engineering-wrap');wrap.querySelector('table').classList.add('engineering-table','clean-engineering-table');}
   cleanPager(target,offset,j.total,show);
   if(wrap)tablePlot.attach(wrap,async ()=>{
    const t=j.total===j.rows.length?j:(await api('/api/stage-files/'+r.id+'/dataset')).tables.find(t=>t.name===j.name);
    return t.rows.map(row=>Object.fromEntries(t.columns.map((h,i)=>[h,row.values[i]])));
   },j.name);
   if(!diagnostics.isConnected)parent.append(diagnostics);workflowIssues(diagnostics,scope,j.warnings,token,false,j.warnings.length,r);
  }catch(e){if(current(version))target.replaceChildren(el('p','error',e.message));}
 }
 picker.onchange=()=>show();show();
}
function labTree(k,well,o){
 const reports=o.report.filter(r=>r.well_id===well.id);
 for(const [group,keys] of [['water',['water','chem','pdf']],['recipes',['recipes','chem','hydration','temperature','sst','stability','rcp']]]){
  const id=k+':lab:'+group;
  if(group==='water')add(id+':history',id,'История исследований источников воды','history','water_history',well,{sectionState:waterRegistryState((o.water_registries||[]).filter(r=>r.well_id===well.id))});
  for(const key of keys){
   const [,label,ico]=cats.find(c=>c[0]===key),candidates=reports.map(r=>r.sections?.[key]).filter(Boolean);
   const state=['error','warning','reviewed','available','staged'].find(x=>candidates.some(c=>c.state===x))||'empty';
   add(id+':'+key,id,label,ico,'lab_alias',well,{category:key,reports,sectionState:state});
  }
 }
}
async function labAliasView(parent,n,token){
 if(!n.reports.length){parent.append(el('p','section-empty-message','Создайте лабораторный отчёт для этой скважины.'));return;}
 const pending=el('section','panel water-panel');pending.append(el('p','sub','Загрузка источников…'));parent.append(pending);
 try{
  const saved=labAliasSourceSelection.get(n.id);
  if(n.category==='pdf'){
   const docs=(await Promise.all(n.reports.map(async r=>({...await api('/api/reports/'+r.id+'/pdf'),report_id:r.id})))).filter(d=>d.attached);
   if(token!==requestToken)return;
   if(docs.length){const d=docs.find(d=>String(d.report_id)===saved)||docs[0];pending.remove();await renderReportPDF(parent,{row:{id:d.report_id}},token,n,docs);}
   else if(n.reports.length===1){pending.remove();await renderReportPDF(parent,{row:n.reports[0]},token,n,[]);}
   else{labAliasSelection.delete(n.id);labAliasSourceSelection.delete(n.id);pending.replaceChildren(sourceHeader('PDF',[],null).head,el('p','section-empty-message','PDF не прикреплён. Используйте «Импорт файлов» и выберите нужный лабораторный отчёт.'));}
  }else{
   const docs=(await Promise.all(n.reports.map(async r=>(await api('/api/reports/'+r.id+'/preview/'+n.category+'?offset=0&limit=1')).documents.map(d=>({...d,report_id:r.id}))))).flat();
   if(token!==requestToken)return;
   const d=docs.find(d=>String(d.job_id)===saved)||docs.find(d=>d.integrity_ok!==false&&d.section_rows>0)||docs[0];
   if(d){pending.remove();await renderEngineering(parent,d.report_id,n.category,0,token,d.job_id,n,docs);}
   else{labAliasSelection.delete(n.id);labAliasSourceSelection.delete(n.id);pending.replaceChildren(sourceHeader('Excel',[],null).head,el('p','section-empty-message','Данные сюда не подгружены. Используйте «Импорт файлов».'));}
  }
 }catch(e){if(token===requestToken)pending.replaceChildren(el('p','error',e.message));}
}
function channelView(container,id){
 const box=el('details','mapping-block'),select=el('select'),plot=el('div');
 box.append(el('summary',null,'График по каналам записи'),select,plot);container.append(box);
 select.setAttribute('aria-label','Канал записи');select.style.maxWidth='100%';
 async function show(){
  select.disabled=true;plot.replaceChildren(el('p','sub','Чтение измерений…'));
  try{
   const r=await api('/api/stage-files/'+id+'/channels?channel='+(select.value||1));
   if(!select.options.length)r.channels.slice(1).forEach((v,i)=>select.append(new Option(v,i+1)));
   plot.replaceChildren();drawChart(plot,r);
  }catch(e){plot.replaceChildren(el('p','error',e.message));}
  finally{select.disabled=false;}
 }
 box.ontoggle=()=>{if(box.open&&!select.options.length)show();};select.onchange=show;
}
function datasetView(container,id){
 const box=el('details','mapping-block'),inner=el('div');
 box.append(el('summary',null,'Структурированные данные и графики'),inner);container.append(box);
 let loaded=false;
 box.ontoggle=async()=>{
  if(!box.open||loaded)return;loaded=true;
  inner.replaceChildren(el('p','sub','Чтение STAGING…'));
  try{
   const data=await api('/api/stage-files/'+id+'/dataset');
   inner.replaceChildren();
   if(!data.synthetic)inner.append(el('p','sub','Данные STAGING · инженерная проверка не выполнена.'));
   const nav=el('div','link-form'),sheet=el('select'),filter=el('input'),prev=el('button',null,'←'),next=el('button',null,'→'),count=el('span','sub'),target=el('div');
   sheet.setAttribute('aria-label','Таблица этапа');
   for(const t of data.tables)sheet.append(new Option(t.name+' · '+t.rows.length,t.name));
   const initial=data.tables.find(t=>t.rows.length);if(initial)sheet.value=initial.name;
   filter.placeholder='Поиск по таблице';filter.setAttribute('aria-label','Поиск по данным этапа');
   nav.append(sheet,filter,prev,next,count);inner.append(nav,target);
   let page=0;
   function show(){
    const t=data.tables.find(x=>x.name===sheet.value),query=filter.value.toLocaleLowerCase('ru').trim();
    const rows=t.rows.filter(r=>!query||r.values.some(v=>String(v??'').toLocaleLowerCase('ru').includes(query)));
    page=Math.max(0,Math.min(page,Math.ceil(rows.length/50)-1));count.textContent=rows.length+' записей · стр. '+(page+1);
    prev.disabled=page===0;next.disabled=(page+1)*50>=rows.length;target.replaceChildren();
    table(target,rows.slice(page*50,(page+1)*50).map(r=>Object.fromEntries([['Строка Excel',r.row],...t.columns.map((h,i)=>[h,r.values[i]??''])])));
    const wrap=target.querySelector('.tablewrap');
    if(wrap)tablePlot.attach(wrap,()=>rows.map(row=>Object.fromEntries(t.columns.map((h,i)=>[h,row.values[i]]))),t.name);
   }
   filter.oninput=()=>{page=0;show();};sheet.onchange=()=>{page=0;show(true);};prev.onclick=()=>{page--;show();};next.onclick=()=>{page++;show();};show(true);
  }catch(e){loaded=false;inner.replaceChildren(el('p','error',e.message));}
 };
}

// A single status vocabulary for both document lists. A green check means
// there are no outstanding technical remarks, not an engineering approval.
const documentStatusLabels={
 clean:{mark:'✓',label:'Замечаний нет'},
 reviewed:{mark:'✓',label:'Замечаний нет'},
 pending:{mark:'!',label:'Требуется проверка'},
 blocked:{mark:'×',label:'Ошибка'}
};
function documentStatusBadge(state){
 const st=documentStatusLabels[state]||documentStatusLabels.pending,b=el('span','document-status '+state);
 b.append(el('span','document-status-mark',st.mark),el('span',null,st.label));

 return b;
}
function registryDocumentStatus(f){
 const a=f.analysis||{};
 if(a.errors>0)return 'blocked';
 if(!a.recognized||!f.rows.length||a.warnings>0||a.outside>0||a.uncertain>0)return contentReviewed(f.content_review)?'reviewed':'pending';
 return 'clean';
}
function isAutoStageFile(f){return ['pdf','txt'].includes(f.format)||(!f.format&&/\.(pdf|txt)$/i.test(f.original_name||''));}
function stageFileDocumentStatus(f){
 if(isAutoStageFile(f))return 'clean';
 const warnings=f.dataset_summary?.warnings||0;
 return warnings||!f.dataset_rows?(contentReviewed(f.content_review)?'reviewed':'pending'):'clean';
}
function registryDocumentIssues(parent,f){
 const a=f.analysis||{},issues=(a.issues||[]).map(x=>({'Уровень':x.severity==='error'?'Ошибка':'Предупреждение','Лист':x.sheet??'—','Строка':x.row??'—','Параметр':x.parameter??'—','Описание':x.message}));
 for(const x of (a.range_checks||[]).filter(x=>x.status!=='within')){
  issues.push({'Уровень':'Предупреждение','Лист':x.sheet??'—','Строка':x.row??'—','Параметр':x.parameter??'—','Описание':(x.status==='outside'?'Вне диапазона Excel':'Недостаточно данных для соответствия')+': '+x.value+' · диапазон '+x.criterion});
 }
 if(!a.recognized)parent.append(el('p','hint','Требуется повторная проверка исходного реестра.'));
 if(!issues.length&&a.recognized)parent.append(el('p','hint','Проверьте содержимое реестра.'));
 if(issues.length){const body=el('div');parent.append(body);function show(offset=0){body.replaceChildren();table(body,issues.slice(offset,offset+50));cleanPager(body,offset,issues.length,show);}show();}
 if(!a.errors)documentReviewActions(parent,'water_registry_file',f.id,f.document_id,f.content_review,async()=>{await load();},'Подтвердите, что замечания и диапазоны исходного Excel проверены. Это не инженерное заключение о пригодности воды.');
}
async function stageDocumentIssues(parent,f,token){
 if(isAutoStageFile(f))return;
 documentReviewActions(parent,'stage_file',f.id,f.document_id,f.content_review,async()=>{if(token===requestToken)await load();},'Проверьте исходный документ и замечания. Подтверждение не является инженерным утверждением данных.');
 if(!f.dataset_rows){parent.append(el('p','hint','Автоматическое распознавание содержимого не выполнялось.'));return;}
 try{
  const names=Object.entries(f.dataset_summary?.tables||{}).filter(([_,t])=>t.warnings>0).map(([name])=>name);
  const responses=await Promise.all(names.map(sheet=>api('/api/stage-files/'+f.id+'/dataset/table?'+new URLSearchParams({sheet,offset:'0',limit:'1'}))));
  if(token!==requestToken||!parent.isConnected)return;
  const rows=responses.flatMap(r=>(r.warnings||[]).map(x=>({'Лист':x.sheet,'Строка':x.row??'—','Описание':x.message})));
  if(rows.length){const body=el('div');parent.append(body);function show(offset=0){body.replaceChildren();table(body,rows.slice(offset,offset+50));cleanPager(body,offset,rows.length,show);}show();}
  else parent.append(el('p','hint','Проверьте замечания к исходному файлу.'));
 }catch(e){if(token===requestToken&&parent.isConnected)parent.append(el('p','error',e.message));}
}
async function removeListedDocument(f){
 if(f.remove.kind==='pdf'){
  const url='/api/reports/'+f.remove.reportId+'/pdf/detach';
  return confirmDeletion('Подтверждение удаления','Удалить «'+f.name+'» из отчёта? Excel и сам отчёт останутся.',[],()=>postJSON(url,{confirmation:'УДАЛИТЬ',expected_document_id:f.remove.documentId}));
 }
 return deleteRecordUI(f.remove.kind,f.remove.id);
}
function documentIssuesView(parent,n,files,token,scope){
 const panel=el('section','panel document-issues-panel');panel.append(el('h3',null,'Ошибки и предупреждения'));parent.append(panel);
 const openIssues=files.filter(f=>f.status==='pending'||f.status==='blocked');
 function item(container,f){
  const group=el('details','document-issue-item document-issue-details'),head=el('summary','document-issue-head'),body=el('div','document-issue-body'),title=el('div','document-issue-title');
  title.append(el('strong',null,f.name),el('small','hint',f.section));if(f.sub)title.append(el('small','hint',f.sub));
  head.append(title,documentStatusBadge(f.status));group.append(head,body);container.append(group);
  let loaded=false;group.addEventListener('toggle',()=>{if(!group.open||loaded)return;loaded=true;try{const result=f.detail(body);if(result?.catch)result.catch(e=>{if(body.isConnected)body.append(el('p','error',e.message));});}catch(e){body.append(el('p','error',e.message));}});
 }
 const failures=(data.objects.stage_failures||[]).filter(scope.stageMatch);
 if(!openIssues.length&&!failures.length){const empty=el('p','document-no-issues');if(files.length)empty.append(documentStatusBadge('clean'));else empty.textContent='Нет загруженных документов.';panel.append(empty);}
 for(const f of openIssues)item(panel,f);
 if(!failures.length)return;
 const ops=new Map(data.objects.operation.map(o=>[o.id,o])),scopes=new Map();
 for(const f of failures)scopes.set(f.operation_id+':'+f.stage+':'+f.section,f);
 const rejected=el('details','document-rejected'),body=el('div');rejected.append(el('summary',null,'Отклонённые загрузки'),body);panel.append(rejected);
 Promise.all([...scopes.values()].map(async f=>({f,answer:await api('/api/wells/'+ops.get(f.operation_id).well_id+'/operations/'+f.operation_id+'/issues?'+new URLSearchParams({stage:String(f.stage),section:f.section,leaf:''}))}))).then(results=>{
  if(token!==requestToken||!panel.isConnected)return;
  const rows=results.flatMap(({f,answer})=>answer.attempts.map(x=>({'Операция':ops.get(f.operation_id).operation_key,'Стадия':Number(f.stage)||'Общие документы','Раздел':workflowSections[f.section]?.[0]||f.section,'Файл':x.details.name,'Ошибка':x.details.message,'Дата':historyDate(x.occurred_at)})));
  if(rows.length)table(body,rows);else{rejected.remove();if(!openIssues.length){const empty=el('p','document-no-issues');if(files.length)empty.append(documentStatusBadge('clean'));else empty.textContent='Нет загруженных документов.';panel.append(empty);}}
 }).catch(e=>{if(token===requestToken&&panel.isConnected)body.append(el('p','error',e.message));});
}
// Parent folders share one source table and one file-level diagnostics view.
const parentFolderKinds=new Set(['root','organization','field','well','lab_water','lab','lab_reports','lab_recipes','report','operations','operation','stage','workflow_group','workflow']);
function parentDocumentScope(n){
 const o=data.objects,kind=n.kind,global=['root','organization','field','well'].includes(kind);
 const fields=kind==='organization'?new Set(o.field.filter(f=>f.organization_id===n.row.id).map(f=>f.id)):null;
 const wells=new Set(o.well.filter(w=>kind==='root'||(kind==='organization'&&fields.has(w.field_id))||(kind==='field'&&w.field_id===n.row.id)||(!['root','organization','field'].includes(kind)&&w.id===(['report','operation','stage','workflow_group','workflow'].includes(kind)?n.row.well_id:n.row.id))).map(w=>w.id));
 const operations=new Map(o.operation.filter(op=>wells.has(op.well_id)).map(op=>[op.id,op]));
 const stages=global||['operations','operation','stage','workflow_group','workflow','lab_water'].includes(kind);
 const groupSections=kind==='workflow_group'?new Set(n.children.map(id=>nodes.get(id).section)):null;
 const stageMatch=f=>stages&&operations.has(f.operation_id)&&(!['operation','stage','workflow_group','workflow'].includes(kind)||f.operation_id===n.row.id)&&(!['stage','workflow_group','workflow'].includes(kind)||Number(f.stage)===Number(n.stage))&&(kind!=='workflow'||f.section===n.section)&&(kind!=='workflow_group'||groupSections.has(f.section))&&(kind!=='lab_water'||f.section==='water');
 const reports=o.report.filter(r=>wells.has(r.well_id)&&(global||['lab_water','lab','lab_reports','lab_recipes'].includes(kind)||kind==='report'&&r.id===n.row.id));
 const water=global||kind==='lab_water';
 const archive=kind==='lab_water'?'/api/wells/'+n.row.id+'/input-documents/archive':['lab','lab_reports'].includes(kind)?'/api/wells/'+n.row.id+'/lab-documents/archive':kind==='report'?'/api/reports/'+n.row.id+'/documents/archive':null;
 return {wells,operations,stageMatch,reports,water,archive};
}
function stageListedDocument(f,scope,token){
 const op=scope.operations.get(f.operation_id),leaf=(data.workflow_leaves?.[f.section]||[]).find(l=>l.key===f.leaf);
 return {name:f.original_name,section:leaf?.label||workflowSections[f.section]?.[0]||f.section,sub:op.operation_key+' · '+(Number(f.stage)?'Стадия № '+f.stage:'Общие документы'),url:'/api/stage-files/'+f.id,status:stageFileDocumentStatus(f),remove:{kind:'stage_file',id:f.id},detail:p=>stageDocumentIssues(p,f,token)};
}
async function downloadParentArchive(button,files){
 button.disabled=true;
 try{
  const items=files.map(f=>({kind:f.remove.kind,id:f.remove.id??f.remove.reportId,document_id:f.remove.documentId??null}));
  const r=await fetch('/api/documents/archive',jsonOpts('POST',{items}));
  if(!r.ok){const j=await r.json();throw Error(j.detail||'Не удалось скачать архив.');}
  const url=URL.createObjectURL(await r.blob()),a=el('a');a.href=url;a.download='Загруженные документы.zip';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);
 }catch(e){toast(e.message);}finally{button.disabled=false;}
}
function renderParentDocuments(panel,files,archive){
 panel.replaceChildren();
 const head=el('div','water-table-head');head.append(el('h3',null,'Загруженные документы · '+files.length+' файлов'));
 if(files.length){const b=el('button','water-download','Скачать загруженные файлы архивом');b.prepend(icon('file'));b.onclick=()=>downloadParentArchive(b,files);head.append(b);}
 panel.append(head);
 if(!files.length){panel.append(el('p','section-empty-message','Документы для этого раздела пока не загружены.'));return;}
 const wrap=el('div','tablewrap engineering-wrap'),t=el('table','engineering-table clean-engineering-table documents-table'),h=el('tr'),tb=el('tbody');
 for(const label of ['Файл','Раздел','Замечания','Действия'])h.append(el('th',null,label));const th=el('thead');th.append(h);t.append(th,tb);wrap.append(t);panel.append(wrap);
 for(const f of files){
  const tr=el('tr'),name=el('td'),section=el('td'),link=el('a','btn-link','Скачать'),del=el('button','danger','Удалить'),status=el('td'),action=el('td'),actions=el('div','document-row-actions');
  name.append(el('span','document-filename',f.name));section.append(el('div',null,f.section));if(f.sub)section.append(el('small','hint',f.sub));status.append(documentStatusBadge(f.status));
  link.href=f.url;link.download='';
  del.type='button';del.title='Удалить '+f.name;del.setAttribute('aria-label','Удалить '+f.name);
  del.onclick=async()=>{del.disabled=true;try{const done=await removeListedDocument(f);if(done){await load();toast(done.warning||'Файл удалён.');}}catch(e){toast(e.message);}finally{del.disabled=false;}};
  actions.append(link,del);action.append(actions);tr.append(name,section,status,action);tb.append(tr);
 }
}
async function parentDocumentsView(parent,n,token){
 const scope=parentDocumentScope(n),panel=el('section','panel water-panel input-documents-panel'+(['operation','operations','stage','workflow_group','workflow'].includes(n.kind)?' workflow-documents-panel':''));
 parent.append(panel);panel.append(el('p','sub','Загрузка исходных документов…'));
 try{
  const files=(data.objects.stage_files||[]).filter(scope.stageMatch).map(f=>stageListedDocument(f,scope,token));
  const recipes=n.kind==='lab_recipes',multiWell=scope.wells.size>1;
  const wellLabel=id=>multiWell?(displayLabel('well',data.objects.well.find(w=>w.id===id))+' · '):'';
  const waterWellIds=scope.water?[...scope.wells].filter(id=>n.kind==='lab_water'||(data.objects.water_registries||[]).some(r=>r.well_id===id)):[];
  const [water,lab]=await Promise.all([
   Promise.all(waterWellIds.map(id=>api('/api/water-history?well_id='+id))),
   Promise.all(scope.reports.map(async r=>({r,docs:await api('/api/reports/'+r.id+'/preview/documents'),pdf:recipes?null:await api('/api/reports/'+r.id+'/pdf')})))
  ]);
  if(token!==requestToken||!panel.isConnected)return;
  for(const f of water.flatMap(x=>x.files))files.push({name:f.original_name,section:'История исследований источников воды',sub:wellLabel(f.well_id).replace(/ · $/,''),url:'/api/water-history/'+f.id+'/original',status:registryDocumentStatus(f),remove:{kind:'water_registry_file',id:f.id},detail:p=>registryDocumentIssues(p,f)});
  for(const {r,docs,pdf} of lab){
   const sub=wellLabel(r.well_id)+displayLabel('report',r);
   for(const d of docs.documents.filter(d=>d.purpose!=='journal'&&(!recipes||['report','hydration','temperature','lab_series','sst','stability','recipe','recipe_1_0','recipe_2_2','combined','rcp'].includes(d.purpose)))){
    const st=documentStatus(d);
    files.push({name:d.original_name,section:purposeNames[d.purpose]||d.purpose,sub,url:'/api/imports/'+d.job_id+'/original',status:st,remove:{kind:'upload',id:d.job_id},detail:p=>{warningPanel(p,r.id,'documents',d,()=>token===requestToken&&p.isConnected,()=>load());const details=p.querySelector('details');if(details){details.classList.add('embedded-issues');details.open=true;}}});
   }
   if(pdf?.attached)files.push({name:pdf.name||'report.pdf',section:'Лабораторный отчёт PDF',sub,url:'/api/reports/'+r.id+'/pdf/view?download=true',status:'clean',remove:{kind:'pdf',reportId:r.id,documentId:pdf.document_id}});
  }
  files.sort((a,b)=>a.name.localeCompare(b.name,'ru')||a.sub.localeCompare(b.sub,'ru'));
  renderParentDocuments(panel,files,scope.archive);
  documentIssuesView(parent,n,files,token,scope);
 }catch(e){if(token===requestToken&&panel.isConnected){panel.replaceChildren(el('h3',null,'Загруженные документы'),el('p','error',e.message));const errors=el('section','panel document-issues-panel');errors.append(el('h3',null,'Ошибки и предупреждения'),el('p','error','Не удалось получить сведения о замечаниях.'));parent.append(errors);}}
}
