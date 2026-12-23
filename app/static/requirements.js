'use strict';
async function requirementsView(parent,token){
 const section=el('section','panel'),status=el('p','sub','Загрузка справочника…');parent.append(section);section.append(status);
 try{
  const catalog=await api('/api/requirements');if(token!==requestToken)return;
  section.replaceChildren(el('h3',null,'Технические требования от 05.06.2023'));
  const tools=el('div','link-form'),select=el('select'),search=el('input');select.setAttribute('aria-label','Раздел требований');
  select.append(new Option('Все таблицы',''),...catalog.tables.map(t=>new Option((t.number?'Табл. '+t.number+' · ':'')+t.title,t.id)));
  search.placeholder='Поиск по требованиям';search.setAttribute('aria-label','Поиск по требованиям');
  tools.append(select,search);section.append(tools);
  const target=el('div','norm-tables');section.append(target);
  function show(){
   target.replaceChildren();let visible=0;const q=search.value.trim().toLocaleLowerCase('ru');
   for(const t of catalog.tables.filter(t=>!select.value||select.value===t.id)){
    const all=[t.title,...t.columns].join(' ').toLocaleLowerCase('ru').includes(q);
    const rows=t.rows.filter(r=>!q||all||r.join(' ').toLocaleLowerCase('ru').includes(q));if(!rows.length)continue;
    visible++;
    const card=el('section','norm-table');card.append(el('h3',null,(t.number?'Таблица '+t.number+' · ':'')+t.title),el('p','sub','Источник: '+catalog.source+' (ссылка будет добавлена)'));
    table(card,rows.map(r=>Object.fromEntries(t.columns.map((h,i)=>[h,r[i]]))));
    target.append(card);
   }
   if(!visible)target.append(el('p','empty','Ничего не найдено.'));
  }
  select.onchange=search.oninput=show;show();

 }catch(e){if(token===requestToken)status.textContent=e.message;}
}
const waterHeaders=['№ пробы','Заказчик','Дата отбора','Месторождение','Источник','Удельная плотность, г/мл','Температура, °C','pH','Общая минерализация (TDS), мг/л','Общая жесткость, мг/л','Бикарбонаты, мг/л','Хлориды, мг/л','Железо, мг/л','Сульфаты, мг/л','Выполнил','Комментарии','Лист','Строка'];
let waterSourceId=null;
function waterDownload(url,text){const a=el('a','water-download',text);a.href=url;a.download='';a.prepend(icon('file'));return a;}
function waterCheckDetails(target,a,preview=true){
 target.append(el('p','sub',(a.count||0)+' проб · '+(a.sheets||[]).length+' распознанных листа · '+(a.errors||0)+' ошибок · '+(a.warnings||0)+' предупреждений формата.'));
 if(a.sheets?.length)table(target,a.sheets.map(s=>({'Лист':s.name,'Строка заголовков':s.header_row,'Записей':s.count})));
 if(a.ignored_sheets?.length)target.append(el('p','hint','Листы без таблицы реестра: '+a.ignored_sheets.join(', ')));
 if(a.range_checks?.length)target.append(el('p','hint','Сравнение с диапазонами, записанными в самом Excel: '+a.outside+' результатов вне диапазона; '+a.uncertain+' с неопределённым соответствием. Это не заключение о пригодности воды.'));
 if(preview&&a.preview?.length){target.append(el('h4',null,'Первые распознанные строки'));table(target,a.preview.map(r=>Object.fromEntries(waterHeaders.slice(0,5).map(k=>[k,r[k]]))));}
 if(a.issues?.length){
  target.append(el('h4',null,'Ошибки и предупреждения структуры'));
  const detail=el('div');target.append(detail);
  function show(offset=0){detail.replaceChildren();table(detail,a.issues.slice(offset,offset+50).map(x=>({'Уровень':x.severity==='error'?'Ошибка':'Предупреждение','Лист':x.sheet??'—','Строка':x.row??'—','Параметр':x.parameter??'—','Описание':x.message})));cleanPager(detail,offset,a.issues.length,show);}
  show();
 }
}
function waterRanges(target,a,sheet){
 const scopes=(a?.sheets||[]).filter(s=>!sheet||s.name===sheet);
 if(!scopes.some(s=>Object.keys(s.ranges||{}).length))return;
 const details=el('details','mapping-block'),body=el('div');
 details.append(el('summary',null,'Допустимые диапазоны из Excel'),body);
 body.append(el('p','hint','Диапазоны сохранены из загруженного реестра. Не являются универсальными нормативами для всех объектов.'));
 for(const s of scopes){if(!Object.keys(s.ranges||{}).length)continue;body.append(el('h4',null,'Лист '+s.name));table(body,Object.entries(s.ranges).map(([k,v])=>({'Показатель':k,'Диапазон в исходном Excel':v})));for(const note of s.notes||[])body.append(el('p','hint',note));}
 target.append(details);
}
async function waterHistoryView(parent,n,token){
 const box=el('section','panel water-panel');parent.append(box);
 const body=el('div');box.append(body);const diagnostics=diagnosticsHost(parent);
 try{
  const {files}=await api('/api/water-history?well_id='+n.row.id);if(token!==requestToken)return;
  if(!files.length){body.append(el('p','section-empty-message','Для этой скважины реестры не загружены. Используйте «Импорт файлов». Старые реестры без привязки доступны в журнале загрузок.'));quietDiagnostics(diagnostics,false);return;}
  const selectedWater=files.some(f=>f.id===waterSourceId)?waterSourceId:files[0].id;
  const {head,picker,actions}=sourceHeader('Excel',files.map(f=>({key:f.id,name:f.original_name+(files.filter(x=>x.original_name===f.original_name).length>1?' · № '+f.id:''),title:f.original_name})),selectedWater);
  const link=waterDownload('','Скачать загруженный Excel'),remove=el('button','danger','Удалить файл');
  remove.title='Удалить выбранную загрузку реестра этой скважины. Другие загрузки не затрагиваются.';
  actions.append(link,remove);body.append(head);
  const target=el('div');body.append(target);
  let page=0;
  function selectedFile(){return files.find(v=>String(v.id)===picker.value);}
  function setFile(){
   const f=selectedFile();if(!f)return;waterSourceId=f.id;page=0;show();
  }
  remove.onclick=async()=>{try{if(await deleteRecordUI('water_registry_file',Number(picker.value))&&token===requestToken){waterSourceId=null;await load();select(n.id);}}catch(e){toast(e.message);}};
  function show(){
   const f=selectedFile();if(!f)return;const a=f.analysis||{};link.href='/api/water-history/'+f.id+'/original';
   const checks=new Map((a.range_checks||[]).map(x=>[JSON.stringify([x.sheet,x.row,x.parameter]),x]));
   const rows=f.rows;
   page=Math.min(page,Math.max(0,Math.ceil(rows.length/50)-1));target.replaceChildren();diagnostics.replaceChildren();
   if(a.recognized){waterRanges(target,a,'');}
   else if(!contentReviewed(f.content_review))target.append(el('p','integrity-warning','Файл загружен предыдущей версией. Для сохранения контрольных диапазонов и предупреждений повторно загрузите тот же оригинал через новое окно импорта. Записи не будут продублированы.'));
   const title=el('div','water-table-head');title.append(el('strong',null,'Результаты исследований воды'),el('span','hint',rows.length+' записей'));target.append(title);
   if(rows.length){
    const wrap=el('div','tablewrap engineering-wrap water-history-wrap'),t=el('table','engineering-table water-history-table'),th=el('thead'),hr=el('tr');
    for(const k of waterHeaders)hr.append(el('th',null,k));th.append(hr);t.append(th);const tb=el('tbody');
    for(const r of rows.slice(page*50,(page+1)*50)){
     const tr=el('tr');for(const k of waterHeaders){const cell=el('td',null,r[k]??''),result=checks.get(JSON.stringify([r['Лист'],r['Строка'],k]));
      if(result){cell.classList.add(result.status==='outside'?'water-outside':'water-uncertain');cell.title=(result.status==='outside'?'Вне диапазона Excel':'Недостаточно данных для соответствия')+': '+result.criterion;}
      tr.append(cell);}tb.append(tr);
    }
    t.append(tb);wrap.append(t);target.append(wrap);tablePlot.attach(wrap,()=>rows);cleanPager(target,page*50,rows.length,o=>{page=o/50;show();});
   }else target.append(el('p','empty','В выбранном реестре нет проб.'));
   const issueCount=(a.warnings||0)+(a.outside||0)+(a.uncertain||0),blocked=(a.errors||0)>0,reviewed=contentReviewed(f.content_review);
   if(!blocked&&((a.recognized&&!issueCount)||reviewed)){quietDiagnostics(diagnostics);return;}
   const details=el('details','water-issues '+(blocked?'blocked-issues':'pending-issues')),issueBody=el('div','water-issue-body');
   details.append(el('summary',null,'Ошибки и предупреждения · '+(blocked?'Ошибка':'Требуется проверка')),issueBody);diagnostics.append(details);
   if(a.recognized)waterCheckDetails(issueBody,a,false);
   if(!blocked)documentReviewActions(issueBody,'water_registry_file',f.id,f.document_id,f.content_review,async()=>{if(token===requestToken)await load();},a.recognized?'Подтвердите, что замечания и диапазоны исходного Excel проверены. Это не инженерное заключение о пригодности воды.':'Это реестр предыдущей версии. Для восстановления структурной диагностики повторно загрузите оригинал без дублирования.');

  }
  picker.onchange=setFile;setFile();
 }catch(e){if(token===requestToken)body.append(el('p','error',e.message));}
}
async function waterHistoryJournal(parent,token){
 const {files}=await api('/api/water-history');if(token!==requestToken||!files.length)return false;
 for(const f of files){
  const box=el('details','panel history-group');const summary=el('summary','history-summary'),heading=el('span','history-title');heading.append(el('strong',null,'Загрузка · реестр воды'),el('small',null,f.original_name));const meta=el('span','history-meta');meta.append(el('span',null,'Загрузка: '+historyDate(f.created_at)),el('span','history-ok',f.rows.length+' проб'));summary.append(heading,meta);box.append(summary);
  const row=el('div','history-file'),head=el('div','link-form'),name=el('strong',null,f.original_name+' · '+f.rows.length+' проб');
  head.append(icon('history'),name,el('span','hint',historyDate(f.created_at)),waterDownload('/api/water-history/'+f.id+'/original','Скачать оригинал'));row.append(head);
  if(f.well_id&&nodes.has(waterNode(f.well_id))){const b=el('button',null,'Открыть реестр');b.onclick=()=>{waterSourceId=f.id;select(waterNode(f.well_id));};row.append(el('p','hint',ancestors(waterNode(f.well_id)).slice(1,4).map(n=>n.label).join(' / ')),b);}
  else{const bar=el('div','link-form'),picker=el('select'),bind=el('button','primary','Привязать к скважине');fillWellPicker(picker);picker.setAttribute('aria-label','Скважина для '+f.original_name);bind.disabled=true;picker.onchange=()=>bind.disabled=!picker.value;bind.onclick=async()=>{if(!confirm('Привязать весь реестр «'+f.original_name+'» к выбранной скважине? Проверьте принадлежность проб.'))return;bind.disabled=true;try{await api('/api/water-history/'+f.id+'/well?well_id='+picker.value,{method:'PUT'});await load();waterSourceId=f.id;select(waterNode(picker.value));}catch(e){toast(e.message);bind.disabled=false;}};bar.append(picker,bind);row.append(el('p','hint','Без привязки (загрузка предыдущей версии). Данные сохранены.'),bar);}
  box.append(row);parent.append(box);
 }
 return true;
}
