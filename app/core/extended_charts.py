"""Charts of validated source tables, scoped to a well/operation/stage.
No values are inferred from PDF, censored measurements or unnormalised channels.
"""
from collections import defaultdict
from datetime import date
from math import isfinite, log10
from statistics import mean
from sqlalchemy import select
from . import schema as s, water_registry as wr, stage_templates as st
from .db import engine

WATER_KINDS={'water_history','water_season'}
MEASURES=wr.MEASURES
PHASES={'injection':'Нагнетательный тест','mini':'Калибровочный тест','main':'Основной ГРП','design':'Дизайн','redesign':'Редизайн'}
# (sections, sheet, columns -> axes)
SPECS={
 'injection_pump':(('injection',),'Измерения',[(1,'left'),(2,'left'),(3,'right'),(6,'shear')]),
 'mini_pump':(('mini',),'Измерения',[(1,'left'),(2,'left'),(3,'right'),(6,'shear')]),
 'main_pump':(('main',),'Измерения',[(1,'left'),(2,'left'),(3,'right'),(5,'shear'),(6,'shear')]),
 'displacement':(('injection',),'Замещение',[(1,'left'),(2,'left'),(3,'right')]),
 'pump_volume':(('injection','mini','main'),'Измерения',[(4,'left'),(7,'right')]),
 'pump_chem':(('injection','mini','main'),'Подача реагентов во времени',[(2,'left')]),
 'pump_chem_volume':(('injection','mini','main'),'Подача реагентов во времени',[(3,'left')]),
 'pressure_falloff':(('injection','mini'),'Кривые анализа давления',[(1,'left'),(2,'right')]),
 'design_volume':(('design','redesign'),'Программа закачки',[(3,'left')]),
 'design_concentration':(('design','redesign'),'Программа закачки',[(5,'left')]),
 'plan_fact_volume':(('main',),'Программа план-факт',[(3,'left'),(4,'left')]),
 'plan_fact_concentration':(('main',),'Программа план-факт',[(5,'left'),(6,'left')]),
 'redesign_fact_volume':(('comparison',),'Программа редизайн-факт',[(2,'left'),(3,'left')]),
 'redesign_fact_concentration':(('comparison',),'Программа редизайн-факт',[(4,'left'),(5,'left')]),
 'fracture_width':(('design','redesign','main'),'Профили трещины',[(1,'left'),(2,'left')]),
 'fracture_conductivity':(('design','redesign','main'),'Профили трещины',[(3,'left')]),
 'fracture_height':(('design','redesign','main'),'Профили трещины',[(4,'left')]),
 'fracture_growth':(('design','redesign','main'),'Развитие трещины',[(1,'left'),(2,'left'),(3,'right')]),
 'horner':(('injection','mini'),'Метод Хорнера',[(1,'left'),(2,'left')]),
 'pressure_correlation':(('main',),'Корреляция давлений',[(1,'left'),(2,'left'),(3,'left'),(4,'left'),(5,'right')]),
 'stress_profile':(('design','redesign','main'),'Профиль напряжений',[(1,'left'),(2,'right')]),
 'conductivity_map':(('design','redesign','main'),'Карта проводимости',[(2,'left')]),
 'survey':(('design',),'Инклинометрия',[(1,'left'),(2,'left'),(3,'right')]),
}
AXES={
 'injection_pump':['Время, мин','Давление, атм','Расход, м³/мин','Проппант, кг/м³'],
 'mini_pump':['Время, мин','Давление, атм','Расход, м³/мин','Проппант, кг/м³'],
 'main_pump':['Время, мин','Давление, атм','Расход, м³/мин','Проппант, кг/м³'],
 'displacement':['Время, мин','Давление, атм','Расход, м³/мин',None],
 'pump_volume':['Время, мин','Объём, м³','Масса проппанта, кг',None],
 'pump_chem':['Время, мин','Подача, л/мин',None,None],
 'pump_chem_volume':['Время, мин','Объём, л',None,None],
 'pressure_falloff':['Время после остановки, мин','Давление, атм','Производная давления, атм',None],
 'design_volume':['Шаг','Объём, м³',None,None],
 'design_concentration':['Шаг','Концентрация, кг/м³',None,None],
 'plan_fact_volume':['Шаг','Объём (единица исходной таблицы)',None,None],
 'plan_fact_concentration':['Шаг','Концентрация (единица исходной таблицы)',None,None],
 'redesign_fact_volume':['Шаг','Объём, м³',None,None],
 'redesign_fact_concentration':['Шаг','Концентрация, кг/м³',None,None],
 'fracture_width':['Расстояние от скважины, м','Ширина, мм',None,None],
 'fracture_conductivity':['Расстояние от скважины, м','Проводимость, мД·м',None,None],
 'fracture_height':['Расстояние от скважины, м','Высота, м',None,None],
 'fracture_growth':['Время, мин','Длина / высота, м','Ширина, мм',None],
 'horner':['lg отношения Хорнера','Давление, атм',None,None],
 'pressure_correlation':['Время, мин','Давление, атм','Расход, м³/мин',None],
 'stress_profile':['Глубина TVD, м','Напряжение, атм','Градиент, кПа/м',None],
 'conductivity_map':['Расстояние от скважины, м','Глубина TVD, м',None,None],
 'survey':['Измеренная глубина, м','Угол, °','Вертикальная глубина, м',None],
}
KINDS=WATER_KINDS|set(SPECS)

