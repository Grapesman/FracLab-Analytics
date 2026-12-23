"""Conservative validation. No engineering acceptance thresholds are silently invented."""
from dataclasses import dataclass,field,replace
from datetime import datetime,date,time,timedelta
from math import isfinite
import re,unicodedata
from .reader import address,Cell,read,xlsb_epoch,serial_date

def norm(v):
    if not isinstance(v,str):return ''
    v=unicodedata.normalize('NFKC',v).casefold().replace('ё','е').replace('°','').replace('˚','').replace('–','-').replace('−','-')
    return re.sub(r'[\s.:]+','',v)

def missing(v):return v is None or isinstance(v,str) and not v.strip()
NUM=r'[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?'
def numeric(v):
    if isinstance(v,bool) or not isinstance(v,(int,float,str)):raise ValueError('Ожидается число, не логическое значение или дата.')
    if isinstance(v,str):
        v=v.strip()
        if not re.fullmatch(NUM,v):raise ValueError('Ожидается однозначное числовое значение.')
        v=v.replace(',','.')
    x=float(v)
    if not isfinite(x):raise ValueError('Число должно быть конечным.')
    return x

def identifier(v):
    if isinstance(v,str) and v.strip():return v.strip()
    if isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v) and float(v).is_integer():return str(int(v))
    raise ValueError('Ожидается текстовый идентификатор или целое число.')

def calendar(v):
    if isinstance(v,datetime):return v.date().isoformat()
    if isinstance(v,date):return v.isoformat()
    if isinstance(v,str):
        for fmt in ('%Y-%m-%d','%d.%m.%Y','%d.%m.%Y.','%Y-%m-%d %H:%M:%S'):
            try:return datetime.strptime(v.strip(),fmt).date().isoformat()
            except ValueError:pass
    raise ValueError('Ожидается дата в однозначном формате.')

@dataclass(frozen=True)
class Rule:
    key:str
    kind:str='number'
    required:bool=False
    minimum:float|None=None
    maximum:float|None=None
    unit:str|None=None

def rule(key,kind='number',required=False,minimum=None,maximum=None,unit=None):return Rule(key,kind,required,minimum,maximum,unit)

def alias(spec):return {norm(a):r for a,r in spec}
G=alias([
 ('Ramp NO',rule('ramp_no','int',True,0)),('Cycle No',rule('cycle_no','int',True,0)),('Ramp Step No',rule('ramp_step_no','int',True,0)),('Elapsed Time(min)',rule('elapsed_min',required=True,minimum=0,unit='min')),('Sample Temp (°C)',rule('sample_temp_c',required=True,minimum=-273.15,unit='°C')),('Pressure (psi)',rule('pressure_psi',unit='psi')),('Rotor(RPM)',rule('rotor_rpm',unit='rpm')),('Shear Rate(1/s)',rule('shear_rate_s_inv',required=True,unit='1/s')),('Shear Stress (Pa)',rule('shear_stress_pa',unit='Pa')),('Viscosity (mPa.s)',rule('viscosity_mpas',required=True,minimum=0,unit='mPa·s')),('Bath Temp(°C)',rule('bath_temp_c',minimum=-273.15,unit='°C')),('Fann dial reading(deg.)',rule('fann_dial_raw',unit='deg')),('PV',rule('pv_raw')),('YP',rule('yp_raw'))])
