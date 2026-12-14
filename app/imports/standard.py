"""Normalized report parser; headers are matched by name, never fixed column coordinates."""
from .templates import PASSPORT, WATER, RECIPE
from .reader import Cell,address
import re

def marker(rows,tag):return any(c.value==tag for _,cells in rows for c in cells.values())

def is_report(sheets):return any(marker(rows,'GRP_REPORT_V1') for name,rows in sheets.items() if name.strip().casefold()=='паспорт')

def parse_report(res):
    from .validate import norm,rule,value,missing
    specs=[('Паспорт',PASSPORT,'report_passport'),('Состав воды',WATER,'water'),('Рецептуры',RECIPE,'recipe')]
    passports=[];mineral=[]
    for title,columns,target in specs:
        sh=next((x for x in res.sheets if norm(x)==norm(title)),None)
        if sh is None:res.issue(title,None,None,'missing_sheet','Отсутствует обязательный лист.');continue
        rows=res.sheets[sh];lookup={norm(h):(k,kind,req) for h,k,kind,req in columns};required={k for h,k,kind,req in columns if req};best=None
        for i,(rn,cells) in enumerate(rows):
            m={col:lookup[norm(c.value)] for col,c in cells.items() if norm(c.value) in lookup}
            if m and (best is None or len(m)>len(best[2])):best=(i,rn,m)
        if best is None:res.issue(sh,None,None,'missing_header','Заголовки не распознаны.');continue
        i,rn,m=best;keys=[k for k,kind,req in m.values()]
        if required-set(keys):res.issue(sh,rn,None,'missing_header','Не найдены обязательные столбцы: '+', '.join(h for h,k,kind,req in columns if req and k not in keys))
        if len(set(keys))!=len(keys):res.issue(sh,rn,None,'duplicate_header','Повторяющийся заголовок.');continue
        count=0
        for row,cells in rows[i+1:]:
            if not any(not missing(cells.get(col,Cell(None)).value) or cells.get(col,Cell(None)).formula for col in m):continue
            start=len(res.issues);rec={};sources={}
            for col,(k,kind,req) in m.items():
                cell=cells.get(col,Cell(None));sources[k]=address(row,col)
                try:
                    if kind=='water':
                        # Comparator belongs in its own column in the standardized workbook.
                        if cell.error or cell.formula and cell.value is None or missing(cell.value):raise ValueError('Нет корректного результата.')
                        rec[k]=cell.value
                    else:rec[k]=value(cell,rule(k,kind,req,minimum=-273.15 if k=='formation_temp_c' else 0 if k in ('min','max') else None))
                except (ValueError,TypeError,OverflowError) as e:res.issue(sh,row,col,'invalid_value',f'{k}: {e}',cell=cell,expected=kind)
            if target=='report_passport':
                if rec.get('field') and rec.get('well'):rec['location']=f"{rec['field']}, скв. {rec['well']}";sources['location']=sources.get('field')
                if rec.get('sample_date') and rec.get('test_date') and rec['sample_date']>rec['test_date']:res.issue(sh,row,None,'date_order','Дата отбора позже даты испытания.')
                passports.append(rec)
            elif target=='recipe':
                lo,hi=rec.pop('min',None),rec.pop('max',None);hi=lo if hi is None else hi
                if lo is not None and hi is not None:
                    if hi<lo:res.issue(sh,row,None,'range','Верхняя концентрация меньше нижней.')
                    else:rec['value']={'min':lo,'max':hi};sources['value']=sources.get('min')
                if norm(rec.get('unit')) not in ('кг/м3','л/м3','г/м3','мл/м3'):res.issue(sh,row,None,'unit_review','Уточните единицу концентрации.','warning')
            else:
                name=norm(rec.get('name'));unit=norm(rec.get('unit'));comp=rec.get('comparator') or '=';rec['comparator']=comp
                if comp not in ('=','<','<=','>','>='):res.issue(sh,row,None,'comparator','Недопустимый знак сравнения.')
                raw=rec.get('value');rec.pop('value',None)
                val_col=next((c for c,(k,_,__) in m.items() if k=='value'),None)
                if name in ('цвет','цвет,прозрачность','прозрачность','запах'):
                    if not isinstance(raw,str) or not raw.strip() or comp!='=':res.issue(sh,row,val_col,'invalid_value','Для описательного показателя требуется текст без сравнения.',cell=cells.get(val_col),expected='text')
                    else:rec['value']=raw
                elif raw is not None:
                    try:rec['value']=value(Cell(raw),rule('value',required=True,minimum=0));
                    except (ValueError,TypeError,OverflowError) as e:res.issue(sh,row,val_col,'invalid_value',str(e),cell=cells.get(val_col),expected='number')
                if name in ('ph','рн','водородныйпоказатель'):
                    if unit not in ('едph','едрн','ph','рн','-','безразмерная'):res.issue(sh,row,None,'unit_review','pH не измеряется в концентрационных единицах.')
                    if isinstance(rec.get('value'),(int,float)) and not 0<=rec['value']<=14:res.issue(sh,row,None,'review_range','pH вне обычного диапазона 0–14.','warning')
                elif name in ('общаяминерализация','минерализация'):
                    mineral.append(row)
                    if unit not in ('мг/л','мг/дм3') or comp!='=':res.issue(sh,row,None,'unit_review','Для графика минерализации требуется точное значение в мг/л или мг/дм³.')
                elif name=='плотность' and unit not in ('г/см3','кг/м3','г/мл'):res.issue(sh,row,None,'unit_review','Плотность: подтвердите единицу (например, кг/м³ или г/см³).')
                elif name in ('жесткость','жесткостьобщая','общаяжесткость') and unit not in ('ж','ммоль/л','мг-экв/л','мг/лcaco3'):res.issue(sh,row,None,'unit_review','Жёсткость: требуется явно определённая единица.')
                elif name in ('хлорид-ион','хлориды','железообщее','сульфат-ион','сульфаты','гидрокарбонат-ион','гидрокарбонаты') and unit not in ('мг/л','мг/дм3'):res.issue(sh,row,None,'unit_review','Для данного шаблона требуется концентрация в мг/л или мг/дм³.')
            res.candidates.append(dict(sheet=sh,row=row,target=target,values=rec,sources=sources,status='error' if any(x['severity']=='error' for x in res.issues[start:]) else 'review'));count+=1
        res.blocks.append(dict(sheet=sh,header=rn,type=target,rows=count,columns={address(rn,col):k for col,(k,kind,req) in m.items()}))
        if not count:res.issue(sh,rn,None,'empty_table','Заполните хотя бы одну строку данных.')
    if len(passports)!=1:res.issue('Паспорт',None,None,'passport_count','Требуется ровно одна строка паспорта.')
    if len(mineral)!=1:res.issue('Состав воды',None,None,'mineralization_count','Требуется ровно одна строка общей минерализации для пробы.','warning')
    extras=set(map(norm,res.sheets))-set(map(norm,['Паспорт','Состав воды','Рецептуры','Инструкция']))
    if extras:res.issue(None,None,None,'report_review','Дополнительные листы сохранены в RAW; требуют отдельного сопоставления.','warning')
