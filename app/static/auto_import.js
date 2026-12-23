'use strict';
// Mixed-file import: read-only classification first; explicit destination for ambiguous sources.
function autoWellContext(){
 const w=data.objects.well.find(w=>String(w.id)===$('importwell').value);
 const f=w&&data.objects.field.find(f=>f.id===w.field_id),o=f&&data.objects.organization.find(o=>o.id===f.organization_id);
 return w&&{id:w.id,well:w.number,pad:w.pad||'',field:f.name,organization:o.name};
}
function autoPassportMatches(p,ctx){return ctx&&['client','field','well','pad'].every(k=>!p[k]||String(p[k])===String(ctx[k==='client'?'organization':k]));}
function waterMatches(d,ctx){
 return d.locations?.length===1&&d.locations[0][0]===ctx.organization&&d.locations[0][1]===ctx.field;
}
function autoRoutes(x){
 const ctx=autoWellContext(),d=x.detect;if(!ctx||!d)return [];
 const reports=data.objects.report.filter(r=>r.well_id===ctx.id);
 const ops=data.objects.operation.filter(o=>o.well_id===ctx.id);
 const options=[];
 const add=(value,label)=>options.push([value,label]);
 if(d.kind==='water'&&waterMatches(d,ctx))add('water','История исследований источников воды');
 else if(d.kind==='journal')add('journal','Журнал лабораторных испытаний');
 else if(d.kind==='operation'){
  const p=d.context;if(['organization','field','well','pad'].every(k=>String(p[k]||'')===String(ctx[k]||''))){
   for(const o of ops.filter(o=>o.operation_key===p.operation))add('operation:'+o.id+':'+p.stage+':'+d.section+':',''+displayLabel('operation',o)+' · '+(p.stage?'Стадия № '+p.stage:'Общие документы')+' · '+workflowSections[d.section][0]);
  }
 }else if(d.kind==='lab'){
  const p=d.passport||{};
  if(autoPassportMatches(p,ctx)){
   for(const r of reports.filter(r=>(!p.report_number||r.report_number===p.report_number)&&(!p.test_date||String(r.report_date)===p.test_date)))add('report:'+r.id,displayLabel('report',r));
   if(d.purpose==='report'&&p.report_number&&p.test_date&&p.client&&p.field&&p.well&&!options.length)add('newreport','Создать отчёт № '+p.report_number+' · '+p.test_date+' по паспорту');
  }
  if(!p.report_number&&!p.test_date&&autoPassportMatches(p,ctx))for(const y of queue.filter(y=>y!==x&&y.detect?.kind==='lab'&&y.detect?.purpose==='report'&&y.route==='newreport')){
   const p=y.detect.passport;add('fromfile:'+queue.indexOf(y),'Новый отчёт № '+p.report_number+' · '+p.test_date);
  }
 }else if(['original','unknown'].includes(d.kind)){
  if(x.pdf)for(const r of reports)add('pdf:'+r.id,'PDF · '+displayLabel('report',r));
  if(x.pdf)for(const y of queue.filter(y=>y.detect?.purpose==='report'&&y.route==='newreport'))add('pdffrom:'+queue.indexOf(y),'PDF · новый отчёт № '+y.detect.passport.report_number);
  // A stage and section are separate choices for ambiguous original files.
  add('manual-operation','Прикрепить к операции ГРП');
 }
 return options;
}
function demoCandidate(){
 if(queue.some(x=>x.done))return false;
 const names=queue.map(x=>x.file.name);
 return names.some(n=>/\.zip$/i.test(n)) ||
   ((names.includes('demo_077_water_history.xlsx')||names.includes('demo_0720_water_history.xlsx')) && names.includes('demo_frac_design.xlsx') && names.length>=62) ||
   (names.length===46 && names.includes('report.xlsx') && names.includes('demo_frac_design.xlsx'));
}
function autoSetRoute(x,opts=autoRoutes(x)){
 if(opts.some(([v])=>v===x.route))return;
 x.route='';
 const d=x.detect;
 if(d.kind==='lab'&&!d.passport?.report_number&&!d.passport?.test_date)return;
 if(opts.length===1&&opts[0][0]!=='manual-operation'&&d.kind!=='original')x.route=opts[0][0];
}
function routeProblem(x,ctx){
 if(!ctx)return 'Выберите скважину.';
 const d=x.detect,p=d.context||d.passport||{};
 if(d.kind==='water')return 'Проверьте заказчика и месторождение в реестре. Для ручной привязки используйте раздел «История исследований источников воды».';
 for(const [key,title] of [['organization','ДО'],['client','Заказчик'],['field','Месторождение'],['well','Скважина'],['pad','Куст']]){
  const value=ctx[key==='client'?'organization':key];
  if((p[key]||d.kind==='operation'&&key!=='client')&&String(p[key]||'')!==String(value||''))
   return title+' в файле «'+(p[key]||'—')+'», выбрано «'+(value||'—')+'». Измените объект загрузки.';
 }
 if(d.kind==='operation')return 'Для этой скважины создайте операцию «'+p.operation+'» и проверьте стадию № '+p.stage+'.';
 return 'Добавьте лабораторный отчёт с паспортом или выберите скважину с нужным отчётом.';
}
function autoComplete(x){
 if(x.done)return true;if(!x.detect||!x.route||x.failed||x.unsupported)return false;
 if(x.detect.kind==='lab'&&(!x.purpose||['auto','other'].includes(x.purpose)))return false;
 if(x.route==='manual-operation'&&(!x.opid||x.stage===undefined||x.stage===''||!x.section))return false;
 return true;
}
function autoChanged(){checked=false;drawAutoQueue();}
function drawAutoQueue(){
 const host=$('iqueue');host.replaceChildren();$('queuecount').textContent=queue.length?queue.filter(x=>x.done).length+' / '+queue.length+' сохранено':'Нет выбранных файлов';
 const ctx=autoWellContext();
 function selectBox(options,value,placeholder,change,disabled){const s=el('select');s.append(new Option(placeholder,''),...options.map(([v,l])=>new Option(l,v)));s.value=value??'';s.disabled=disabled;s.onchange=()=>change(s.value);return s;}
 for(const [i,x] of queue.entries()){
  const row=el('div','auto-row'),file=el('div'),dest=el('div','auto-route'),status=el('div','auto-status');
  file.append(el('strong','upload-name',x.file.name),el('p',x.failed?'error':'hint',x.status));
  if(x.detect?.kind==='invalid'&&!x.done)dest.append(el('p','error','Исправьте указанные данные и добавьте файл заново.'));
  else if(x.detect&&!x.done){
   const options=autoRoutes(x);autoSetRoute(x,options);dest.append(selectBox(options,x.route,'Выберите назначение',v=>{x.route=v;x.failed=false;autoChanged();},running));
   if(x.detect.kind==='lab'){
    if(options.length&&!x.route)dest.append(el('p','hint','Выберите отчёт по номеру и дате исследования.'));
    const p=purposeSelect(x.purpose);p.disabled=running||x.detect.purpose==='report';p.onchange=()=>{x.purpose=p.value;x.failed=false;autoChanged();};dest.append(p);
   }
   if(x.route==='manual-operation'){
    const ops=data.objects.operation.filter(o=>o.well_id===ctx?.id);
    dest.append(selectBox(ops.map(o=>[o.id,displayLabel('operation',o)]),x.opid,'Операция',v=>{x.opid=v;x.stage='';x.section='';x.leaf='';x.failed=false;autoChanged();},running));
    const stages=x.opid?[0,...new Set((data.objects.stages||[]).filter(s=>String(s.operation_id)===x.opid&&s.number>0).map(s=>s.number))]:[];
    dest.append(selectBox(stages.map(n=>[n,n?'Стадия № '+n:'Общие документы операции']),x.stage,'Стадия',v=>{x.stage=v;x.failed=false;autoChanged();},running));
    dest.append(selectBox(Object.entries(workflowSections).map(([v,[l]])=>[v,l]),x.section,'Раздел',v=>{x.section=v;x.leaf='';x.failed=false;autoChanged();},running));
    if(x.section)dest.append(selectBox((data.workflow_leaves?.[x.section]||[]).filter(l=>l.kind!=='documents').map(l=>[l.key,l.label]),x.leaf,'Весь раздел',v=>{x.leaf=v;x.failed=false;autoChanged();},running));
   }
   if(!options.length)dest.append(el('p','error',routeProblem(x,ctx)));
  }else if(x.done)dest.append(el('span','hint','Сохранено'));
  if(!x.done){const b=el('button',null,'×');b.disabled=running;b.setAttribute('aria-label','Убрать '+x.file.name);b.onclick=()=>{queue.splice(i,1);for(const y of queue)if(/^(fromfile|pdffrom):/.test(y.route||''))y.route='';checked=false;drawAutoQueue();};status.append(b);}
  if(!x.done&&!autoComplete(x))row.dataset.pending="1";
  row.append(file,dest,status);host.append(row);
 }
 const pending=queue.filter(x=>!x.done),detected=pending.every(x=>x.detect||x.failed||x.unsupported);
 const linkable=queue.filter(x=>!x.done&&x.detect?.kind==='lab'&&!x.detect.passport?.report_number&&!x.detect.passport?.test_date&&!x.route);
 if(linkable.length>1){
  const common=autoRoutes(linkable[0]).filter(([key])=>linkable.every(x=>autoRoutes(x).some(([v])=>v===key)));
  if(common.length){
   const bulk=selectBox(common,'','Назначить отчёт для '+linkable.length+' испытаний без привязки',v=>{
    if(!v)return;
    for(const x of linkable){x.route=v;x.failed=false;}
    autoChanged();
   },running);
   host.prepend(bulk);
  }
 }
 const candidate=demoCandidate(),ready=pending.filter(autoComplete).length;
 const button=$('istart');
 button.textContent=candidate?'Проверить комплект DEMO':!detected?'Распознать файлы':ready&&ready<pending.length?'Сохранить готовые ('+ready+')':'Сохранить файлы';
 button.disabled=running||!pending.length||(!candidate&&(!ctx||detected&&!ready));
 if(!candidate&&pending.length&&!ctx)$('queuecount').textContent='Выберите скважину для загрузки';
 else if(!candidate&&detected&&pending.length>ready){
  const jump=el('button',null,'Требуют проверки ('+(pending.length-ready)+') ↓');
  jump.type='button';jump.onclick=()=>host.querySelector('[data-pending]')?.scrollIntoView({block:'center'});
  $('queuecount').replaceChildren(jump);
 }
 for(const id of ['importorg','importfield','importwell','importmode','iclose','ifiles','pickfiles','opentemplates'])$(id).disabled=running||(['importorg','importfield','importwell'].includes(id)&&queue.some(x=>x.done));
}
async function runAutoImport(){
 if(queue.some(x=>x.done)&&queue.some(x=>/\.zip$/i.test(x.file.name))){
  $('ierror').textContent='Загрузите ZIP отдельно в новом окне импорта.';return;
 }
 if(demoCandidate()){
  if(queue.length>1&&queue.some(x=>/\.zip$/i.test(x.file.name))){
   $('ierror').textContent='Выберите только один ZIP с комплектом DEMO или уберите архив из списка.';return;
  }
  const form=new FormData();
  for(const x of queue)form.append('files',x.file);
  try{
   const result=await api('/api/workflow/bundle/check',{method:'POST',body:form});
   configureImport('bundle','all');
   bundleCheck=result;checked=!result.existing;
   $('iresult').textContent=result.existing?'Ветка '+result.well+' уже существует. Повторная загрузка заблокирована.':'Проверено '+result.total+' файлов. Будет создана отдельная скважина '+result.well+'. Проверьте распределение перед сохранением.';
   $('iresult').hidden=false;
   $('importmodal').querySelector('.import-body').scrollTop=0;
  }catch(e){$('ierror').textContent='Комплект DEMO не прошёл проверку. '+e.message;}
  return;
 }
 const ctx=autoWellContext(),pending=queue.filter(x=>!x.done);if(!ctx)return;
 if(pending.some(x=>!x.detect&&!x.failed&&!x.unsupported)){
  for(const x of pending.filter(x=>!x.detect&&!x.failed&&!x.unsupported)){
   try{const fd=new FormData();fd.append('file',x.file);x.detect=await api('/api/import-detect',{method:'POST',body:fd});x.purpose=x.detect.purpose||'auto';x.status=x.detect.message||('Распознано · '+(x.detect.rows??0)+' записей'+(x.detect.warnings?' · предупреждений '+x.detect.warnings:''));}catch(e){x.failed=true;x.status=e.message;}
  }
  // Resolve report destinations only after every passport has been inspected.
  for(const x of pending)if(x.detect?.purpose==='report')autoSetRoute(x);
  for(const x of pending)if(x.detect)autoSetRoute(x);
  $('iresult').textContent='Проверьте предложенные назначения. Неоднозначные документы укажите вручную. База пока не изменена.';$('iresult').hidden=false;return;
 }
 const ready=pending.filter(autoComplete);
 if(!ready.length)return;
 // Reports with explicit passports first, so other documents may reference them.
 const ordered=[...ready].sort((a,b)=>Number(b.route==='newreport')-Number(a.route==='newreport'));
 for(const x of ordered){
  try{
   let route=x.route;
   if(route.startsWith('fromfile:')||route.startsWith('pdffrom:')){
    const target=queue[Number(route.split(':')[1])];if(!target?.createdReport)throw Error('Сначала сохраните отчёт по паспорту.');route=(route.startsWith('pdffrom:')?'pdf:':'report:')+target.createdReport;
   }
   const fd=new FormData();fd.append('file',x.file);
   if(route==='water')await api('/api/water-history?well_id='+ctx.id,{method:'POST',body:fd});
   else if(route==='manual-operation'||route.startsWith('operation:')){
    let op,stage,section,leaf;if(route==='manual-operation'){op=x.opid;stage=x.stage;section=x.section;leaf=x.leaf||'';}else{[,op,stage,section,leaf]=route.split(':');}
    fd.append('stage',stage);fd.append('section',section);fd.append('leaf',leaf);
    await api('/api/wells/'+ctx.id+'/operations/'+op+'/files',{method:'POST',body:fd});
   }else if(route.startsWith('pdf:')){fd.append('replace','false');await api('/api/reports/'+route.split(':')[1]+'/pdf',{method:'POST',body:fd});}
   else{
    fd.append('purpose',route==='journal'?'journal':x.purpose);if(route==='journal')fd.append('journal_only','true');
    const stored=await api('/api/imports',{method:'POST',body:fd}),job=stored.job_id;if(!['validated','published'].includes(stored.status))throw Error('Excel не прошёл проверку.');
    if(route!=='journal'){
     let id=Number(route.split(':')[1]);
     if(route==='newreport'&&x.createdReport)id=x.createdReport;
     else if(route==='newreport'){const r=await postJSON('/api/imports/'+job+'/create-report',{confirmed:true});id=r.report_id;x.createdReport=id;}
     const a=await api('/api/imports/'+job+'/check-assignment',jsonOpts('POST',{report_id:id,purpose:x.purpose,confirmed:true,allow_passport_mismatch:false}));if(!a.ok||a.passport_warning)throw Error(a.passport_warning||'Проверка паспорта не пройдена.');
     await api('/api/imports/'+job+'/assignment',jsonOpts('PUT',{report_id:id,purpose:x.purpose,confirmed:true,preserve_existing:true,allow_passport_mismatch:false}));
    }
   }
   x.done=true;x.status='Сохранено';
  }catch(e){x.failed=true;x.status=e.message;}
 }
 $('iresult').textContent='Сохранено '+queue.filter(x=>x.done).length+' из '+queue.length+' файлов.'+(queue.some(x=>!x.done)?' Остальные файлы оставлены в списке.':'');$('iresult').hidden=false;
}