F=alias([('Shear Ramp',rule('ramp','int',True,0)),('Cycle No',rule('cycle','int',True,0)),('Time (min)',rule('elapsed_min',required=True,minimum=0,unit='min')),('Temp (°C)',rule('temp_c',minimum=-273.15,unit='°C')),("Press' (Psi)",rule('pressure_psi',unit='psi')),("n'",rule('n_prime')),("Kv (lbf - s^n / 100 ft2)",rule('kv_raw')),("Coef Detn. (R^2)",rule('r_squared')),("K' (lbf - s^n / 100 ft2)",rule('k_prime_raw')),("K' Slot (lbf - s^n / 100 ft2)",rule('k_slot_raw')),*[(f'Visc@ {i}(1/s) cP',rule(f'viscosity_{i}',minimum=0,unit='cP')) for i in (40,100,170)]])
B=alias([(x,rule(k,t,req,lo,hi)) for x,k,t,req,lo,hi in [('Viscosity','viscosity_raw','number',True,0,None),('Speed','speed_raw','number',False,None,None),('% Torque','torque_percent','number',False,None,None),('Shear Stress','shear_stress_raw','number',False,None,None),('Shear Rate','shear_rate_raw','number',True,None,None),('Temperature','temperature_raw','number',True,None,None),('Data Interval','interval','text',False,None,None),('Bob','bob','id',False,None,None),('Torque Multiplier','torque_multiplier','number',False,None,None),('Date/Time','timestamp_raw','text',False,None,None),('Bath Temperature','bath_temperature_raw','number',False,None,None),('Pressure','pressure_raw','number',False,None,None),('Test Time','test_time','text',False,None,None),('Raw Data','raw_data','text',False,None,None)]])
J=alias([(a,r) for a,r in [('№ теста',rule('test_number','id',True)),('Дата',rule('test_date','date',True)),('ДО',rule('organization','text',True)),('Сервисная компания',rule('contractor','text')),('Месторождение',rule('field','text',True)),('Скважина',rule('well','id',True)),('Куст',rule('pad','id')),('Тип тестирования',rule('test_type','text')),('Температура (°C)',rule('formation_temp_c',minimum=-273.15,unit='°C')),('Температура (°С)',rule('formation_temp_c',minimum=-273.15,unit='°C')),('Начальная вязкость (сП)',rule('initial_viscosity_mpas',minimum=0,unit='cP')),('Конечная вязкость (сП)',rule('final_viscosity_mpas',minimum=0,unit='cP')),('Планируемое время закачки основного ГРП (мин.)',rule('pump_min',minimum=0,unit='min'))]])

H=alias([('Серия',rule('series','text',True)),('Время, мин',rule('elapsed_min',required=True,minimum=0)),('Вязкость, сП',rule('viscosity_mpas',required=True,minimum=0)),('Нижняя граница, сП',rule('lower_mpas',minimum=0)),('Верхняя граница, сП',rule('upper_mpas',minimum=0)),('Температура, °C',rule('sample_temp_c',minimum=-273.15)),('Скорость сдвига, 1/с',rule('shear_rate_s_inv',minimum=0))])
T=alias([('Серия',rule('series','text',True)),('Температура, °C',rule('sample_temp_c',required=True,minimum=-273.15)),('Вязкость, сП',rule('viscosity_mpas',required=True,minimum=0)),('Нижняя граница, сП',rule('lower_mpas',minimum=0)),('Верхняя граница, сП',rule('upper_mpas',minimum=0)),('Скорость сдвига, 1/с',rule('shear_rate_s_inv',minimum=0))])

for _rules in (H,T):
    _rules[norm('Температура, °С')]=_rules[norm('Температура, °C')]
    _rules[norm('Вязкость, мПа·с')]=_rules[norm('Вязкость, сП')]
    _rules[norm('Скорость сдвига, с⁻¹')]=_rules[norm('Скорость сдвига, 1/с')]

# Normalized instrument-agnostic measurements; no invented ramp/cycle or units.
from .templates import MEASURE
M=alias([(h,rule(k,t,req,minimum=-273.15 if k=='sample_temp_c' else 0 if k in ('elapsed_min','viscosity_mpas','shear_rate_s_inv','rotor_rpm') else None)) for h,k,t,req in MEASURE])
M[norm('Температура, °С')]=M[norm('Температура, °C')]
M[norm('Вязкость, мПа·с')]=M[norm('Вязкость, сП')]
M[norm('Скорость сдвига, с⁻¹')]=M[norm('Скорость сдвига, 1/с')]

def journal_rule(v):
    n=norm(v);r=J.get(n)
    if n==norm('Серия / рецептура'):return rule('series','text')
    if r:return r
    if re.fullmatch(r'времядо\d+сп\(мин\)',n):return rule(n,minimum=0,unit='min')
    if n.startswith('вязкостьлинейногогеля') and n.endswith(('ср','сп','cp')):return rule(n,minimum=0,unit='cP')
    if n.startswith(('ph','рн','рh','pн')):return rule(n,minimum=None,maximum=None,unit='pH?')
    if n.startswith(('концентрац','конц-ия')):return rule(n,'range',minimum=0)
    return None

