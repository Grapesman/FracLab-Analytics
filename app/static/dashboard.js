'use strict';
// The same node IDs, icons, statuses and navigation as the sidebar.
const dashboardDB=(()=>{
 let active=false,restore=false,overview=false;
 const choices=new Map();
 const kids=n=>(n?.children||[]).map(id=>nodes.get(id)).filter(Boolean);
 function remember(n){if(n?.parent)choices.set(n.parent,n.id);}
 function pick(parent,options,preferred){
  return options.find(n=>n.id===choices.get(parent.id))||options.find(n=>n.kind===preferred)||options[0];
 }
 function close(){
  if(!active)return;
  active=false;
  $('dashboard').setAttribute('aria-pressed','false');
  if(restore&&$('sidebar').classList.contains('hidden-panel'))$('toggle').click();
 }
 function open(){
  if(active){close();select(selected);return;}
  if(!nodes.has('root'))return;
  for(const n of ancestors(selected))remember(n);
  restore=!$('sidebar').classList.contains('hidden-panel');
  if(restore)$('toggle').click();
  active=true;
  $('dashboard').setAttribute('aria-pressed','true');
  draw();
 }
 function link(n,action,chosen=false,arrow=false){
  const btn=el('button','map-item'+(chosen?' map-current':'')+(n.sectionState?' section-'+n.sectionState:''));
  btn.type='button';
  btn.append(icon(n.ico),el('span','map-text',n.label));
  appendSectionMarker(btn,n);
  if(arrow)btn.append(el('span','map-next','›'));
  if(chosen)btn.setAttribute('aria-current','true');
  btn.title=[n.label,sectionTitle(n)].filter(Boolean).join(' · ');
  btn.onclick=action||(()=>select(n.id));
  return btn;
 }
 function picker(host,parent,options,title,ico,preferred){
  if(!parent||!options.length)return null;
  const n=pick(parent,options,preferred);
  remember(n);
  const label=el('label','map-pick'),box=el('select');
  box.setAttribute('aria-label',title);
  for(const item of options)box.append(new Option(item.label,item.id));
  box.value=n.id;
  box.onchange=()=>{selected=box.value;remember(nodes.get(box.value));draw();};
  label.append(icon(ico),el('span',null,title),box);host.append(label);
  return n;
 }
 function panel(host,index,title){
  const p=el('section','map-panel'),h=el('h3');
  h.append(el('span','map-index','0'+index),el('span',null,title));p.append(h);host.append(p);return p;
 }
 function outline(n){
  if(!n.children.length)return link(n);
  const d=el('details'),s=el('summary');
  const title=link(n,event=>{event?.preventDefault();select(n.id);});
  s.append(title);d.append(s);
  d.ontoggle=()=>{
   if(!d.open||d.childElementCount>1)return;
   for(const child of kids(n))d.append(outline(child));
  };
  return d;
 }
 function draw(){
  if(!active)return;
  ++requestToken;
  const root=nodes.get('root'),main=document.querySelector('main'),host=el('div','db-map');
  main.scrollTop=0;
  $('content').replaceChildren(host);
  $('selection').textContent='Dashboard DB';
  $('crumb').textContent='База данных ГРП / Dashboard DB';
  const heading=el('div','map-heading'),mode=el('button',null,overview?'По разделам':'Обзор всей структуры');
  mode.onclick=()=>{overview=!overview;draw();};
  heading.append(el('h2',null,'Карта базы данных'),mode);host.append(heading);
  const path=el('div','map-path');path.append(link(root));host.append(path);
  const org=picker(path,root,kids(root).filter(n=>n.kind==='organization'),'Дочернее общество','building');
  const field=picker(path,org,kids(org),'Месторождение','folder');
  const well=picker(path,field,kids(field),'Скважина','folder');
  const base=well||field||org||root;
  const previous=ancestors(selected);
  if(!previous.some(n=>n.id===base.id)||base.kind==='root')selected=base.id;
  if(!$('sidebar').classList.contains('hidden-panel'))renderTree();
  mode.disabled=!well;
  const grid=el('div',overview?'map-overview':'map-columns');
  if(!well){
   const empty=el('div','map-path');
   empty.append(el('span',null,org?(field?'В месторождении нет скважин.':'В обществе нет месторождений.'):'Нет дочерних обществ.'),link(base));
   host.append(empty);
  }else if(overview){
   host.append(grid);
   const expand=el('button',null,'Развернуть всё');
   heading.insertBefore(expand,mode);
   expand.onclick=()=>{
    const show=expand.textContent==='Развернуть всё';
    function toggleAll(box){
     for(const child of box.children){
      if(child.tagName==='DETAILS'){
       child.open=show;
       if(show)child.ontoggle();
      }
      if(child.tagName==='DETAILS'||child.tagName==='SECTION')toggleAll(child);
     }
    }
    toggleAll(grid);
    expand.textContent=show?'Свернуть всё':'Развернуть всё';
   };
   for(const n of kids(well)){
    const col=el('section','map-panel');
    col.append(link(n));
    for(const child of kids(n))col.append(outline(child));
    grid.append(col);
   }
  }else{
   host.append(grid);
   const branches=kids(well),branch=pick(well,branches,'operations');
   const left=panel(grid,1,'Разделы скважины');
   for(const n of branches)left.append(link(n,n.children.length?()=>{remember(n);draw();}:null,n===branch&&!!n.children.length,!!n.children.length));
   if(branch?.children.length){
   const mid=panel(grid,2,branch.kind==='operations'?'Операция и стадия':'Подразделы');
   let parent=branch;
   if(branch.kind==='operations'){
    const op=picker(mid,branch,kids(branch),'Операция ГРП','operations');
    const stage=picker(mid,op,kids(op),'Стадия','stage');
    parent=stage||op||branch;
    if(op){
     const go=link(op);go.querySelector('.map-text').textContent='Открыть операцию и документы';go.classList.add('map-open');mid.append(go);
    }
   }
   const rows=kids(parent),current=rows.find(n=>n.id===choices.get(parent.id))||rows.find(n=>n.section==='main')||rows[0];
   for(const n of rows)mid.append(link(n,n.children.length?()=>{remember(n);draw();}:null,n===current&&!!n.children.length,!!n.children.length));
   const entries=kids(current);
   if(entries.length){
    const right=panel(grid,3,current.label);
    const heading=right.children[0];
    const title=link(current);
    title.classList.add('map-title');
    heading.replaceChildren(heading.children[0],title);
    for(const n of entries)right.append(outline(n));
   }else{
    grid.classList.add('map-two');
    const heading=mid.children[0];
    const title=link(parent);
    title.classList.add('map-title');
    heading.replaceChildren(heading.children[0],title);
   }
   }else grid.classList.add('map-one');
  }
  const bottom=el('section','map-path map-global');bottom.append(el('b',null,'Общие разделы БД'));
  for(const n of kids(root))if(n.kind!=='organization')bottom.append(link(n));
  host.append(bottom);
 }
 return {open,close,draw,get active(){return active;}};
})();
document.getElementById('dashboard').onclick=dashboardDB.open;
for(const id of ['charts','dbmanage'])document.getElementById(id).addEventListener('click',dashboardDB.close,true);
