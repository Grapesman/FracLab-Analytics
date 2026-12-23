// Run from the project root with cat app/static/auto_import.js tests/auto_import_v0719.js | node
const state={checks:0};
function check(value,msg){if(!value)throw Error(msg);state.checks++;}
const controls={importwell:{value:'1'},iresult:{},ierror:{},importmodal:{querySelector:()=>({})}};
const $=id=>controls[id];
const data={objects:{well:[{id:1,field_id:2,number:'077'}],field:[{id:2,organization_id:3,name:'Field'}],
 organization:[{id:3,name:'Org'}],operation:[],report:[{id:4,well_id:1,report_date:'2026-01-10',report_number:'Jan'}]}};
const displayLabel=()=> 'Jan · 2026-01-10';
const item=name=>({file:{name}});
const lab={...item('2025-05-10__hydration.xlsx'),detect:{kind:'lab',passport:{}},purpose:'hydration'};
let queue=[lab],bundleCheck=null,checked=false,mode='auto',calls=[];
autoSetRoute(lab);
check(!lab.route,'undated series must stay unassigned');
lab.detect.passport={test_date:'2025-05-10'};
autoSetRoute(lab);check(!lab.route,'date mismatch');
lab.detect.passport={report_number:'Jan',test_date:'2026-01-10'};
autoSetRoute(lab);check(lab.route==='report:4','exact report');
lab.detect.passport.client='Other';
autoSetRoute(lab);check(!lab.route,'wrong client');
check(!autoRoutes({detect:{kind:'water',locations:[['Other','Field']]}}).length,'wrong water location');
check(autoRoutes({detect:{kind:'water',locations:[['Org','Field']]}}).length===1,'water location');
const pdf={...item('unknown.pdf'),pdf:true,detect:{kind:'original'}};
autoSetRoute(pdf);check(!pdf.route,'ambiguous PDF');
const FormData=class{append(){}};
function configureImport(v){mode=v;}
async function api(url){
 calls.push(url);
 if(url.includes('bundle/check'))return {well:'DEMO-077',total:64,existing:state.exists};
 if(url.includes('water-history'))return {};
 throw Error(url);
}
(async()=>{
 queue=[pdf,{...item('water.xlsx'),detect:{kind:'water'},route:'water'}];
 await runAutoImport();
 check(queue[1].done&&!pdf.done&&calls.length===1,'partial save');
 controls.importwell.value='';
 queue=[item('demo.zip'),pdf];await runAutoImport();
 check(calls.length===1&&controls.ierror.textContent,'mixed ZIP');
 queue=[item('demo.zip')];await runAutoImport();
 check(mode==='bundle'&&checked&&calls.length===2,'zip preview without well');
 queue=[item('demo_frac_design.xlsx'),item('demo_077_water_history.xlsx'),...Array.from({length:62},(_,i)=>item(i+'.pdf'))];
 state.exists=true;mode='auto';await runAutoImport();
 check(mode==='bundle'&&!checked&&calls.length===3&&calls[2].endsWith('/check'),'duplicate preview only');
 state.ok=true;
})().catch(e=>{state.error=String(e);if(typeof process!=='undefined'){console.error(e);process.exitCode=1;}});