@dataclass
class Result:
    format:str
    template:str='unknown'
    sheets:dict=field(default_factory=dict)
    candidates:list=field(default_factory=list)
    issues:list=field(default_factory=list)
    blocks:list=field(default_factory=list)
    epoch:int|None=None
    def issue(self,sheet,row,col,code,message,severity='error',cell=None,expected=None):
        self.issues.append(dict(sheet=sheet,row=row,cell=address(row,col) if row and col else None,code=code,message=message,severity=severity,original=cell.as_json() if cell else None,expected=expected))
    def summary(self):
        return dict(format=self.format,template=self.template,rows=sum(len(v) for v in self.sheets.values()),candidates=len(self.candidates),errors=sum(x['severity']=='error' for x in self.issues),warnings=sum(x['severity']=='warning' for x in self.issues),blocks=self.blocks,excel_epoch=self.epoch)

def value(cell,r):
    v=cell.value
    if cell.error:raise ValueError('Excel содержит ошибку вычисления.')
    if cell.formula and v is None:raise ValueError('У формулы отсутствует сохранённый результат.')
    if missing(v):
        if r.required:raise ValueError('Обязательное значение отсутствует.')
        return None
    if r.kind=='id':return identifier(v)
    if r.kind=='date':return calendar(v)
    if r.kind=='text':
        if isinstance(v,(datetime,date,time,timedelta)):return str(v)
        if not isinstance(v,str):raise ValueError('Ожидается текст.')
        return v.strip()
    if r.kind=='range':
        if isinstance(v,str) and (m:=re.fullmatch(rf'\s*({NUM})\s*[-–—]\s*({NUM})\s*',v)):
            lo,hi=map(numeric,m.groups())
            if lo>hi or r.minimum is not None and lo<r.minimum:raise ValueError('Некорректный диапазон.')
            return {'min':lo,'max':hi}
        x=numeric(v)
        if r.minimum is not None and x<r.minimum:raise ValueError('Значение ниже допустимой границы.')
        return {'min':x,'max':x}
    x=numeric(v)
    if r.kind=='int':
        if not x.is_integer() or not -2147483648<=x<=2147483647:raise ValueError('Ожидается целое число INTEGER.')
        x=int(x)
    if r.minimum is not None and x<r.minimum:raise ValueError(f'Значение ниже {r.minimum}.')
    if r.maximum is not None and x>r.maximum:raise ValueError(f'Значение выше {r.maximum}.')
    return x

def mapped(cells,lookup):return {c:r for c,v in cells.items() if (r:=lookup(v.value)) is not None}
def scan_headers(sheets):
    for sheet,rows in sheets.items():
        for i,(n,cells) in enumerate(rows):
            for typ,lookup,signature in [('normalized_measurement',lambda v:M.get(norm(v)),{'series','elapsed_min','viscosity_mpas'}),('hydration_curve',lambda v:H.get(norm(v)),{'series','elapsed_min','viscosity_mpas'}),('temperature_curve',lambda v:T.get(norm(v)),{'series','sample_temp_c','viscosity_mpas'}),('grace_detail',lambda v:G.get(norm(v)),{'ramp_no','ramp_step_no','sample_temp_c'}),('grace_fit',lambda v:F.get(norm(v)),{'n_prime','r_squared','elapsed_min'}),('brookfield',lambda v:B.get(norm(v)),{'viscosity_raw','speed_raw','temperature_raw'}),('journal',journal_rule,{'organization','well','field','test_date'})]:
                if typ=='normalized_measurement' and norm(sheet) not in ('измерения','measurements'):continue
                if typ=='hydration_curve' and norm(sheet) not in ('гидратация','hydration'):continue
                if typ=='temperature_curve' and norm(sheet) not in ('вязкостьоттемпературы','temperature'):continue
                m=mapped(cells,lookup)
                if signature<={r.key for r in m.values()}:yield sheet,i,n,typ,m

