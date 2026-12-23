"""Purpose is independent of instrument format; file names are hints only."""
import re
from pathlib import Path
PURPOSES={'auto':'Автоматически / не определено','report':'Лабораторный отчёт','journal':'Журнал регистрации','sst':'Устойчивость к сдвигу (SST)','stability':'Стабильность жидкости','rcp':'Испытание RCP','hydration':'Гидратация','temperature':'Вязкость от температуры','lab_series':'Гидратация и температурная зависимость','recipe':'Испытание по рецептуре','recipe_1_0':'Испытание по рецептуре 1.0','recipe_2_2':'Испытание по рецептуре 2.2','combined':'Испытание по комбинированной рецептуре','other':'Другое испытание'}
INSTRUMENTS={'grace_m5600','brookfield_pvs','normalized_measurements'}
def suggest(name,template=None):
    n=Path(name).stem.casefold()
    if template in INSTRUMENTS and re.fullmatch(r'(sst|stability|rcp)_(brookfield|grace)',n):
        return n.split('_')[0]
    if template in ('report_modern','report_legacy') or n=='report':return 'report'
    if template=='journal' or n=='journal' or 'журнал' in n:return 'journal'
    if n in ('hydration','гидратация'):return 'hydration'
    if n in ('temperature','вязкость_температура'):return 'temperature'
    if template=='lab_series':return 'lab_series'
    if n=='stability':return 'stability'
    if 'rcp' in n:return 'rcp'
    if n=='sst' or 'сдвиг' in n or 'sdvig' in n:return 'sst'
    if re.fullmatch(r'\d+(?:[.,]\d+)?\+\d+(?:[.,]\d+)?',n):return 'combined'
    if n in ('1.0','1,0'):return 'recipe_1_0'
    if n in ('2.2','2,2'):return 'recipe_2_2'
    if re.fullmatch(r'\d+(?:[.,]\d+)?',n):return 'recipe'
    return 'auto'
def compatible(purpose,template):
    if purpose=='auto':return True
    if purpose=='report':return template in ('report_modern','report_legacy')
    if purpose=='journal':return template=='journal'
    if template=='lab_series':return purpose in ('hydration','temperature','lab_series')
    return purpose in PURPOSES and template in INSTRUMENTS and purpose not in ('lab_series','temperature')
