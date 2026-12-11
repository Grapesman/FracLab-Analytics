"""Preview analytics: only explicitly associated, count-consistent STAGING records."""
from collections import defaultdict
from hashlib import sha256
import json
from datetime import date
from math import isfinite
import re
from sqlalchemy import select, func
from . import schema as s
from .db import engine
from app.imports.validate import norm

FIELDS={'elapsed_min':'Время, мин','viscosity_mpas':'Вязкость, сП','sample_temp_c':'Температура образца, °C','shear_rate_s_inv':'Скорость сдвига, с⁻¹','pressure_psi':'Давление, psi','rotor_rpm':'Ротор, об/мин','shear_stress_pa':'Напряжение сдвига, Па','lower_mpas':'Нижняя граница, сП','upper_mpas':'Верхняя граница, сП','n_prime':'n′','r_squared':'R²','temp_c':'Температура, °C','viscosity_100':'Вязкость при 100 с⁻¹, сП','viscosity_40':'Вязкость при 40 с⁻¹, сП','viscosity_170':'Вязкость при 170 с⁻¹, сП','viscosity_raw':'Вязкость (исх.)','temperature_raw':'Температура (исх.)','shear_rate_raw':'Скорость сдвига (исх.)','speed_raw':'Скорость ротора (исх.)','torque_percent':'Момент, %','shear_stress_raw':'Напряжение сдвига (исх.)','bath_temp_c':'Температура термостата, °C','kv_raw':'Kv (исх.)','k_prime_raw':'K′ (исх.)','k_slot_raw':'K′ Slot (исх.)','pv_raw':'PV (исх.)','yp_raw':'YP (исх.)','fann_dial_raw':'Показание Fann (исх.)','bath_temperature_raw':'Температура термостата (исх.)','pressure_raw':'Давление (исх.)','ramp_no':'Этап','cycle_no':'Цикл','ramp_step_no':'Шаг'}
TARGETS={'grace_detail','grace_fit','brookfield','normalized_measurement','hydration_curve','temperature_curve','water','report_passport'}
STABILITY={'stability','recipe','recipe_1_0','recipe_2_2','combined'}

def series_id(s):
    return sha256(json.dumps([s['job_id'],s['target'],s['sheet'],s['label'],s.get('header')],ensure_ascii=False).encode()).hexdigest()

def number(v):return isinstance(v,(float,int)) and not isinstance(v,bool) and isfinite(v)
def interval_minutes(v):
    # Explicit UI confirmation of MM:SS.s interpretation is required before using this.
    if not isinstance(v,str):return None
    m=re.fullmatch(r'(\d+):([0-5]\d(?:\.\d+)?)',v.strip())
    if not m:return None
    t=int(m[1])+float(m[2])/60
    return t if t>0 and isfinite(t) else None

def brookfield(rows):
    """Only called after user's confirmation of viscosity, temperature, shear and interval units."""
    elapsed=0;out=[]
    for r in rows:
        v=r['values'];dt=interval_minutes(v.get('interval'))
        if dt is None:return None
        elapsed+=dt
        out.append({**r,'values':{**v,'elapsed_min':elapsed,'viscosity_mpas':v.get('viscosity_raw'),'sample_temp_c':v.get('temperature_raw'),'shear_rate_s_inv':v.get('shear_rate_raw')}})
    return out

def at_time(rows,t):
    points=sorted((r['values']['elapsed_min'],r['values']['viscosity_mpas']) for r in rows if number(r['values'].get('elapsed_min')) and number(r['values'].get('viscosity_mpas')))
    if len({x for x,y in points})!=len(points):return None
    for x,y in points:
        if x==t:return (y,'измерено')
    for (x,y),(xx,yy) in zip(points,points[1:]):
        if x<t<xx:return (y+(yy-y)*(t-x)/(xx-x),'линейная интерполяция')
    return None

def breakdown(rows,threshold,hold):
    """First sustained crossing after viscosity has exceeded threshold; no extrapolation."""
    p=[(r['values'].get('elapsed_min'),r['values'].get('viscosity_mpas')) for r in rows]
    if any(not number(x) or not number(y) for x,y in p) or any(b[0]<=a[0] for a,b in zip(p,p[1:])):return None
    for i,((x,y),(xx,yy)) in enumerate(zip(p,p[1:])):
        if y>threshold>=yy:
            cross=x+(xx-x)*(y-threshold)/(y-yy)
            for tx,ty in p[i+1:]:
                if ty>threshold:break
                if tx-cross>=hold:return cross
    return None

