"""Reproducible, isolated synthetic V0.7.17 package; no trust in external routing manifests."""
from datetime import date
from io import BytesIO
from math import cos, pi
from zipfile import ZipFile, ZIP_DEFLATED
import json
from openpyxl import Workbook, load_workbook
from . import stage_templates as st, water_registry as wr

EDITION='077'
CONTEXT=dict(organization='ДЕМО · FracLab 0.7.17',field='ДЕМО-месторождение',well='DEMO-077',
             pad='ДЕМО',operation='ДЕМО-ГРП-077',stage=1)
DATES=(date(2025,5,10),date(2025,9,10),date(2026,1,10))

def report_number(day,edition=EDITION):return f'DEMO-LAB-{edition}-'+day.isoformat()
def pdf(label):
    return st.demo_pdf(label,EDITION).replace(b'0.7.16',b'0.7.17')

NEW='0720'
def context(edition):
    if edition==EDITION:return CONTEXT
    if edition!=NEW:raise ValueError('Неизвестный комплект')
    return dict(CONTEXT,organization='ДЕМО · FracLab 0.7.20',well='DEMO-0720',operation='ДЕМО-ГРП-0720')

def dense_sheet(ws,key,index):
    from math import exp,sin
    ws.delete_rows(2,ws.max_row-1)
    scale=(.86,.94,1)[index]
    names={'sst':['SST'],'stability':['1,5+1,0','3,5+1,5'],'rcp':['RCP']}[key]
    for k,name in enumerate(names):
        for i in range({'sst':361,'stability':601,'rcp':217}[key]):
            t=i/(12 if key=='sst' else 6)
            temp=25+(34 if key=='sst' else 60)*(1-exp(-t/(1.6 if key=='sst' else 6)))
            shear=100
            if key=='sst':
                cycle=min(int(t//5),5)
                local=t-cycle*5
                shear=511 if cycle%2==0 else 100
                if cycle==0:v=34+128*(1-exp(-t/2))
                elif shear==100:v=405+(482+cycle*39)*(1-exp(-local/.52))+35*sin(5*t)+18*sin(16*t)
                else:v=148+280*exp(-local/.6)+8*sin(3*t)
            elif key=='stability':v=50+(1120+70*k)*exp(-t/(52-13*k))+265*exp(-t/3)+12*sin(t*1.6)
            else:v=28+965/(1+exp((t-21)/3.4))+144*sin(t*.4)*exp(-t/15)
            ws.append(['DEMO-0720 '+name,round(t,5),round(v*scale,2),round(temp,2),shear])

def lab(key,day,index,edition=EDITION):
    ctx=context(edition)
    name,payload=st._lab_demo(key,st.DEMO_EDITION,ctx)
    w=load_workbook(BytesIO(payload))
    scale=(.83,.93,1.08)[index]
    if key=='report':
        passport=w['Паспорт']
        for c,v in enumerate([ctx['organization'],ctx['field'],ctx['well'],ctx['pad'],report_number(day,edition),day,day,'ДЕМО-источник A',85],1):passport.cell(3,c,v)
        water=w['Состав воды']
        # One exact TDS value, linked by report passport to the measured curve.
        values=[('pH','ед. pH',round(6.7+index*.17,2),'='),('Минерализация','мг/л',[310,245,395][index],'='),
          ('Хлориды','мг/л',36+index*5,'='),('Железо общее','мг/л',.16+index*.03,'='),
          ('Общая жесткость','мг-экв/л',2.2+index*.2,'='),('Бикарбонаты','мг/л',115+index*12,'='),
          ('Сульфаты','мг/л',27+index*5,'='),('Температура','°C',[12,17,5][index],'='),
          ('Плотность','г/мл',round(1.001+index*.001,3),'='),('Кальций','мг/л',45+index*4,'=')]
        for r,v in enumerate(values,2):
            for c,x in enumerate(v,1):water.cell(r,c,x)
        recipes=w['Рецептуры']
        for i,row in enumerate([
          ['Линейный гель DEMO','Биоцид','ДЕМО-BIO','л/м3',.25,None,'D-BIO'],
          ['Сшитый гель DEMO','Биоцид','ДЕМО-BIO','л/м3',.25,None,'D-BIO'],
          ['Сшитый гель DEMO','Стабилизатор глин','ДЕМО-CLAY','л/м3',1.0,None,'D-CLAY']],9):
            for c,x in enumerate(row,1):recipes.cell(i,c,x)
    elif key=='journal':
        ws=w['Журнал']
        for i in range(12):
            d=DATES[i%3]; typ=['Гидратация','Стабильность','Сдвиг','RCP'][i%4]
            values=[f'DEMO-TEST-{edition}-{i+1:02d}',d,ctx['organization'],ctx['field'],ctx['well'],ctx['pad'],'ДЕМО',typ,85,30+i*3,45+i*5,60+i*2]
            for c,v in enumerate(values,1):ws.cell(i+3,c,v)
            for col in range(13,ws.max_column+1):
                h=str(ws.cell(2,col).value or '')
                if 'Время до' in h:ws.cell(i+3,col,30+i*3+col)
    else:
        ws=w.active
        # Keep identical recipe identifiers and independent timestamped test reports.
        for r in range(2,ws.max_row+1):
            if ws.cell(r,1).value is None:continue
            ws.cell(r,1).value=ws.cell(r,1).value.replace('DEMO-076',ctx['well'])
            for col in ([3,4,5] if key in ('hydration','temperature') else [3]):
                cell=ws.cell(r,col)
                if isinstance(cell.value,(int,float)):cell.value=round(cell.value*scale,2)
    if edition==NEW:
        if key in ('sst','stability','rcp'):dense_sheet(w.active,key,index)
        if key in ('temperature','hydration'):
            ws=w.active
            for r in range(2,19):
                v=ws.cell(r,3).value
                ws.cell(r,4).value=round(v-1.5,2)
                ws.cell(r,5).value=round(v+1.5,2)
                ws.cell(r+17,3).value=round(v+({6:2.1,13:-1.9}.get(r,0.3*((r%5)-2))),2)
    return st._bytes(w)

def sources(edition=EDITION):
    ctx=context(edition)
    out=[]
    def add(name,data,kind,section='',leaf='',purpose=None,day=None):
        out.append(dict(path='files/'+name,filename=name,data=data,kind=kind,section=section,leaf=leaf,purpose=purpose,
                        report_date=day.isoformat() if day else None))
    w=Workbook();ws=w.active;ws.title='ДЕМО · 2025–2026';ws.append(wr.HEADERS);st._style(ws,1);ws.freeze_panes='A2'
    for i in range(24):
        year=2025+i//12;month=i%12+1;season=cos(2*pi*(month-1)/12)
        for label,offset in [('A',0),('B',80)]:
            ws.append([f'D-W-{year}-{month:02d}-{label}',ctx['organization'],date(year,month,10),ctx['field'],'ДЕМО-источник '+label,
              round(1.001+offset*.00001+season*.001,4),round(14-10*season,1),round(7.05-.25*season+offset*.001,2),round(310+65*season+offset+i*2,1),
              round(140+25*season+offset/4,1),round(105+15*season,1),round(28+8*season+offset/8,1),
              round(.18+.05*season,3),round(32+6*season+offset/8,1),'ДЕМО','СИНТЕТИКА'])
    add(f'demo_{edition}_water_history.xlsx',st._bytes(w),'water')
    for index,day in enumerate(DATES):
        for key in ('report','hydration','temperature','sst','stability','rcp'):
            add(day.isoformat()+'__'+key+'.xlsx',lab(key,day,index,edition),'lab',purpose=key,day=day)
        add(day.isoformat()+'__laboratory_report.pdf',pdf('Synthetic laboratory report '+day.isoformat()),'lab_pdf',day=day)
    add(f'demo_{edition}_journal.xlsx',lab('journal',DATES[-1],2,edition),'lab',purpose='journal')
    for section in st.SECTIONS:
        name,raw=st.book(section,ctx,True)
        w=load_workbook(BytesIO(raw))
        w['Паспорт']['B11']=DATES[-1]
        if section=='redesign':
            ws=w['Изменения']
            if ws.max_row<11:
                vals=[x.value for x in ws[ws.max_row]];vals[0]='ДЕМО-параметр 10';ws.append(vals)
        if section=='field':
            # Real hierarchy is one stage, not ten nonexistent stages.
            ws=w['Статистика стадий'];ws.delete_rows(3,ws.max_row-2)
        add(name,st._bytes(w),'operation',section)
        if section=='main':
            for day,scale in [(date(2026,1,8),.86),(date(2026,1,9),.94)]:
                older=load_workbook(BytesIO(st._bytes(w)));older['Паспорт']['B11']=day
                for tab,cols in [('Измерения',[2,3,4,5,6,7,8,9]),('Подача реагентов во времени',[3,4]),('Профили трещины',[2,3,4,5]),('Развитие трещины',[2,3,4]),('Карта проводимости',[3]),('Корреляция давлений',[2,3,4,5,6])]:
                    for row in older[tab].iter_rows(min_row=2):
                        for i in cols:
                            if isinstance(row[i-1].value,(float,int)):row[i-1].value=round(row[i-1].value*scale,3)
                add(day.isoformat()+'__'+name,st._bytes(older),'operation',section)
        for leaf,name,label in st.DEMO_ORIGINALS.get(section,[]):
            add(name,pdf(label),'operation',section,leaf)
        if section in ('injection','mini','main'):
            rows=st.DEMO_DATA[section]['Измерения']
            text='Время\tДавление\tРасход\nмин\tатм\tм³/мин\n'+'\n'.join(f'{r[0]}\t{r[1]}\t{r[3]}' for r in rows)+'\n'
            add('demo_'+section+'_channels.txt',text.encode(),'operation',section,'Измерения')
    return out

def sources_with_common(edition=EDITION):
    items=sources(edition)
    for name,label,section,leaf in [
      ('demo_operation_program_general.pdf','Synthetic operation-wide programme','design','Параметры'),
      ('demo_operation_acceptance_general.pdf','Synthetic operation-wide acceptance act','acceptance','Акты')]:
        items.append(dict(path='files/'+name,filename=name,data=pdf(label),kind='operation',section=section,leaf=leaf,purpose=None,report_date=None,stage=0))
    return items

def archive(include_common=False,edition=EDITION):
    raw=BytesIO();items=sources_with_common(edition) if include_common else sources(edition)
    with ZipFile(raw,'w',ZIP_DEFLATED) as z:
        for x in items:z.writestr(x['path'],x['data'])
        z.writestr('manifest.json',json.dumps([{k:v for k,v in x.items() if k!='data'} for x in items],ensure_ascii=False,indent=2))
        z.writestr('README.txt',f"""СИНТЕТИКА · FracLab v0.7.{20 if edition==NEW else 18 if include_common else 17}. НЕ ДЛЯ ПРОИЗВОДСТВЕННЫХ РЕШЕНИЙ.
Импорт файлов → Все разделы · полный тестовый комплект → этот ZIP или все {len(items)} файлов из files/ → Проверить → Сохранить.
Создаётся отдельная скважина DEMO-{edition}, одна операция, стадия 1, три лабораторных отчёта {', '.join(d.isoformat() for d in DATES)}.
48 водных проб (два источника, 24 месяца), разные числовые кривые испытаний и профили трещины.
Общие документы операции при наличии приложены на уровне операции, не стадии.
Обязательные паспортные сведения — одна строка; статистика одной фактической стадии — одна строка.
PDF являются тестовыми вложениями, не подписанными отчётами; профили трещины — синтетические исходные числа, не результат реального расчёта.
""")
    return raw.getvalue()