def process_table(result,sheet,i,n,typ,m,end):
    rows=result.sheets[sheet];seen=set();count=0;last=None;last_n=n;last_series={}
    if typ=='journal':
        # A numeric replacement for the header is ambiguous: flag rather than guess.
        m={c:replace(r,key=r.key+'@'+address(n,c)) if r.kind=='range' else r for c,r in m.items()}
        if any(r.kind=='range' for r in m.values()):result.issue(sheet,n,None,'reagent_context','Концентрации проверяются отдельно по каждому столбцу; роль и единицы требуют сопоставления с группой реагентов.','warning')
    rules={'grace_detail':G,'grace_fit':F,'brookfield':B,'journal':J,'hydration_curve':H,'temperature_curve':T,'normalized_measurement':M}[typ]
    present={r.key for r in m.values()}
    for col,r in m.items():
        if r.key in seen:result.issue(sheet,n,col,'duplicate_header','Повторяющийся смысловой заголовок; требуется выбор столбца.')
        seen.add(r.key)
        if r.unit=='pH?':result.issue(sheet,n,col,'unit_review','Единица pH в заголовке требует проверки; pH не измеряется в сП.','warning')
    for r in set(rules.values()):
        if r.required and r.key not in present:result.issue(sheet,n,None,'missing_header',f'Отсутствует обязательный заголовок: {r.key}.')
        elif typ in ('grace_detail','grace_fit') and r.key not in present:result.issue(sheet,n,None,'missing_optional_header',f'Не найден дополнительный заголовок: {r.key}.','warning')
    for rn,cells in rows[i+1:end]:
        if not any(c in cells and (not missing(cells[c].value) or cells[c].formula or cells[c].error) for c in m):continue
        if typ=='journal' and rn==n+1:
            # Some journals skip numbering after inserted/removed columns. A monotone all-integer
            # sequence starting at 1 immediately below the headings is a numbering row, not a test.
            nums=[c.value for _,c in sorted(cells.items())]
            # Numbering starts 1..8; a later numbering reset is present in the NNG journal.
            if len(nums)>=8 and all(isinstance(v,(float,int)) and not isinstance(v,bool) and isfinite(v) and float(v).is_integer() and v>0 for v in nums) and nums[:8]==list(range(1,9)) and (len(nums)>=20 or all(b>a for a,b in zip(nums,nums[1:]))):continue
            if len(nums)>=8 and all(isinstance(v,(float,int)) and not isinstance(v,bool) and isfinite(v) and float(v).is_integer() for v in nums) and nums[0]==1 and all(b>a for a,b in zip(nums,nums[1:])):continue
        if typ=='journal' and not any(c in cells and not missing(cells[c].value) for c,r in m.items() if r.key in ('test_number','well','field','organization','test_date')):continue
        # A labelled next block in Grace fit (Detail:) is not a measurement.
        if typ=='grace_fit' and any(norm(c.value)=='detail' for c in cells.values()):break
        if typ!='journal' and rn>last_n+1:result.issue(sheet,rn,None,'row_gap','Пропуск строки внутри ряда измерений.','warning')
        last_n=rn;record={};sources={};start=len(result.issues)
        for col,r in m.items():
            c=cells.get(col,Cell(None));key=r.key if r.key not in sources else r.key+'@'+address(n,col);sources[key]=address(rn,col)
            if typ=='brookfield' and r.key in ('bob','torque_multiplier') and c.error and not r.required:
                result.issue(sheet,rn,col,'instrument_metadata',f'{rows[i][1][col].value}: ошибка Excel в реквизитах прибора. Проверьте конфигурацию.','warning',c)
                continue
            if typ=='grace_fit' and c.value=='N/A' and not r.required and not c.error:
                result.issue(sheet,rn,col,'fit_missing','GRACE не выдал параметр аппроксимации. Значение пропущено.','warning')
                continue
            try:
                if typ=='journal' and r.kind=='date' and result.format=='xlsb' and isinstance(c.value,(float,int)) and not isinstance(c.value,bool):
                    # XLSB reader exposes serials without cell styles. Do not silently assume epoch.
                    if result.epoch is None:
                        result.issue(sheet,rn,col,'date_serial','Дата XLSB требует подтверждения системы дат; исходный серийный номер сохранён.','error',c,'date');record[key]=None
                    else:record[key]=serial_date(c.value,result.epoch)
                elif typ=='journal' and r.key=='formation_temp_c' and isinstance(c.value,str) and (match:=re.fullmatch(rf'\s*({NUM})\s*(?:℃|°\s*[CС]|[CС])\s*',c.value)):
                    record[key]=value(Cell(match[1],c.formula,c.error),r)
                elif typ=='journal' and r.key=='well' and isinstance(c.value,float) and not c.value.is_integer():
                    record[key]=None
                    result.issue(sheet,rn,col,'well_group_review','Дробное значение идентификатора: возможно несколько скважин. Уточните без автоматического разбиения.','error',c,'id')
                else:record[key]=value(c,r)
                if c.formula and c.value is not None:pass # formula retained in RAW, never executed
            except (ValueError,OverflowError) as e:result.issue(sheet,rn,col,'invalid_value',f'{rows[i][1][col].value}: {e}',cell=c,expected=r.kind)
        if typ in ('hydration_curve','temperature_curve'):
            lo,hi,mid=(record.get(k) for k in ('lower_mpas','upper_mpas','viscosity_mpas'))
            if lo is not None and hi is not None and lo>hi:
                result.issue(sheet,rn,None,'bounds','Нижняя граница выше верхней.')
            elif mid is not None and (lo is not None and lo>mid or hi is not None and hi<mid):
                result.issue(sheet,rn,None,'bounds','Вязкость находится вне заданных границ.','warning')
        t=record.get('elapsed_min') if typ!='hydration_curve' else None
        if typ=='normalized_measurement' and t is not None:
            series=record.get('series')
            prev=last_series.get(series)
            if prev is not None and t<=prev:res_msg='Время в пределах одной серии должно строго возрастать.';result.issue(sheet,rn,None,'time_order',res_msg)
            last_series[series]=t
        elif t is not None:
            if last is not None and t<last:result.issue(sheet,rn,next(c for c,r in m.items() if r.key=='elapsed_min'),'time_reversal','Время уменьшилось; проверьте смену режима/цикла.','warning')
            last=t
        for key,x in record.items():
            if isinstance(x,(int,float)) and (key.startswith(('ph','рн','рh','pн')) and not 0<=x<=14 or key=='torque_percent' and not 0<=x<=100 or key=='r_squared' and not 0<=x<=1):result.issue(sheet,rn,next((c for c,r in m.items() if r.key==key),None),'review_range',f'{key}: значение вне обычного диапазона; требуется инженерная проверка.','warning')
        transforms={k:{'from':cells[col].as_json(),'to':record[k]} for col,r in m.items() for k in [r.key] if col in cells and k in record and record[k] is not None and (isinstance(cells[col].value,str) and r.kind in ('number','int','range','date') or typ=='journal' and r.kind=='date' and result.format=='xlsb')}
        result.candidates.append(dict(sheet=sheet,row=rn,target=typ,values=record,sources=sources,transformations=transforms,status='error' if any(x['severity']=='error' for x in result.issues[start:]) else 'review'))
        count+=1
    result.blocks.append(dict(sheet=sheet,header=n,type=typ,rows=count,columns={address(n,c):r.key for c,r in m.items()}))
    if not count and typ!='grace_fit':result.issue(sheet,n,None,'empty_table','В распознанной таблице нет данных.')