def within(day,lo,hi):
    return not (lo or hi) or bool(day and (not lo or day>=lo) and (not hi or day<=hi))
def finite(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v)
def result(axes,curves,records=None,notes=None):
    return dict(axes=axes,curves=curves,records=records or [],notes=notes or ([] if curves else ['Нет подходящих числовых данных для выбранного графика.']),catalog=[],fields={})

def water(kind,field_id=None,well_id=None,report_id=None,operation_id=None,water_parameter=None,date_from=None,date_to=None):
    parameter=water_parameter or MEASURES[3] # TDS
    if parameter not in MEASURES:raise ValueError('Неизвестный показатель воды.')
    f,w,field=s.water_registry_file,s.well,s.field
    q=select(f.c.id,f.c.rows,f.c.analysis,f.c.original_name,w.c.id.label('well_id'),w.c.number,field.c.name.label('field')).select_from(f).join(w,w.c.id==f.c.well_id).join(field,field.c.id==w.c.field_id)
    if field_id:q=q.where(field.c.id==field_id)
    if well_id:q=q.where(w.c.id==well_id)
    if report_id:q=q.where(w.c.id==select(s.lab_report.c.well_id).where(s.lab_report.c.id==report_id).scalar_subquery())
    if operation_id:q=q.where(w.c.id==select(s.frac_operation.c.well_id).where(s.frac_operation.c.id==operation_id).scalar_subquery())
    records=[];seen=set()
    with engine().connect() as c:
        for f in c.execute(q.order_by(f.c.id.desc())).mappings():
            if not f['analysis'].get('recognized') or f['analysis'].get('errors'):continue
            for r in f['rows']:
                try:day=date.fromisoformat(r['Дата отбора']);val=wr.interval(r.get(parameter,''),parameter=parameter)
                except (KeyError,ValueError,TypeError):continue
                if not within(day,date_from,date_to) or not val or val[0] is None or val[0]!=val[2] or not r.get('Источник'):continue
                key=(f['well_id'],r['Источник'],day,r.get('№ пробы'),str(val[0]))
                if key in seen:continue
                seen.add(key)
                records.append(dict(date=day.isoformat(),value=float(val[0]),source=r['Источник'],field=f['field'],well=f['number'],well_id=f['well_id'],original_name=f['original_name'],row=r.get('Строка'),sheet=r.get('Лист'),month=day.month,year=day.year))
    series=defaultdict(list)
    for r in records:series[(r['well_id'],r['field'],r['well'],r['source'],r['year'] if kind=='water_season' else None)].append(r)
    curves=[];latest={}
    for k in series:
        if k[-1]:latest[k[:-1]]=max(latest.get(k[:-1],0),k[-1])
    colors={}
    for key,rows in sorted(series.items()):
        group=colors.setdefault(key[:-1],len(colors));label=f'{key[1]} · скв. {key[2]} · {key[3]}'
        if kind=='water_season':
            months=defaultdict(list)
            for r in rows:months[r['month']].append(r)
            pts=[[m,round(mean(x['value'] for x in rr),8),f'{len(rr)} проб'] for m,rr in sorted(months.items())]
            label+=' · '+str(key[-1])
        else:pts=sorted([[r['date'],r['value'],f"{r['original_name']} / {r['sheet']}:{r['row']}"] for r in rows],key=lambda p:p[0])
        curves.append(dict(label=label,points=pts,axis='left',mode='line',group=group,history=kind=='water_season' and key[-1]!=latest[key[:-1]]))
    return result(['Месяц (1–12)' if kind=='water_season' else 'Дата отбора пробы',parameter,None,None],curves,records,
      ['Средние значения по месяцу, отдельно по году и источнику. Значения с < или > не подменяются числами.'] if curves and kind=='water_season' else None)