def load(field_id=None,report_id=None):
    a,j,u,t,rr,ww,ff=s.job_assignment,s.import_job,s.document_upload,s.candidate,s.lab_report,s.well,s.field
    with engine().connect().execution_options(isolation_level="REPEATABLE READ") as c:
        q=select(a.c.job_id,a.c.purpose,j.c.status,u.c.original_name,rr.c.id.label('report_id'),rr.c.report_date,rr.c.report_number,ww.c.number.label('well'),ff.c.name.label('field')).select_from(a).join(j,j.c.id==a.c.job_id).join(u,u.c.id==j.c.upload_id).join(rr,rr.c.id==a.c.report_id).join(ww,ww.c.id==rr.c.well_id).join(ff,ff.c.id==ww.c.field_id).where(a.c.confirmed.is_(True))
        if report_id:q=q.where(rr.c.id==report_id)
        if field_id:q=q.where(ff.c.id==field_id)
        jobs=c.execute(q.order_by(a.c.job_id).limit(301)).mappings().all()
        if len(jobs)>300:raise ValueError('Слишком много загрузок. Уточните фильтр.')
        notes=[];series=[];waters=[];total=0
        for job in jobs:
            jid=job['job_id'];p=t.c.job_id==jid
            summary=c.execute(select(t.c.value).where(p,t.c.target=='summary')).scalars().first()
            actual=c.execute(select(func.count()).select_from(t).where(p,t.c.target.not_in(['summary','raw_sheet_row','validation_issue']))).scalar_one()
            if not summary or summary.get('candidates')!=actual or job['status']!='validated':
                notes.append(f'Загрузка № {jid}: исключена из графиков (ошибки или расхождение количества записей).');continue
            groups=defaultdict(list);passport={};passport_conflict=set();water=[]
            rows=c.execute(select(t.c.value).where(p,t.c.target.in_(TARGETS)).order_by(t.c.id)).scalars()
            for r in rows:
                total+=1
                if total>100000:raise ValueError('Более 100 000 строк. Выберите один отчёт или месторождение.')
                if r.get('status')=='error':continue
                v=r.get('values',{});target=r['target']
                if target=='report_passport':
                    for k,val in v.items():
                        if k in passport and passport[k]!=val:passport_conflict.add(k)
                        passport[k]=val
                elif target=='water':water.append(r)
                else:
                    headers=[b['header'] for b in summary.get('blocks',[]) if b.get('type')==target and b.get('sheet')==r['sheet'] and b.get('header',0)<r['row']]
                    groups[(target,r['sheet'],v.get('series',''),max(headers,default=None))].append(r)
            meta={**dict(job),'report_date':str(job['report_date']) if job['report_date'] else None}
            for (target,sheet,label,header),rows in groups.items():
                series.append({**meta,'target':target,'sheet':sheet,'label':label,'header':header,'rows':rows})
            if passport_conflict & {'sample_date','water_source'}:
                notes.append(f'Загрузка № {jid}: противоречивый паспорт пробы воды, минерализация исключена.');water=[]
            for r in water if job['purpose']=='report' else []:
                v=r['values']
                if norm(v.get('name')) in ('общаяминерализация','минерализация') and norm(v.get('unit')) in ('мг/л','мг/дм3') and v.get('comparator')=='=' and number(v.get('value')):
                    waters.append({**meta,'date':passport.get('sample_date'),'source':passport.get('water_source'),'value':v['value'],'sheet':r['sheet'],'row':r['row']})
        return {'series':series,'water':waters,'notes':notes,'fields':FIELDS}