def report_blocks(result,sheet,rows):
    """Find named blocks on the report sheet, not hardcoded cells. Other sheets are raw only."""
    keys={'наименованиепоказателя':'parameter','едизм':'unit','результат':'result','добавка':'role','название':'name','конц-ия':'concentration','номерпартии':'lot','типсшивателя(кросслинкер)':'name','типдеструктора':'name'}
    headers=[]
    for i,(rn,cells) in enumerate(rows):
        found={keys[norm(c.value)]:col for col,c in cells.items() if norm(c.value) in keys}
        if {'parameter','unit','result'}<=found.keys():headers.append((i,rn,'water',found))
        elif {'name','unit','concentration'}<=found.keys():headers.append((i,rn,'recipe',found))
    if not headers:result.issue(sheet,None,None,'report_headers','Не найдены обязательные блоки отчёта.');return
    for i,rn,typ,cols in headers:
        count=0;last=rn
        for row,cells in rows[i+1:]:
            c=cells.get(cols['parameter' if typ=='water' else 'name'],Cell(None)); name=c.value
            # Independent block ends at a new section or repeated header. Empty rows within the recipe are allowed.
            if missing(name):
                if any(norm(x.value).startswith(('3результат','4результат','5результат','загрузкалинейного','6деструктор','типсшивателя','типдеструктора','5вода','6рекомендуемое')) for x in cells.values()):break
                continue
            if not isinstance(name,str) or norm(name) in keys or re.match(r'^\s*\d+[.]',name):break
            if typ=='water' and norm(name).startswith('композиция'):break
            if typ=='recipe' and row-last>4:break
            last=row;start=len(result.issues);unit=cells.get(cols['unit'],Cell(None)); val_col=cols['result' if typ=='water' else 'concentration'];val=cells.get(val_col,Cell(None));rec={'name':name,'unit':unit.value};source={'name':address(row,cols['parameter' if typ=='water' else 'name']),'unit':address(row,cols['unit']),'value':address(row,val_col)}
            if missing(unit.value):result.issue(sheet,row,cols['unit'],'missing_unit','Не указана единица измерения.',cell=unit)
            if typ=='water' and norm(name)=='плотность' and norm(unit.value)=='мг/л':result.issue(sheet,row,cols['unit'],'density_unit','Плотность указана в мг/л; подтвердите физическую величину и единицу.','warning',unit)
            if typ=='recipe' and norm(unit.value) not in {'кг/м3','л/м3','г/м3','мл/м3'}:result.issue(sheet,row,cols['unit'],'unit_review','Единица концентрации не входит в известный список.','warning',unit)
            try:
                if typ=='recipe':rec['value']=value(val,rule('concentration','range',True,0))
                else:
                    v=val.value; comp='='
                    if isinstance(v,str) and (m:=re.fullmatch(r'\s*(<|<=|>|>=|меньше|больше)\s*(.+)',v,re.I)):
                        comp={'меньше':'<','больше':'>'}.get(m[1].lower(),m[1]);v=m[2]
                    rec['value']=value(Cell(v,val.formula,val.error),rule('result',required=True,minimum=None if norm(name) in ('ph','рн') else 0));rec['comparator']=comp
                    if norm(name) in ('ph','рн') and not 0<=rec['value']<=14:result.issue(sheet,row,val_col,'review_range','pH вне обычного диапазона 0–14.','warning',val)
            except (ValueError,TypeError,OverflowError) as e:result.issue(sheet,row,val_col,'invalid_value',str(e),cell=val,expected='number/range')
            for k in ('lot','role'):
                if k in cols:
                    cv=cells.get(cols[k],Cell(None))
                    if not missing(cv.value):
                        try:rec[k]=identifier(cv.value) if k=='lot' else value(cv,rule(k,'text'))
                        except ValueError as e:result.issue(sheet,row,cols[k],'invalid_value',str(e),cell=cv)
                    source[k]=address(row,cols[k])
            if typ=='recipe':rec['recipe_block']=f'{sheet}:{rn}'
            result.candidates.append(dict(sheet=sheet,row=row,target=typ,values=rec,sources=source,status='error' if any(x['severity']=='error' for x in result.issues[start:]) else 'review'));count+=1
        result.blocks.append(dict(sheet=sheet,header=rn,type=typ,rows=count,columns={address(rn,c):k for k,c in cols.items()}))
    # Passport from left-adjacent named fields; ignore helper lists on the right, and keep composite location raw.
    labels={'клиент':rule('client','text',True),'месторождение':rule('location','text',True),'источникводы':rule('water_source','text'),'температурапласта,с':rule('formation_temp_c',minimum=-273.15,unit='°C'),'датапроведениятестирования':rule('test_date','date',True),'датаивремяотборапробы':rule('sample_date','date')}
    for rn,cells in rows:
        for col,c in cells.items():
            if not isinstance(c.value,str) or not c.value.strip().endswith((':','˚С','°С','℃')):continue
            r=labels.get(norm(c.value));
            if r is None:continue
            raw=cells.get(col+1,Cell(None));v=raw.value
            if r.key=='formation_temp_c' and isinstance(v,str):v=re.sub(r'\s*(?:℃|°\s*[CС]|˚\s*[CС])\s*$','',v)
            try:val=value(Cell(v,raw.formula,raw.error),r)
            except ValueError as e:result.issue(sheet,rn,col+1,'invalid_value',str(e),cell=raw,expected=r.kind);continue
            result.candidates.append(dict(sheet=sheet,row=rn,target='report_passport',values={r.key:val},sources={r.key:address(rn,col+1)},status='review'))
    result.issue(sheet,None,None,'report_review','Вспомогательные листы, графики, часть паспорта и блоки без подтверждённой семантики сохранены как исходные данные; привязка к скважине и полная проверка требуют согласования.','warning')