def operation(kind,field_id=None,well_id=None,operation_id=None,report_id=None,stage=None,date_from=None,date_to=None):
    sections,sheet,cols=SPECS[kind]
    f,ds,o,w,field=s.stage_file,s.operation_dataset,s.frac_operation,s.well,s.field
    q=select(f.c.id,f.c.section,f.c.stage,f.c.original_name,f.c.created_at,ds.c.payload,o.c.operation_key,o.c.operation_date,o.c.id.label('operation_id'),w.c.number,w.c.id.label('well_id'),field.c.name.label('field')).select_from(f).join(ds,ds.c.stage_file_id==f.c.id).join(o,o.c.id==f.c.operation_id).join(w,w.c.id==o.c.well_id).join(field,field.c.id==w.c.field_id).where(f.c.section.in_(sections))
    if field_id:q=q.where(field.c.id==field_id)
    if well_id:q=q.where(w.c.id==well_id)
    if operation_id:q=q.where(o.c.id==operation_id)
    if report_id:q=q.where(o.c.id==select(s.lab_report.c.operation_id).where(s.lab_report.c.id==report_id).scalar_subquery())
    if stage is not None:q=q.where(f.c.stage==stage)
    curves=[];records=[];groups={};notes=[]
    with engine().connect() as c:
        rows=c.execute(q.order_by(o.c.operation_date,f.c.created_at,f.c.id).limit(301)).mappings().all()
        if len(rows)>300:raise ValueError('Уточните скважину или операцию.')
    counts=defaultdict(int)
    latest={}
    def day_of(r):
        declared=r['payload'].get('measurement_date')
        return date.fromisoformat(declared) if declared else r['operation_date']
    def version(r):return (day_of(r) or date.min,r['created_at'])
    for r in rows:
        day=day_of(r)
        if not within(day,date_from,date_to):continue
        key=(r['operation_id'],r['stage'],r['section'])
        counts[key]+=1
        latest[key]=max(latest.get(key,version(r)),version(r))
    for r in rows:
        if not within(day_of(r),date_from,date_to):continue
        t=next((x for x in r['payload'].get('tables',[]) if x['name']==sheet),None)
        if not t:continue
        key=(r['operation_id'],r['stage'],r['section'])
        label=f"скв. {r['number']} · {r['operation_key']} · стадия {r['stage']} · {PHASES.get(r['section'],r['section'])} · {day_of(r) or 'без даты'}"
        if kind=='conductivity_map':
            # Each supplied coordinate stays discrete; no interpolation and no reconstruction of missing cells.
            pts=[[v[0],v[1],v[2],f"{r['original_name']} · {sheet}:{row['row']}"] for row in t['rows'] if len(v:=row['values'])>=3 and all(finite(x) for x in v[:3])]
            if pts:curves.append(dict(label=label,points=pts,axis='left',mode='heatmap',group=len(curves),history=version(r)<latest[key]))
            continue
        for col,axis in cols:
            if len(t['columns'])<=col:continue
            by=defaultdict(list)
            for row in t['rows']:
                v=row['values']
                if len(v)<=col or not finite(v[0]) or not finite(v[col]):continue
                group=v[1] if sheet=='Подача реагентов во времени' else v[2] if sheet=='Программа план-факт' else ''
                if kind=='horner' and v[0]<=0:continue
                by[group].append([log10(v[0]) if kind=='horner' else v[0],v[col],f"{r['original_name']} · {sheet}:{row['row']}"])
            for agent,pts in by.items():
                group=groups.setdefault((r['section'],col,agent),len(groups))
                historic=version(r)<latest[key]
                title=t['columns'][col]+(' · '+str(agent) if agent else '')
                brief=f"{title} ({PHASES.get(r['section'],r['section'])} · скв. {r['number']} · {r['operation_key']} · ст. {r['stage']} · {day_of(r) or 'без даты'})"
                curves.append(dict(legend=brief,metric=title,dimensions=[
                    PHASES.get(r['section'],r['section']),f"скв. {r['number']}",r['operation_key'],
                    f"ст. {r['stage']}",str(day_of(r) or 'без даты')],label=label+' · '+t['columns'][col]+(' · '+str(agent) if agent else '')+
                    (' · загр. '+str(r['created_at'])[:16] if historic or counts[key]>1 else ''),
                    points=sorted(pts,key=lambda p:p[0]),axis=axis,mode='line',group=group,history=historic))
    return result(AXES[kind],curves,notes=notes)