def build(data,kind,confirmed_brookfield=False,threshold=None,hold=None,x=None,y=None,selected=None,source=None,shear=None,custom_mode="scatter"):
    notes=list(data['notes']);out=[];records=[]
    def add(label,points,axis='left',mode='line',group=None):
        if points:out.append({'label':label,'points':points,'axis':axis,'mode':mode,'group':group})
    def label(s):return f"скв. {s['well']} / отчёт {s['report_number']} · {s['original_name']} · {s['sheet']}"+(f" · {s['label']}" if s['label'] else '')+f" · загрузка №{s['job_id']}"+(f" / заголовок {s['header']}" if s.get('header') else '')
    def xy(rows,x,y):return [[r['values'][x],r['values'][y],r['row']] for r in rows if number(r['values'].get(x)) and number(r['values'].get(y))]
    series=[]
    for i,s in enumerate(data['series']):
        if selected is not None and series_id(s) not in selected:continue
        rows=s['rows'];raw=s['target']=='brookfield'
        if raw and confirmed_brookfield:
            converted=brookfield(rows)
            if converted is not None:rows=converted
            else:notes.append(f"{label(s)}: интервал не распознан, временная шкала недоступна.")
        series.append((i,s,rows))
    if kind!='season' and len(series)>100:raise ValueError('Выберите не более 100 серий для одного графика.')
    axes=['Время, мин','Вязкость, сП','Температура, °C','Скорость сдвига, с⁻¹']
    if kind=='season':
        axes=['Дата отбора пробы','Минерализация, мг/л',None,None]
        for w in data['water']:
            if not w['date'] or not w['source']:notes.append('Минерализация без даты отбора или источника воды исключена.');continue
            if source and w['source']!=source:continue
            try:month=date.fromisoformat(w['date']).month
            except (TypeError,ValueError):notes.append('Некорректная дата отбора пробы исключена.');continue
            season=('Зима' if month in (12,1,2) else 'Весна' if month<=5 else 'Лето' if month<=8 else 'Осень')
            records.append({**w,'season':season})
        if len({w['season'] for w in records})<2:notes.append('Для оценки сезонности нужны пробы как минимум за два сезона; отдельные точки не подтверждают сезонную закономерность.')
        for key in sorted({(w['field'],w['source']) for w in records}):
            pts=sorted([[w['date'],w['value'],w['row']] for w in records if (w['field'],w['source'])==key]);add(' / '.join(key),pts,mode='scatter')
    elif kind=='mineral_hydration':
        axes=['Минерализация, мг/л','Вязкость на 20-й минуте, сП',None,None]
        for i,s,rows in series:
            if s['target']!='hydration_curve' or s['purpose'] not in ('report','lab_series','hydration'):continue
            if any(r['values'].get('context_unverified') for r in rows):notes.append(f'{label(s)}: принадлежность вспомогательной кривой пробе воды не подтверждена.');continue
            matches=[w for w in data['water'] if w['report_id']==s['report_id'] and w['date'] and w['source'] and (not source or w['source']==source)]
            if len(matches)!=1:notes.append(f'{label(s)}: требуется ровно одна однозначная проба воды.');continue
            v=at_time(rows,20)
            if v is None:continue
            w=matches[0];records.append({'series':label(s),'mineralization':w['value'],'viscosity_20':v[0],'method':v[1],'source':w['source'],'report_id':s['report_id']})
            add(label(s),[[w['value'],v[0],v[1]]],mode='scatter',group=i)
        notes.append('Сравнивайте только одинаковые рецептуры, температуру и режим сдвига; корреляция не доказывает причинность.')
    elif kind=='breakdown':
        axes=['Рецептура / испытание','Время распада, мин',None,None]
        if not number(shear) or shear<0:raise ValueError('Укажите скорость сдвига для сравнения распада.')
        if not number(threshold) or threshold<0 or not number(hold) or hold<=0:raise ValueError('Задайте порог вязкости ≥ 0 и время удержания > 0.')
        for i,s,rows in series:
            if s['purpose'] not in STABILITY or s['target'] not in ('grace_detail','brookfield','normalized_measurement'):continue
            # Evaluate contiguous runs at the requested shear rate; no crossing across regime changes.
            segments=[];segment=[]
            for r in rows:
                rate=r['values'].get('shear_rate_s_inv')
                if number(rate) and abs(rate-shear)<=1:
                    segment.append(r)
                elif segment:segments.append(segment);segment=[]
            if segment:segments.append(segment)
            candidates=[v for seg in segments if (v:=breakdown(seg,threshold,hold)) is not None]
            val=min(candidates) if candidates else None
            records.append({'series':label(s),'break_min':val,'threshold':threshold,'hold':hold,'shear':shear,'status':'Достигнут' if val is not None else 'Не подтверждён'})
            if val is not None:add(label(s),[[label(s),val,None]],mode='bar',group=i)
    else:
        if kind=='temperature':axes=['Температура, °C','Вязкость, сП',None,None]
        if kind=='custom':
            if x not in FIELDS or y not in FIELDS:raise ValueError('Выберите числовые оси.')
            axes=[FIELDS[x],FIELDS[y],None,None]
        for i,s,rows in series:
            target=s['target'];purpose=s['purpose'];name=label(s)
            if any(r['values'].get('context_unverified') for r in rows):notes.append(f'{name}: кривая из вспомогательного листа; проверьте принадлежность пробе.')
            if kind=='hydration' and ((target=='hydration_curve' and purpose in ('report','lab_series','hydration')) or (target in ('grace_detail','brookfield','normalized_measurement') and purpose=='hydration')):
                add(name,sorted(xy(rows,'elapsed_min','viscosity_mpas')),group=i)
                for f,l in [('lower_mpas','нижняя'),('upper_mpas','верхняя')]:add(name+' · '+l,sorted(xy(rows,'elapsed_min',f)),mode='dash',group=i)
            elif kind=='temperature' and target=='temperature_curve' and purpose in ('report','lab_series','temperature'):
                axes=['Температура, °C','Вязкость, сП',None,None];add(name,sorted(xy(rows,'sample_temp_c','viscosity_mpas')),group=i)
                for f,l in [('lower_mpas','нижняя'),('upper_mpas','верхняя')]:add(name+' · '+l,sorted(xy(rows,'sample_temp_c',f)),mode='dash',group=i)
            elif kind in ('stability','sst','rcp') and target in ('grace_detail','brookfield','normalized_measurement') and (purpose in STABILITY if kind=='stability' else purpose==kind):
                times=[r['values'].get('elapsed_min') for r in rows]
                if any(not number(t) for t in times) or any(b<a for a,b in zip(times,times[1:])):
                    notes.append(f'{name}: временная шкала отсутствует или сбрасывается, ряд исключён.');continue
                add(name,xy(rows,'elapsed_min','viscosity_mpas'),group=i)
                add(name+' · температура',xy(rows,'elapsed_min','sample_temp_c'),axis='right',group=i)
                if kind in ('sst','rcp'):add(name+' · скорость сдвига',xy(rows,'elapsed_min','shear_rate_s_inv'),axis='shear',mode='step',group=i)
            elif kind=='custom':
                if x not in FIELDS or y not in FIELDS:raise ValueError('Выберите числовые оси.')
                axes=[FIELDS[x],FIELDS[y],None,None];add(name,sorted(xy(rows,x,y)) if custom_mode=='line' else xy(rows,x,y),mode=custom_mode,group=i)
        if kind in ('stability','sst','rcp') and not confirmed_brookfield:notes.append('Brookfield: для временных кривых подтвердите единицы и интервал измерений либо используйте исходные величины в произвольном графике.')
        if kind in ('hydration','temperature') and not out:notes.append('Требуются нормализованные таблицы либо распознанные ссылки встроенных графиков. Старые вспомогательные листы могут не распознаться.')
    if kind=='breakdown':notes.append('Распад: первое снижение ниже порога после превышения, линейная интерполяция пересечения, удержание подтверждается последовательными измерениями при выбранном сдвиге. Непрерывность между замерами не измеряется.')
    if kind=='breakdown' and not confirmed_brookfield:notes.append('Brookfield: для расчёта распада сначала подтвердите единицы и интервал.')
    if not out:notes.append('Нет подходящих данных для выбранного графика. Проверьте назначение, привязку, единицы и журнал ошибок.')
    return {'axes':axes,'curves':out,'records':records,'notes':list(dict.fromkeys(notes)),'catalog':[{'id':series_id(s),'label':label(s),'purpose':s['purpose'],'report_id':s['report_id'],'target':s['target'],'fields':sorted({k for r in s['rows'] for k,v in r['values'].items() if k in FIELDS and number(v)})} for i,s in enumerate(data['series'])],'fields':FIELDS}