def analyze(data):
    fmt,sheets=read(data);res=Result(fmt,sheets=sheets,epoch=xlsb_epoch(data) if fmt=='xlsb' else None)
    from .standard import is_report,parse_report,marker
    standardized=is_report(sheets)
    headers=list(scan_headers(sheets));types={h[3] for h in headers}
    reports=[name for name,rows in sheets.items() if norm(name)=='отчет' and any(isinstance(c.value,str) and 'отчетпотестированию' in norm(c.value) for _,cells in rows for c in cells.values())]
    if standardized:res.template='report_modern'
    elif reports:res.template='report_legacy' if fmt=='xlsm' or any(norm(k)=='изменениебрейкера' for k in sheets) else 'report_modern'
    elif 'normalized_measurement' in types:res.template='normalized_measurements'
    elif 'grace_detail' in types or 'grace_fit' in types:res.template='grace_m5600'
    elif 'brookfield' in types:res.template='brookfield_pvs'
    elif 'journal' in types:res.template='journal'
    elif types & {'hydration_curve','temperature_curve'}:res.template='lab_series'
    allowed={'normalized_measurements':{'normalized_measurement'},'grace_m5600':{'grace_detail','grace_fit'},'brookfield_pvs':{'brookfield'},'journal':{'journal'},'lab_series':{'hydration_curve','temperature_curve'},'report_modern':{'hydration_curve','temperature_curve'},'report_legacy':{'hydration_curve','temperature_curve'}}.get(res.template,set())
    for sheet,i,n,typ,m in headers:
        if typ not in allowed:continue
        end=min((j for sh,j,_,_,_ in headers if sh==sheet and j>i),default=len(sheets[sheet]))
        process_table(res,sheet,i,n,typ,m,end)
        if typ=='journal' and (not marker(sheets[sheet],'GRP_JOURNAL_V1') or any(c not in m for c in sheets[sheet][i][1])):
            res.issue(sheet,n,None,'journal_review','Неоднозначные колонки, названия реагентов и дополнительные поля хранятся в RAW; только сопоставленные поля проверены.','warning')
    if res.template=='journal' and not any(b['type']=='journal' and 'test_number' in b['columns'].values() for b in res.blocks):res.issue(None,None,None,'journal_number','Номер теста не распознан: заголовок отсутствует или заменён числом. Подтвердите колонку вручную.')
    if standardized:parse_report(res)
    elif res.template.startswith('report_'):
        for sh in reports:report_blocks(res,sh,sheets[sh])
        from .report_curves import extract
        extract(data,res,norm,value,rule)
    if res.template=='grace_m5600' and 'grace_detail' not in types:res.issue(None,None,None,'missing_detail','Нет таблицы первичных измерений.')
    if res.template=='brookfield_pvs':res.issue(None,None,None,'unit_review','В заголовках Brookfield единицы части величин отсутствуют. Не преобразуем до подтверждения.','warning')
    if res.template=='unknown':
        res.issue(None,None,None,'unknown_template','Шаблон не распознан. Сверьте название листа и заголовки с шаблоном.')
        from .templates import HYDRATION,TEMPERATURE,MEASURE
        layouts={'гидратация':(HYDRATION,H),'hydration':(HYDRATION,H),'вязкостьоттемпературы':(TEMPERATURE,T),'temperature':(TEMPERATURE,T),'измерения':(MEASURE,M),'measurements':(MEASURE,M)}
        for sh,rows in sheets.items():
            spec=layouts.get(norm(sh))
            if not spec:continue
            cols,lookup=spec
            # Report only an observed, partially matching header, never guess a cell address.
            matches=[(rn,mapped(cells,lambda v:lookup.get(norm(v)))) for rn,cells in rows]
            best=max(matches,key=lambda item:len(item[1]),default=None)
            if best and best[1]:
                present={r.key for r in best[1].values()}
                absent=[h for h,k,kind,required in cols if required and k not in present]
                if absent:res.issue(sh,best[0],None,'missing_header','Не найдены обязательные столбцы: '+', '.join(absent))
            else:res.issue(sh,None,None,'missing_header','Не найдена строка заголовков шаблона.')
    if fmt in ('xls','xlsb'):res.issue(None,None,None,'legacy_formula_review','Бинарный формат: текст формул/типы ошибок могут быть недоступны; оригинал сохранён.','warning')
    if not res.candidates:res.issue(None,None,None,'no_candidates','Не извлечено ни одной проверяемой записи.')
    return res
