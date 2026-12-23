"""Versioned neutral operation input schema. Templates are not corporate forms.

Each imported table retains its Excel row coordinate. Native vendor documents
without the explicit version marker stay immutable originals.
"""
from datetime import date, datetime
from copy import deepcopy
from io import BytesIO
from math import isfinite
from zipfile import ZipFile, ZIP_DEFLATED
import json
import re
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from app.imports import templates

LEGACY_VERSION='GRP_STAGE_V1'
V2_VERSION='GRP_STAGE_V2'
VERSION='GRP_STAGE_V3'
META='Паспорт'
MAX_ROWS=10000
MAX_FILE=40*1024*1024
MAX_UNPACKED=160*1024*1024
DEMO_EDITION='076'
DEMO_EDITIONS=('076','075')
def demo_context(edition=DEMO_EDITION):
    if edition not in DEMO_EDITIONS:raise ValueError('Неизвестная версия демонстрационного комплекта.')
    return dict(organization='ДЕМО · FracLab 0.7.'+edition[-1],field='ДЕМО-месторождение',well='DEMO-'+edition,pad='ДЕМО',operation='ДЕМО-ГРП-'+edition,stage=1)
DEMO=demo_context()
DEMO_REPORT='DEMO-LAB-'+DEMO_EDITION
DEMO_DATE=date(2026,1,10)
META_FIELDS=[('ДО','organization'),('Месторождение','field'),('Скважина','well'),('Куст','pad'),('Операция','operation'),('Стадия','stage')]
# (header, type, required); numeric units appear in channel headings.
def T(header,required=True):return (header,'text',required)
def N(header,required=True):return (header,'number',required)
def D(header,required=True):return (header,'date',required)
PARAMS=[T('Показатель'),T('Ед. изм.',False),T('Значение'),T('Комментарий',False)]
PLAN=[N('Шаг'),T('Назначение'),T('Жидкость',False),N('Объём, м³',False),N('Расход, м³/мин',False),N('Концентрация проппанта, кг/м³',False),N('Масса проппанта, кг',False),T('Комментарий',False)]
TIME=[N('Время, мин'),N('Давление закачки, атм'),N('Затрубное давление, атм',False),N('Расход, м³/мин',False),N('Объём накопленный, м³',False),N('Концентрация проппанта план, кг/м³',False),N('Концентрация проппанта факт, кг/м³',False),N('Масса проппанта накопленная, кг',False),N('Вязкость, сП',False),N('Температура, °C',False)]
SUMMARY=[T('Показатель'),T('Ед. изм.',False),N('План',False),N('Факт',False),T('Комментарий',False)]
SECTIONS={
 'water':('Входной контроль','reagent_passport.xlsx',{
  'Пробы воды':[T('№ пробы'),D('Дата отбора'),T('Источник'),T('Показатель'),T('Ед. изм.',False),T('Значение'),T('Условие',False),T('Комментарий',False)],
  'Партии реагентов':[T('Реагент'),T('Назначение'),T('№ партии'),T('Производитель',False),T('№ паспорта',False),D('Дата изготовления',False),D('Годен до',False),T('Показатель',False),T('Ед. изм.',False),T('Значение',False),T('Комментарий',False)]}),
 'design':('Дизайн ГРП','frac_design.xlsx',{'Параметры':PARAMS,'Программа закачки':PLAN}),
 'equipment':('Подготовка скважины','well_preparation.xlsx',{
  'Компоновка':[T('Элемент'),T('Идентификатор',False),N('Глубина, м',False),N('Диаметр, мм',False),T('Комментарий',False)],
  'Подготовка':[T('Работа'),D('Дата',False),T('Состояние'),T('Документ',False),T('Комментарий',False)]}),
 'quality':('Полевой контроль качества','quality_control.xlsx',{
  'ЛКК':[T('№ пробы'),D('Дата'),T('Точка отбора'),N('Время, мин',False),T('Показатель'),T('Ед. изм.',False),T('Проектное значение',False),T('Фактическое значение'),T('№ партии',False),T('Комментарий',False)]}),
 'injection':('Замещение и нагнетательный тест','injection_test.xlsx',{'Измерения':TIME,'Сводка':PARAMS}),
 'mini':('Калибровочный тест','mini_frac.xlsx',{'Измерения':TIME,'Сводка':PARAMS}),
 'redesign':('Уточнённый дизайн','frac_redesign.xlsx',{'Параметры':PARAMS,'Программа закачки':PLAN,'Изменения':[T('Показатель'),T('До'),T('После'),T('Ед. изм.',False),T('Основание')]}),
 'main':('Основной ГРП','frac_actual.xlsx',{'Измерения':TIME,'Сводка':PARAMS}),
 'field':('Полевой отчёт и материальный баланс','material_balance.xlsx',{
  'Матбаланс':[T('Материал'),T('№ партии',False),T('Ед. изм.'),N('Завезено',False),N('Перед операцией',False),N('Остаток',False),N('План расхода',False),N('Факт расхода',False),T('Комментарий',False)],
  'Сводка':SUMMARY}),
 'acceptance':('Акты и технологический контроль','acceptance.xlsx',{
  'Акты':[T('Вид документа'),T('№ документа'),D('Дата'),T('Состояние'),T('Оригинал файла',False),T('Комментарий',False)]}),
 'post_control':('Контроль после ГРП (при осложнениях)','post_control.xlsx',{
  'Пробы':[T('№ пробы'),D('Дата'),T('Причина отбора'),T('Точка отбора'),T('Показатель'),T('Ед. изм.',False),T('Результат'),T('№ акта',False),T('Комментарий',False)]}),
 'final':('Итоговый инженерный отчёт','frac_report.xlsx',{'Сводка':SUMMARY,'Заключения':[T('Раздел'),T('Запись'),T('Источник',False)]}),
}
# Retain the immutable V1 layout for re-uploading and displaying old data.
LEGACY_SECTIONS=deepcopy(SECTIONS)
MATERIALS=[T('Материал'),T('Назначение'),T('Ед. изм.'),N('Количество план',False),N('Количество факт',False),T('№ партии',False),T('Комментарий',False)]
PLAN_FACT=[N('Шаг'),T('Назначение'),T('Ед. изм.'),N('Объём план',False),N('Объём факт',False),N('Концентрация план',False),N('Концентрация факт',False),T('Комментарий',False)]
CHECKLIST=[T('Проверка'),T('Результат'),T('Примечание',False)]
# Source structure: design pages 2–4, 5105 field Excel, 3633 field Excel,
# LKK1/2/3 and supporting packer/tailpipe PDFs, final report pages 2,4,5,7,8,18.
SECTIONS['water'][2].update({
 'Показатели партии':[T('Реагент'),T('№ партии'),T('Показатель'),T('Ед. изм.',False),T('Результат'),T('Требование',False),T('№ протокола',False),T('Комментарий',False)]})
# Preserve V1 sheet names and columns. Additional categories have their own sheets.
SECTIONS['design']=(SECTIONS['design'][0],SECTIONS['design'][1],{
 'Исходные данные':PARAMS,'Технические данные':PARAMS,'Параметры':PARAMS,
 'Программа закачки':PLAN,'Материалы и рецептуры':MATERIALS,'Регламент работ':[N('Шаг'),T('Работа'),T('Комментарий',False)]})
SECTIONS['equipment'][2].update({
 'Хвостовик':[T('Элемент'),N('Глубина от, м',False),N('Глубина до, м',False),N('Диаметр, мм',False),T('Комментарий',False)],
 'Пакерный лист':[T('Пакер'),T('Идентификатор',False),N('Глубина, м',False),T('Состояние',False),T('Комментарий',False)]})
SECTIONS['quality']=(SECTIONS['quality'][0],SECTIONS['quality'][1],{
 'ЛКК №1':CHECKLIST,'ЛКК':SECTIONS['quality'][2]['ЛКК'],
 'ЛКК №3':[T('№ пробы'),D('Дата'),T('Точка отбора'),N('Объём смеси, м³',False),N('Вязкость, сП'),N('Температура, °C'),T('Комментарий',False)],
 'Проппант и реагенты':[T('Материал'),T('№ партии',False),T('Показатель'),T('Ед. изм.',False),T('Результат'),T('Комментарий',False)]})
SECTIONS['injection']=(SECTIONS['injection'][0],SECTIONS['injection'][1],{
 'Замещение':TIME,'Измерения':TIME,'Сводка':PARAMS,
 'Анализ давления':PARAMS})
SECTIONS['mini'][2].update({'Анализ давления':PARAMS})
SECTIONS['redesign'][2].update({'Материалы и рецептуры':MATERIALS})
SECTIONS['main'][2].update({'Программа план-факт':PLAN_FACT,'Подача реагентов':MATERIALS})
SECTIONS['field'][2].update({
 'Статистика стадий':[N('Стадия'),D('Дата',False),T('Результат'),N('Жидкость план, м³',False),N('Жидкость факт, м³',False),N('Проппант план, кг',False),N('Проппант факт, кг',False),T('Комментарий',False)],
 'Хронология':[T('Операция'),T('Начало',False),T('Окончание',False),N('Продолжительность, мин',False),T('Комментарий',False)],
 'Программа план-факт':PLAN_FACT})
SECTIONS['acceptance'][2].update({'Технологический контроль':CHECKLIST})
SECTIONS['post_control'][2].update({'Акты отбора проб':[T('№ акта'),D('Дата'),T('Причина'),T('Комментарий',False)],'Заключения':[T('Раздел'),T('Запись'),T('Источник',False)]})
SECTIONS['final'][2].update({'Параметры обработки':PARAMS,'Материалы':MATERIALS})

# Freeze previously released V2 workbook schemas, including sheet order.
V2_SECTIONS=deepcopy(SECTIONS)
# V3 records are neutral input forms, not certified supplier specifications.
LOT=[T('Материал'),T('Вид материала'),T('№ партии'),T('Производитель',False),
     T('Марка / фракция',False),T('№ паспорта',False),D('Дата изготовления',False),
     D('Годен до',False),D('Дата поступления',False),T('Ед. изм.',False),
     N('Количество поступило',False),T('Комментарий',False)]
SECTIONS['water']=('Входной контроль воды, реагентов и материалов','incoming_materials.xlsx',{
    **SECTIONS['water'][2],
    'Пески и проппанты':LOT,
    'Антиседиментационные добавки':LOT,
    'Паспорта материалов':[T('Материал'),T('№ партии'),T('№ паспорта'),D('Дата паспорта',False),
        T('Производитель',False),T('Документ',False),T('Комментарий',False)],
    'Испытания материалов':[T('Материал'),T('№ партии'),D('Дата испытания'),T('Показатель'),
        T('Ед. изм.',False),T('Результат'),T('Требование',False),T('Источник требования',False),
        T('№ протокола',False),T('Комментарий',False)]})
# Keep historic equipment sheets under their existing section as well. The UI
# links to them from design and vice versa; no original is moved or duplicated.
SECTIONS['design'][2].update({name:deepcopy(SECTIONS['equipment'][2][name])
    for name in ('Компоновка','Хвостовик','Пакерный лист')})
SECTIONS['design'][2]['Инклинометрия']=[N('Измеренная глубина, м'),N('Зенитный угол, °'),
    N('Азимут, °'),N('Вертикальная глубина, м',False),T('Комментарий',False)]
SECTIONS['redesign']=('Редизайн после тестовых закачек',*SECTIONS['redesign'][1:])
SECTIONS['comparison']=('Сопоставление редизайна и фактического ГРП','redesign_actual.xlsx',{
    'Сводка редизайн-факт':[T('Показатель'),T('Ед. изм.'),N('Редизайн',False),N('Факт',False),
        T('Источник редизайна',False),T('Источник факта',False),T('Комментарий',False)],
    'Программа редизайн-факт':[N('Шаг'),T('Назначение'),N('Объём редизайн, м³',False),
        N('Объём факт, м³',False),N('Концентрация редизайн, кг/м³',False),
        N('Концентрация факт, кг/м³',False),T('Источник редизайна',False),T('Источник факта',False),T('Комментарий',False)],
    'Отклонения':[T('Показатель'),T('Описание'),T('Причина',False),T('Источник',False)]})
# V4 extends the neutral workbook contract without invalidating V1–V3.
V3_VERSION=VERSION
V3_SECTIONS=deepcopy(SECTIONS)
VERSION='GRP_STAGE_V4'
CHEM_TIME=[N('Время, мин'),T('Реагент'),N('Подача, л/мин'),N('Объём накопленный, л',False)]
for key in ('injection','mini','main'):
    SECTIONS[key][2]['Подача реагентов во времени']=deepcopy(CHEM_TIME)
SECTIONS['mini'][2]['Кривые анализа давления']=[N('Время после остановки, мин'),N('Давление, атм'),N('Производная давления, атм',False)]
SECTIONS['injection'][2]['Кривые анализа давления']=deepcopy(SECTIONS['mini'][2]['Кривые анализа давления'])
PROFILE=[N('Расстояние от скважины, м'),N('Ширина трещины, мм',False),N('Ширина закреплённой части, мм',False),N('Проводимость, мД·м',False),N('Высота трещины, м',False)]
GROWTH=[N('Время, мин'),N('Полудлина трещины, м'),N('Высота трещины, м'),N('Ширина трещины, мм',False)]
for key in ('design','redesign','main'):
    SECTIONS[key][2]['Профили трещины']=deepcopy(PROFILE)
    SECTIONS[key][2]['Развитие трещины']=deepcopy(GROWTH)
# Direct exports for report-specific views (not a fracture simulator).
for key in ('injection','mini'):
    SECTIONS[key][2]['Метод Хорнера']=[N('Отношение Хорнера'),N('Давление, атм'),N('Линия интерпретации, атм',False)]
SECTIONS['main'][2]['Корреляция давлений']=[N('Время, мин'),N('Давление поверхности факт, атм'),N('Давление поверхности расчёт, атм',False),N('Давление забойное факт, атм',False),N('Давление забойное расчёт, атм',False),N('Расход, м³/мин',False)]
for key in ('design','redesign','main'):
    SECTIONS[key][2]['Карта проводимости']=[N('Расстояние от скважины, м'),N('Глубина TVD, м'),N('Проводимость, мД·м')]
    SECTIONS[key][2]['Профиль напряжений']=[N('Глубина TVD, м'),N('Напряжение, атм'),N('Градиент, кПа/м',False),N('Модуль Юнга, ГПа',False),N('Коэффициент Пуассона',False)]
SCHEMAS={LEGACY_VERSION:LEGACY_SECTIONS,V2_VERSION:V2_SECTIONS,V3_VERSION:V3_SECTIONS,VERSION:SECTIONS}
def schema_for(version,section):
    try:return SCHEMAS[version][section]
    except KeyError:raise ValueError('Раздел не предусмотрен в этой версии шаблона.') from None

# Each sheet is a first-class navigable leaf, plus an all-originals leaf.
LEAF_META={
 'Пробы воды':('Пробы и анализы воды','water'),
 'Партии реагентов':('Паспорта и партии реагентов','shield'),
 'Показатели партии':('Результаты входных испытаний','flask'),
 'Исходные данные':('Исходные данные скважины','table'),
 'Технические данные':('Технические характеристики','equipment'),
 'Параметры':('Параметры дизайна','design'),
 'Программа закачки':('Программа закачки','table'),
 'Материалы и рецептуры':('Жидкости, реагенты и проппант','recipe'),
 'Регламент работ':('Порядок проведения работ','clipboard'),
 'Компоновка':('Компоновка оборудования','equipment'),
 'Подготовка':('Подготовительные работы','clipboard'),
 'Хвостовик':('Схема хвостовика','design'),
 'Пакерный лист':('Пакерный лист','file'),
 'ЛКК №1':('ЛКК №1 · проверка готовности','clipboard'),
 'ЛКК':('ЛКК №2 · вода и жидкости','flask'),
 'ЛКК №3':('ЛКК №3 · оперативные замеры','pulse'),
 'Проппант и реагенты':('Контроль проппанта и реагентов','recipe'),
 'Замещение':('Замещение · запись','pressure'),
 'Измерения':('Первичные измерения','chart'),
 'Сводка':('Сводные показатели','table'),
 'Анализ давления':('Результаты анализа давления','pressure'),
 'Изменения':('Изменения проекта','revision'),
 'Программа план-факт':('Программа закачки · план и факт','table'),
 'Подача реагентов':('Подача химических реагентов','recipe'),
 'Матбаланс':('Материальный баланс','table'),
 'Статистика стадий':('Статистика стадий','table'),
 'Хронология':('Хронология работ','history'),
 'Акты':('Акты проведения работ','checkdoc'),
 'Технологический контроль':('Акт технологического контроля','shield'),
 'Пробы':('Пробы и результаты испытаний','flask'),
 'Акты отбора проб':('Акты отбора проб','checkdoc'),
 'Заключения':('Заключения и рекомендации','report'),
 'Параметры обработки':('Параметры обработки','table'),
 'Материалы':('Итоговые материалы','recipe'),
 'Пески и проппанты':('Пески и проппанты','proppant'),
 'Антиседиментационные добавки':('Антиседиментационные добавки (файбер)','fiber'),
 'Паспорта материалов':('Паспорта качества материалов','checkdoc'),
 'Испытания материалов':('Результаты входных испытаний материалов','flask'),
 'Инклинометрия':('Инклинометрия','survey'),
 'Сводка редизайн-факт':('Сводные показатели · редизайн и факт','compare'),
 'Программа редизайн-факт':('Программа закачки · редизайн и факт','table'),
 'Отклонения':('Отклонения и заключения','report'),
 'Подача реагентов во времени':('Подача реагентов · временные ряды','chart'),
 'Кривые анализа давления':('Кривые падения давления','pressure'),
 'Метод Хорнера':('График метода Хорнера','chart'),
 'Корреляция давлений':('Корреляция давлений','chart'),
 'Карта проводимости':('Карта проводимости · числовая сетка','chart'),
 'Профиль напряжений':('Вертикальный профиль напряжений','chart'),
 'Профили трещины':('Профили ширины и проводимости','chart'),
 'Развитие трещины':('Динамика геометрии трещины','chart')}
def hierarchy():
    result={}
    for section,(label,filename,tables) in SECTIONS.items():
        leaves=[]
        for name in tables:
            title,icon=LEAF_META[name]
            if section=='injection' and name=='Измерения':title='Нагнетательный и диагностические тесты · записи'
            if section=='mini' and name=='Измерения':title='Калибровочные тесты · записи'
            if section=='main' and name=='Измерения':title='Фактические данные закачки'
            if section=='redesign' and name=='Параметры':title='Уточнённые параметры'
            leaves.append({'key':name,'label':title,'icon':icon,'kind':'table'})
        leaves.append({'key':'documents','label':'Исходные документы','icon':'file','kind':'documents'})
        result[section]=leaves
    return result

# All examples deliberately artificial, NOT normal/acceptable operating specifications.
# Values follow the structure of real reference documents (lab report 90B/2024,
# field report 5105, frac design 70005), but every number is synthetic.
# Each sheet carries about ten rows; time sheets show dynamics for the charts.
WATER_INDICATORS=[['pH','ед. pH','6.9','='],['Общая минерализация','мг/л','210','='],
    ['Хлориды','мг/л','32','<'],['Общая жесткость','мг/л','180','='],
    ['Бикарбонаты','мг/л','165','='],['Железо общее','мг/л','0.3','<'],
    ['Сульфаты','мг/л','45','='],['Температура','°C','24','='],
    ['Удельная плотность','г/мл','0.998','='],['Цвет и запах','','Светлый, без запаха','=']]
REAGENTS=[['ДЕМО-гель WP-G','Гелеобразователь','D-001','Вязкость','сП','30'],
    ['ДЕМО-стабилизатор WP-CI','Стабилизатор','D-002','Внешний вид','','Однородная жидкость'],
    ['ДЕМО-сшиватель WP-DC','Сшиватель','D-003','Время сшивания','с','50'],
    ['ДЕМО-брейкер WP-CL','Брейкер','D-004','Активность','%','98'],
    ['ДЕМО-активатор WP-BC','Активатор брейкера','D-005','Внешний вид','','Однородная жидкость']]
LOT_ROWS=[['ДЕМО-проппант 20/40','Проппант','D-P'+str(i),'ДЕМО','Кварц 20/40','D-PAS-P'+str(i),'2026-01-01','2027-01-01','2026-01-1'+str(i%10),'т',25+i,'Синтетика'] for i in range(1,6)]+[
    ['ДЕМО-проппант 16/20','Проппант','D-Q'+str(i),'ДЕМО','Кварц 16/20','D-PAS-Q'+str(i),'2026-01-01','2027-01-01','2026-01-10','т',30+i,'Синтетика'] for i in range(1,6)]
FIBER_ROWS=[['ДЕМО-файбер','Волокно','D-F'+str(i),'ДЕМО','Файбер 12 мм','D-PAS-F'+str(i),'2026-01-01','2026-12-31','2026-01-10','кг',100+i*10,'Синтетика'] for i in range(1,6)]+[
    ['ДЕМО-добавка АС','Антиседиментационная добавка','D-A'+str(i),'ДЕМО','АС-2','D-PAS-A'+str(i),'2026-01-01','2026-12-31','2026-01-10','кг',50+i*5,'Синтетика'] for i in range(1,6)]
PLAN_ROWS=[[1,'Подушка','ДЕМО-линейный гель',34,4.5,0,0,'Синтетика']]+[
    [i,'Стадия с проппантом '+str(i-1),'ДЕМО-сшитый гель',30,4.5,(i-1)*100,30*(i-1)*100,'Синтетика'] for i in range(2,11)]
PLAN_FACT_ROWS=[[i,'Подушка' if i==1 else 'Стадия с проппантом '+str(i-1),'м³',34 if i==1 else 30,
    33.5 if i==1 else round(30+i/10,1),0 if i==1 else (i-1)*100,0 if i==1 else (i-1)*100-5,'Синтетика'] for i in range(1,11)]
MAIN_TIMES=list(range(0,101,5))
MAIN_PRESSURE=[380,395,410,420,430,440,448,452,450,455,460,458,462,465,460,458,455,450,445,440,435]
MAIN_CONC=[0,0,100,100,200,200,300,300,400,400,500,500,600,600,700,700,800,800,900,900,0]
def main_rows():
    rows=[];mass=0
    for i,t in enumerate(MAIN_TIMES):
        if i:mass+=round(12.2*MAIN_CONC[i],1)
        rows.append([t,MAIN_PRESSURE[i],MAIN_PRESSURE[i]-60,0 if i==0 else 4.5,round(3.6*t,1),
            MAIN_CONC[i],max(0,MAIN_CONC[i]-5) if MAIN_CONC[i] else 0,round(mass,1),40+i%3,round(24+t/10,1)])
    return rows
INJ_TIMES=[0,1,2,3,5,7,10,15,20,25,30]
INJ_PRESSURE=[50,120,200,280,360,420,450,445,400,340,280]
def inj_rows(m):
    return [[t,INJ_PRESSURE[i]+m,INJ_PRESSURE[i]-30+m,4.5 if t<=10 else 0,round(4.5*min(t,10),1),
        None,None,None,None,25] for i,t in enumerate(INJ_TIMES)]
PARAMS_DESIGN=[['Тип системы жидкости','','Водный гель','Синтетика'],['Объём подушки','м³','34','Синтетика'],
    ['Объём основной жидкости','м³','323.8','Синтетика'],['Расход закачки','м³/мин','4.5','Синтетика'],
    ['Масса проппанта общая','кг','110000','Синтетика'],['Проппант 20/40','кг','33000','Синтетика'],
    ['Проппант 16/20','кг','77000','Синтетика'],['Максимальная концентрация проппанта','кг/м³','900','Синтетика'],
    ['Полудлина трещины','м','229.5','Синтетика'],['Закреплённая высота трещины','м','45','Синтетика']]
PARAMS_INPUT=[['Пластовое давление','атм','270','Синтетика'],['Эффективная проницаемость','мД','0.5','Синтетика'],
    ['Пористость','д.ед.','0.18','Синтетика'],['Температура пласта','°C','85','Синтетика'],
    ['Нефтенасыщенная толщина','м','24','Синтетика'],['Вязкость нефти','сП','1.58','Синтетика'],
    ['Плотность нефти','г/см³','0.873','Синтетика'],['Глубина залегания пласта','м','2677.5','Синтетика'],
    ['Радиус дренирования','м','300','Синтетика'],['Обводнённость продукции','%','44','Синтетика']]
PARAMS_TECH=[['Эксплуатационная колонна','мм','178','Синтетика'],['Диаметр НКТ','мм','88.9','Синтетика'],
    ['Глубина спуска пакера','м','2652','Синтетика'],['Интервал перфорации от','м','4364.56','Синтетика'],
    ['Интервал перфорации до','м','4365.10','Синтетика'],['Текущий забой','м','4390','Синтетика'],
    ['Объём непродавки','м³','2.2','Синтетика'],['Расчётный объём продавки','м³','27.4','Синтетика'],
    ['Плотность перфорации','отв/м','10','Синтетика'],['Зенитный угол в интервале','°','90.2','Синтетика']]
COMPLETION=[['Пакер якорный','D-E1',2652,112,'Синтетика'],['Переводник 127/114','D-E2',3149,114,'Синтетика'],
    ['Циркуляционный клапан','D-E3',3486,99,'Синтетика'],['Пакер гидромеханический','D-E4',3557,146,'Синтетика'],
    ['Муфта ГРП','D-E5',3627,99,'Синтетика'],['Сбойная муфта','D-E6',3767,99,'Синтетика'],
    ['Гидравлический якорь','D-E7',3948,114,'Синтетика'],['Обратный клапан','D-E8',4141,99,'Синтетика'],
    ['Башмак хвостовика','D-E9',4390,127,'Синтетика'],['Заглушка','D-E10',4413,127,'Синтетика']]
TAILPIPE=[['Хвостовик секция '+str(i),2652+i*150,2652+(i+1)*150,114,'Синтетика'] for i in range(10)]
PACKERS=[['ДЕМО-пакер П'+str(i),'D-PACK-'+str(i),2650+i*150,'Смонтирован','Синтетика'] for i in range(1,11)]
PREP_WORKS=['Опробование колонны','Перфорация интервала','Спуск компоновки','Посадка пакера',
    'Опрессовка НКТ','Закачка дубл. шара','Проверка герметичности','Установка арматуры','Обвязка куста','Готовность к ГРП']
PREPARATION=[[w,'2026-01-0'+str(i%9+1),'Выполнено','D-DOC-'+str(i+1),'Синтетика'] for i,w in enumerate(PREP_WORKS)]
CHECKS=['Давление опрессовки подтверждено','Арматура исправна','Емкости подготовлены','Жидкость завезена',
    'Проппант принят','Лаборатория на кусте','Связь проверена','Насосы опрессованы','Безопасность инструктирована','Готовность подтверждена']
CHECKLIST_ROWS=[[c,'Выполнено','Синтетика'] for c in CHECKS]
MATERIAL_ROWS=[['ДЕМО-гель WP-G','Гелеобразователь','кг',4200,4180,'D-001','Синтетика'],
    ['ДЕМО-стабилизатор WP-CI','Стабилизатор','л',540,535,'D-002','Синтетика'],
    ['ДЕМО-сшиватель WP-DC','Сшиватель','л',1080,1075,'D-003','Синтетика'],
    ['ДЕМО-брейкер WP-CL','Брейкер','л',900,890,'D-004','Синтетика'],
    ['ДЕМО-активатор WP-BC','Активатор','л',360,358,'D-005','Синтетика'],
    ['ДЕМО-проппант 20/40','Проппант','кг',33000,32900,'D-P1','Синтетика'],
    ['ДЕМО-проппант 16/20','Проппант','кг',77000,76900,'D-Q1','Синтетика'],
    ['ДЕМО-файбер','Антиседиментационная добавка','кг',150,148,'D-F1','Синтетика'],
    ['ДЕМО-вода','Техническая вода','м³',360,358,'','Синтетика'],
    ['ДЕМО-кислота','Обработка призабойной зоны','м³',12,12,'D-K1','Синтетика']]
SUMMARY_ROWS=[['Объём жидкости','м³',363.9,358.4,'Синтетика'],['Масса проппанта','кг',110000,109800,'Синтетика'],
    ['Расход закачки','м³/мин',4.5,4.4,'Синтетика'],['Давление максимальное','атм',465,462,'Синтетика'],
    ['Время операции','мин',100,102,'Синтетика'],['Объём подушки','м³',34,33.5,'Синтетика'],
    ['Концентрация максимальная','кг/м³',900,895,'Синтетика'],['Эффективность жидкости','%',52,51.8,'Синтетика'],
    ['Давление закрытия','атм',203.7,204.1,'Синтетика'],['Полудлина трещины','м',229.5,228.0,'Синтетика']]

DEMO_DATA={
 'water':{'Пробы воды':[['D-W1','2026-01-10','ДЕМО-источник',name,unit,value,cond,'Синтетика'] for name,unit,value,cond in WATER_INDICATORS],
          'Партии реагентов':[[r[0],r[1],r[2]+suffix,'ДЕМО','D-PASSPORT-'+r[2]+suffix,'2026-01-01','2026-12-31',r[3],r[4],r[5],'Синтетика'] for r in REAGENTS for suffix in ('','-Б')]},
 'design':{'Параметры':PARAMS_DESIGN,'Программа закачки':PLAN_ROWS},
 'equipment':{'Компоновка':COMPLETION,'Подготовка':PREPARATION},
 'quality':{'ЛКК':[['D-Q'+str(i+1),'2026-01-10','ДЕМО-точка',t,'Вязкость','сП','30',str(v),'D-001','Синтетика']
    for i,(t,v) in enumerate(zip([0,2,5,10,15,20,30,40,50,60],[14.5,18.9,24.0,28.0,29.5,30.0,30.2,30.4,30.6,31.0]))]},
 'redesign':{'Параметры':[[p[0],p[1],str(round(float(p[2])*1.04,1)) if p[2].replace('.','',1).isdigit() else p[2],'Уточнение после тестов; синтетика'] for p in PARAMS_DESIGN],
             'Программа закачки':[[r[0],r[1],r[2],round(r[3]*1.04,1),r[4],r[5],round(r[6]*1.04,1),r[7]] for r in PLAN_ROWS],
             'Изменения':[[p[0],p[2],str(round(float(p[2])*1.04,1)),p[1],'Результаты мини-ГРП; синтетика'] for p in PARAMS_DESIGN[1:]]},
 'field':{'Матбаланс':[[m[0],m[5],m[2],round(m[3]*1.2,1),m[3],round(m[3]-m[4],1),round(m[3]*0.98,1),m[4],'Синтетика'] for m in MATERIAL_ROWS],
          'Сводка':SUMMARY_ROWS},
 'acceptance':{'Акты':[['Акт проведения ГРП','D-A1','2026-01-10','Подписан','demo_acceptance.pdf','Синтетика'],
    ['Акт технологического контроля','D-A2','2026-01-10','Подписан','demo_control.pdf','Синтетика'],
    ['Акт инвентаризации материалов','D-A3','2026-01-10','Подписан','','Синтетика'],
    ['Акт приёма жидкости','D-A4','2026-01-10','Подписан','','Синтетика'],
    ['Акт отбора проб воды','D-A5','2026-01-10','Подписан','','Синтетика'],
    ['Акт замера параметров','D-A6','2026-01-10','Подписан','','Синтетика'],
    ['Акт готовности оборудования','D-A7','2026-01-10','Подписан','','Синтетика'],
    ['Акт освидетельствования работ','D-A8','2026-01-10','Подписан','','Синтетика'],
    ['Акт возврата остатков','D-A9','2026-01-10','Подписан','','Синтетика'],
    ['Акт завершения стадии','D-A10','2026-01-10','Подписан','','Синтетика']]},
 'post_control':{'Пробы':[['D-POST-'+str(i+1),'2026-01-1'+str(i%10),'Контроль после ГРП','ДЕМО-точка','Вязкость','сП',str(39-i/2),'D-TEST','Синтетика'] for i in range(10)]},
 'final':{'Сводка':SUMMARY_ROWS,
          'Заключения':[[s,'Синтетическая запись для проверки интерфейса','ДЕМО'] for s in
            ['Общие сведения','Входной контроль','Дизайн','Подготовка','Диагностика','Основной ГРП','Материальный баланс','Качество работ','Отклонения','Рекомендации']]},
}
for key,m in [('injection',0),('mini',40),('main',0)]:
    DEMO_DATA[key]={'Измерения':main_rows() if key=='main' else inj_rows(m),
                    'Сводка':SUMMARY_ROWS if key=='main' else [['Максимальное давление','атм',str(450+m),'Синтетика'],
                        ['Объём закачки','м³','45','Синтетика'],['Время записи','мин','30','Синтетика'],
                        ['Расход максимальный','м³/мин','4.5','Синтетика'],['Тип записи','','ДЕМО-'+key,'Синтетика'],
                        ['Давление в конце записи','атм',str(280+m),'Синтетика'],['Давление закрытия','атм',str(203.7+m/10),'Синтетика'],
                        ['Эффективность жидкости','%','51.8','Синтетика'],['Температура','°C','25','Синтетика'],
                        ['Качество записи','','Полная','Синтетика']]}
# Synthetic rows cover every V2/V3 leaf. Deliberately non-production values.
EXTRA_DEMO={
 'water':{'Показатели партии':[[r[0],r[2]+suffix,r[3],r[4],r[5],'Соответствует паспорту','D-TEST','Синтетика'] for r in REAGENTS for suffix in ('','-Б')]},
 'design':{'Исходные данные':PARAMS_INPUT,'Технические данные':PARAMS_TECH,
  'Материалы и рецептуры':MATERIAL_ROWS,
  'Регламент работ':[[i+1,w,'Синтетика'] for i,w in enumerate(PREP_WORKS)]},
 'equipment':{'Хвостовик':TAILPIPE,'Пакерный лист':PACKERS},
 'quality':{'ЛКК №1':CHECKLIST_ROWS,
  'ЛКК №3':[['D-Q3-'+str(i+1),'2026-01-10','ДЕМО-точка',10*(i+1),40-i/2,24+i/5,'Синтетика'] for i in range(10)],
  'Проппант и реагенты':[[m[0],m[5],'Проверка атрибута','', 'Соответствует','Синтетика'] for m in MATERIAL_ROWS]},
 'injection':{'Замещение':[[i,50+i*5,30+i*3,0.5,round(0.5*i,1),None,None,None,None,25] for i in range(11)],
  'Анализ давления':[['Давление закрытия','атм','203.7','Синтетика'],['Эффективность жидкости','%','51.8','Синтетика'],
    ['Градиент закрытия','атм/м','0.076','Синтетика'],['Время закрытия','мин','7','Синтетика'],
    ['Начальное давление спада','атм','445','Синтетика'],['Конечное давление спада','атм','280','Синтетика'],
    ['Объём теста','м³','45','Синтетика'],['Расход теста','м³/мин','4.5','Синтетика'],
    ['Тип анализа','','Спад после остановки','Синтетика'],['Качество анализа','','ДЕМО','Синтетика']]},
 'mini':{'Анализ давления':[['Давление закрытия','атм','243.7','Синтетика'],['Эффективность жидкости','%','48.2','Синтетика'],
    ['Градиент закрытия','атм/м','0.091','Синтетика'],['Время закрытия','мин','9','Синтетика'],
    ['Начальное давление спада','атм','485','Синтетика'],['Конечное давление спада','атм','320','Синтетика'],
    ['Объём теста','м³','45','Синтетика'],['Расход теста','м³/мин','4.5','Синтетика'],
    ['Тип анализа','','Спад после остановки','Синтетика'],['Качество анализа','','ДЕМО','Синтетика']]},
 'redesign':{'Материалы и рецептуры':[[m[0],m[1],m[2],round(m[3]*1.04,1),m[4],m[5],'Синтетика'] for m in MATERIAL_ROWS]},
 'main':{'Программа план-факт':PLAN_FACT_ROWS,'Подача реагентов':MATERIAL_ROWS},
 'field':{'Статистика стадий':[[i+1,'2026-01-1'+str(i%10),'Успешно',36.4,35.8,11000,10980,'Синтетика'] for i in range(10)],
  'Хронология':[[w,'08:0'+str(i),'08:4'+str(i),40,'Синтетика'] for i,w in enumerate(PREP_WORKS)],
  'Программа план-факт':PLAN_FACT_ROWS},
 'acceptance':{'Технологический контроль':CHECKLIST_ROWS},
 'post_control':{'Акты отбора проб':[['D-TEST-'+str(i+1),'2026-01-1'+str(i%10),'Контроль после ГРП','Синтетика'] for i in range(10)],
  'Заключения':[['ДЕМО-раздел '+str(i+1),'Тестовый сценарий, не инженерное заключение','ДЕМО'] for i in range(10)]},
 'final':{'Параметры обработки':PARAMS_DESIGN,'Материалы':MATERIAL_ROWS}}
for key,tables in EXTRA_DEMO.items():DEMO_DATA[key].update(tables)
DEMO_DATA['water'].update({
 'Пески и проппанты':LOT_ROWS,
 'Антиседиментационные добавки':FIBER_ROWS,
 'Паспорта материалов':[[r[0],r[2],r[5],'2026-01-01','ДЕМО','demo_material_passport.pdf','Синтетика'] for r in LOT_ROWS],
 'Испытания материалов':[[r[0],r[2],'2026-01-10','ДЕМО-показатель','%','9'+str(i),'≥ 80','ДЕМО-паспорт '+r[5]+', ред. 1','D-MAT-TEST','Синтетика'] for i,r in enumerate(LOT_ROWS)]})
for name in ('Компоновка','Хвостовик','Пакерный лист'):
    DEMO_DATA['design'][name]=deepcopy(DEMO_DATA['equipment'][name])
DEMO_DATA['design']['Инклинометрия']=[[i*300,round(min(90,i*9.5),1),round(20+i*30,1),round(i*300*0.96,1),'Синтетика'] for i in range(10)]
DEMO_DATA['comparison']={
 'Сводка редизайн-факт':[[s[0],s[1],s[3],s[2],'demo_frac_redesign.xlsx','demo_frac_actual.xlsx','Синтетика'] for s in SUMMARY_ROWS],
 'Программа редизайн-факт':[[r[0],r[1],r[4],r[3],r[6],r[5],'demo_frac_redesign.xlsx','demo_frac_actual.xlsx','Синтетика'] for r in PLAN_FACT_ROWS],
 'Отклонения':[[s[0],'Отклонение факта от редизайна в пределах 2 %','Условная причина','ДЕМО'] for s in SUMMARY_ROWS]}

# Explicit synthetic observations for the new V4 sheets. No inference from PDF images.
for key in ('injection','mini','main'):
    DEMO_DATA[key]['Подача реагентов во времени']=[
        [i*3,agent,round((0.6+i*.13)*factor,3),round((i*.6+.065*i*(i+1))*3*factor,3)]
        for agent,factor in [('ДЕМО-гель',1),('ДЕМО-сшиватель',.65),('ДЕМО-деструктор',.32)]
        for i in range(12)]
for key in ('injection','mini'):
    DEMO_DATA[key]['Кривые анализа давления']=[[i*2,round(210-30*(i+1)**.45,3),round(7*(i+1)**.2,3)] for i in range(1,13)]
for key,f in [('design',1),('redesign',.92),('main',.85)]:
    DEMO_DATA[key]['Профили трещины']=[[i*10,round((4.8-.29*i)*f,3),round(max(0,3.8-.34*i)*f,3),round(max(0,140-12*i)*f,3),round((25-.9*i)*f,3)] for i in range(11)]
    DEMO_DATA[key]['Развитие трещины']=[[i*5,round((10+i*8)*f,2),round((8+i*1.6)*f,2),round((1.5+i*.25)*f,2)] for i in range(12)]

for key in ('injection','mini'):
    from math import log10
    DEMO_DATA[key]['Метод Хорнера']=[[round(1+30/i,4),round(125+40*log10(1+30/i)+sin_i,3),round(125+40*log10(1+30/i),3)] for i,sin_i in [(i,(-1)**i*.5) for i in range(1,13)]]
DEMO_DATA['main']['Корреляция давлений']=[[i*3,380+i*4+(i%3)*3,381+i*4,450+i*5,451+i*5,3+i*.15] for i in range(12)]
for key,f in [('design',1),('redesign',.92),('main',.85)]:
    DEMO_DATA[key]['Карта проводимости']=[[i*10,2550+j*2,round(max(0,(140-12*i)*(1-abs(j-5)/6))*f,2)] for i in range(11) for j in range(11)]
    DEMO_DATA[key]['Профиль напряжений']=[[2550+i*2,round(290+3*i+4*(i%3),2),12+i*.1,round(18+i*.3,2),round(.23+i*.002,3)] for i in range(12)]


def _style(ws,row):
    for cell in ws[row]:
        cell.font=Font(name='Calibri',bold=True,color='FFFFFF')
        cell.fill=PatternFill('solid',fgColor='244C70')
        cell.alignment=Alignment(wrap_text=True,vertical='center')
        ws.column_dimensions[get_column_letter(cell.column)].width=max(16,min(35,len(str(cell.value or ''))+5))
    ws.row_dimensions[row].height=30

def _bytes(w):
    b=BytesIO();w.save(b);return b.getvalue()

def book(section,context,demo=False,version=VERSION):
    title,filename,tables=schema_for(version,section)
    w=Workbook();ws=w.active;ws.title=META
    ws.append([version,section])
    for h,k in META_FIELDS:ws.append([h,context.get(k)])
    ws.append(['Тип данных','СИНТЕТИЧЕСКИЕ' if demo or is_demo(context) else 'РАБОЧИЕ'])
    ws.append(['Описание',title])
    ws.append(['Внимание','Синтетический пример — не производственные параметры.' if demo else 'Предварительный формат FracLab. Проверьте принадлежность и единицы. Вводите значения, не формулы.'])
    if version==VERSION:ws.append(['Дата измерений / версии',context.get('measurement_date')])
    ws.column_dimensions['A'].width=24;ws.column_dimensions['B'].width=75;_style(ws,1);ws.column_dimensions['B'].width=75
    for name,cols in tables.items():
        tab=w.create_sheet(name);tab.append([h for h,_,_ in cols]);_style(tab,1);tab.freeze_panes='A2'
        if demo:
            for r in DEMO_DATA.get(section,{}).get(name,[]):tab.append([str(v) if typ=='text' and v is not None else v for v,(_,typ,_) in zip(r,cols)])
        tab.auto_filter.ref=f'A1:{get_column_letter(len(cols))}{max(2,tab.max_row)}'
    guide=w.create_sheet('Инструкция');guide.append(['Таблица','Обязательные поля']);_style(guide,1)
    for name,cols in tables.items():guide.append([name,'; '.join(h for h,_,req in cols if req)])
    guide.append(['Заполнение','Можно оставить целый лист пустым, если нет соответствующего исследования. Нужна хотя бы одна строка данных. Не заполняйте пропуски нулями; не меняйте заголовки и единицы.'])
    guide.append(['Идентификация','ДО, месторождение, скважина, куст, операция и стадия должны совпадать с выбранной веткой.'])
    guide.append(['Оригиналы','PDF, исходные файлы подрядчика и методики прикрепляются отдельно. Статус загрузки не подтверждает инженерное заключение.'])
    guide.column_dimensions['A'].width=30;guide.column_dimensions['B'].width=115
    for row in guide.iter_rows(min_row=2):row[1].alignment=Alignment(wrap_text=True);guide.row_dimensions[row[0].row].height=48
    return ('demo_' if demo else '')+filename,_bytes(w)

def is_demo(context):
    return str(context.get('organization') or '').startswith('ДЕМО') and str(context.get('well') or '').startswith('DEMO-')

def check_zip(payload):
    if len(payload)>MAX_FILE:raise ValueError('Excel для структурированного импорта — до 40 МиБ.')
    with ZipFile(BytesIO(payload)) as z:
        if len(z.infolist())>3000 or sum(f.file_size for f in z.infolist())>MAX_UNPACKED:
            raise ValueError('Превышен лимит распакованного Excel.')
        if any(f.flag_bits&1 for f in z.infolist()):raise ValueError('Защищённый Excel не поддерживается.')

def _convert(cell,typ,required,at):
    value=cell.value
    if value is None or value=='':
        if required:raise ValueError(f'{at}: обязательное поле не заполнено.')
        return None
    if cell.data_type in ('f','e'):raise ValueError(f'{at}: формулы и ошибки Excel недопустимы; используйте значения.')
    if typ=='number':
        try:
            if isinstance(value,bool):raise ValueError()
            value=float(str(value).replace(',','.'))
            if not isfinite(value) or abs(value)>1e15:raise ValueError()
        except (ValueError,TypeError):raise ValueError(f'{at}: требуется конечное число.') from None
        return value
    if typ=='date':
        try:
            if isinstance(value,datetime):return value.date().isoformat()
            if isinstance(value,date):return value.isoformat()
            return date.fromisoformat(str(value)).isoformat() if '-' in str(value) else datetime.strptime(str(value),'%d.%m.%Y').date().isoformat()
        except ValueError:raise ValueError(f'{at}: дата ГГГГ-ММ-ДД или ДД.ММ.ГГГГ.') from None
    if isinstance(value,(date,datetime)):value=value.isoformat()
    value=str(value).strip()
    if not value and required:raise ValueError(f'{at}: пустое значение.')
    if len(value)>2000:raise ValueError(f'{at}: слишком длинное значение.')
    return value or None

def parse(payload,section,context=None):
    """Return None for a native XLSX, or validated data with row provenance."""
    check_zip(payload)
    try:w=load_workbook(BytesIO(payload),read_only=True,data_only=False,keep_links=False)
    except Exception as e:raise ValueError('Не удалось прочитать Excel.') from e
    try:
        if META not in w or w[META]['A1'].value not in SCHEMAS:
            # Do not silently downgrade an identifiable broken template.
            if META in w and str(w[META]['A1'].value or '').startswith('GRP_STAGE'):
                raise ValueError('Неизвестная версия шаблона операции.')
            return None
        ws=w[META]
        if ws['B1'].value!=section:raise ValueError('Файл относится к другому разделу операции.')
        version=ws['A1'].value
        title,filename,tables=schema_for(version,section)
        meta={}
        for i,(h,k) in enumerate(META_FIELDS,2):
            if ws.cell(i,1).value!=h or ws.cell(i,2).data_type in ('f','e'):raise ValueError('Повреждён паспорт шаблона: '+h)
            v=ws.cell(i,2).value
            if k=='stage':
                if isinstance(v,bool) or not re.fullmatch(r'(?:0|[1-9][0-9]{0,3})',str(v).strip()):raise ValueError('Номер стадии — целое число 0–9999.')
                meta[k]=int(v)
            else:meta[k]=str(v or '').strip()
            if k!='pad' and meta[k]=='':raise ValueError('Заполните паспорт: '+h)
        if ws['A8'].value!='Тип данных' or ws['B8'].value not in ('СИНТЕТИЧЕСКИЕ','РАБОЧИЕ'):raise ValueError('Не указан тип данных шаблона.')
        demo=ws['B8'].value=='СИНТЕТИЧЕСКИЕ'
        measurement_date=None
        if version==VERSION and ws['A11'].value=='Дата измерений / версии':measurement_date=_convert(ws['B11'],'date',False,'Паспорт!B11')
        if context is not None:
            for h,k in META_FIELDS:
                expected=context.get(k) or (0 if k=='stage' else '')
                if meta[k]!=expected:raise ValueError('Паспорт не совпадает с выбранной веткой: '+h+'.')
        if demo and not is_demo(meta):raise ValueError('Синтетические данные допускаются только в ДЕМО-организации на скважине DEMO-…')
        if not demo and is_demo(meta):raise ValueError('На ДЕМО-скважине укажите тип СИНТЕТИЧЕСКИЕ.')
        if set(w.sheetnames)-({META,'Инструкция'}|set(tables)):raise ValueError('В шаблоне есть неизвестные листы.')
        out=[];count=0
        for name,cols in tables.items():
            if name not in w:raise ValueError('Не найден лист '+name)
            sh=w[name];headers=[h for h,_,_ in cols]
            if sh.max_row>MAX_ROWS+1 or sh.max_column>len(headers)+8:raise ValueError('Слишком большая таблица: '+name)
            rows=sh.iter_rows();first=next(rows,[])
            if [c.value for c in first[:len(headers)]]!=headers or any(c.value is not None for c in first[len(headers):]):raise ValueError('Заголовки не совпадают с шаблоном: '+name)
            data=[];last_x=None
            for i,cells in enumerate(rows,2):
                if not any(c.value is not None for c in cells):continue
                if len(cells)<len(headers) or any(c.value is not None for c in cells[len(headers):]):raise ValueError(f'{name}!{i}: неожиданные столбцы.')
                vals=[_convert(c,typ,req,f'{name}!{get_column_letter(j)}{i}') for j,(c,(_,typ,req)) in enumerate(zip(cells,cols),1)]
                if name in ('Измерения','Замещение','Программа закачки','Программа план-факт','Программа редизайн-факт'):
                    x=vals[0]
                    if x<0 or (name in ('Программа закачки','Программа план-факт','Программа редизайн-факт') and (x!=int(x) or x<1)) or (last_x is not None and x<=last_x):
                        raise ValueError(f'{name}!A{i}: время/шаг должны строго возрастать; разделите независимые тесты по файлам.')
                    last_x=x
                data.append({'row':i,'values':vals});count+=1
                if count>MAX_ROWS:raise ValueError('Более 10 000 строк в файле.')
            out.append({'name':name,'columns':headers,'types':[t for _,t,_ in cols],'rows':data})
        if not count:raise ValueError('Шаблон пуст. Заполните хотя бы одну строку.')
        return {'version':version,'section':section,'synthetic':demo,'context':meta,'measurement_date':measurement_date,'tables':out,'row_count':count,'warnings':warnings(out)}
    finally:w.close()

def warnings(tables):
    """Data-quality diagnostics only. No engineering approval or normative inference."""
    issues=[]
    def warn(sheet,row,code,message):
        if len(issues)<2000:issues.append(dict(sheet=sheet,row=row,severity='warning',code=code,message=message))
    for t in tables:
        name=t['name']; headers=t['columns']; seen=set()
        for r in t['rows']:
            v=dict(zip(headers,r['values'])); row=r['row']; signature=tuple(r['values'])
            if signature in seen:warn(name,row,'duplicate_row','Повтор строки; проверьте, отдельное ли это измерение.')
            seen.add(signature)
            if v.get('Условие') not in (None,'=','<','>','<=','>=','≤','≥'):
                warn(name,row,'comparator','Неизвестный знак условия; сверить с исходником.')
            if v.get('Дата изготовления') and v.get('Годен до') and v['Годен до']<v['Дата изготовления']:
                warn(name,row,'lot_dates','Дата окончания срока раньше даты изготовления.')
            if name=='Испытания материалов' and v.get('Требование') and not v.get('Источник требования'):
                warn(name,row,'missing_requirement_source','Требование без источника: укажите паспорт, документ и его редакцию. Соответствие не подтверждено.')
            if name in ('Сводка редизайн-факт','Программа редизайн-факт') and not (v.get('Источник редизайна') and v.get('Источник факта')):
                warn(name,row,'missing_comparison_source','Укажите источники редизайна и фактических данных; сравнение не подтверждено.')
            if v.get('Глубина от, м') is not None and v.get('Глубина до, м') is not None and v['Глубина до, м']<v['Глубина от, м']:
                warn(name,row,'depth_order','Конечная глубина меньше начальной.')
            for h,val in v.items():
                if isinstance(val,(int,float)) and val<0 and any(k in h.lower() for k in ('объём','расход','количество','концентрация','масса','проппант план','проппант факт','остаток','завезено','перед операцией','продолжительность')):
                    warn(name,row,'negative_quantity',h+': отрицательное значение; сверить с исходником.')
    return issues

def dataset_summary(dataset):
    counts={t['name']:{'rows':len(t['rows']),'warnings':0} for t in dataset['tables']}
    for issue in dataset.get('warnings',[]):
        if issue['sheet'] in counts:counts[issue['sheet']]['warnings']+=1
    return {'version':dataset['version'],'tables':counts,'warnings':len(dataset.get('warnings',[]))}

def chart(dataset,sheet,channel):
    table=next((x for x in dataset['tables'] if x['name']==sheet),None)
    if not table or sheet not in ('Измерения','Замещение','Программа закачки','Программа план-факт','Программа редизайн-факт','Подача реагентов во времени','Кривые анализа давления','Профили трещины','Развитие трещины','Метод Хорнера','Корреляция давлений','Профиль напряжений'):raise ValueError('График доступен для временного ряда или программы закачки.')
    if not 1<=channel<len(table['columns']) or table['types'][channel]!='number':raise ValueError('Выберите числовой показатель.')
    pts=[[r['values'][0],r['values'][channel],r['row']] for r in table['rows'] if r['values'][channel] is not None]
    if not pts:raise ValueError('Нет числовых значений в выбранном канале.')
    h=table['columns'][channel]
    if sheet=='Подача реагентов во времени':
        groups={}
        for r in table['rows']:
            v=r['values']
            if v[channel] is not None:groups.setdefault(v[1],[]).append([v[0],v[channel],r['row']])
        return {'axes':[table['columns'][0],h,None,None],'curves':[dict(points=sorted(p),axis='left',mode='line',label=k+' · '+h) for k,p in groups.items()]}
    return {'axes':[table['columns'][0],h,None,None],'curves':[dict(points=pts,axis='left',mode='line',label=h)]}

def _lab_demo(key,edition=DEMO_EDITION,ctx=None):
    ctx=ctx or demo_context(edition)
    filename,payload=templates.workbook(key)
    w=load_workbook(BytesIO(payload))
    report='DEMO-LAB-'+edition
    if key=='report':
        data=[[ctx['organization'],ctx['field'],ctx['well'],ctx['pad'],report,date(2026,1,10),date(2026,1,10),'ДЕМО-источник',85]]
        # Water composition and recipes recreate the reference report 90B/2024 layout.
        water=[['pH','ед. pH',6.68,'='],['Минерализация','мг/л',24.45,'='],['Хлориды','мг/л',8.0,'<'],
               ['Железо общее','мг/л',0.20,'<'],['Общая жесткость','мг-экв/л',0.3,'<'],['Бикарбонаты','мг/л',36.29,'<'],
               ['Сульфаты','мг/л',2.0,'<'],['Общая минерализация (TDS)','мг/л',24.45,'=']]
        recipes=[['Линейный гель DEMO','Гелеобразователь','ДЕМО-гель WP-G 40-45','кг/м3',4.0,None,'1620'],
                 ['Линейный гель DEMO','Стабилизатор pH-деэмульгатор','ДЕМО-стабилизатор WP-CI м.2','л/м3',1.5,None,'WCI2-143/24'],
                 ['Сшитый гель DEMO','Гелеобразователь','ДЕМО-гель WP-G 40-45','кг/м3',4.0,None,'1620'],
                 ['Сшитый гель DEMO','Стабилизатор pH-деэмульгатор','ДЕМО-стабилизатор WP-CI м.2','л/м3',1.5,None,'WCI2-143/24'],
                 ['Сшитый гель DEMO','Сшиватель','ДЕМО-сшиватель WP-DC','л/м3',3.0,None,'WDC-124/24'],
                 ['Сшитый гель DEMO','Брейкер','ДЕМО-брейкер WP-CL м.НТ2','л/м3',1.5,4.5,'WCH2-122/24'],
                 ['Сшитый гель DEMO','Активатор брейкера','ДЕМО-активатор WP-BC','л/м3',1.0,1.5,'WBC-510/23']]
        for name,records,offset in [('Паспорт',data,3),('Состав воды',water,2),('Рецептуры',recipes,2)]:
            for i,row in enumerate(records,offset):
                for j,v in enumerate(row,1):w[name].cell(i,j,v)
    elif key=='hydration':
        # Reference hydration table of report 90B/2024: 17 points, two series.
        times=[1,2,3,5,7,9,11,13,15,17,19,21,23,25,27,30,60]
        reference=[15.5,19.6,24.6,27.1,29.0,29.6,30.0,30.0,30.0,30.0,30.1,30.4,30.5,30.5,30.5,30.8,31.0]
        fact=[14.0,18.1,23.1,25.6,27.5,28.1,28.5,28.5,28.5,28.5,28.6,28.9,29.0,29.0,29.0,29.3,29.5]
        for row,(x,v,lo,hi,series) in enumerate([(x,v,v-1.5,v+1.5,'DEMO-'+edition+' референс') for x,v in zip(times,reference)]+
                [(x,v,None,None,'DEMO-'+edition+' факт') for x,v in zip(times,fact)],2):
            for j,val in enumerate([series,x,v,lo,hi,24,511],1):w.active.cell(row,j,val)
    elif key=='temperature':
        # Reference viscosity/temperature table of report 90B/2024: 17 points each.
        temps=[8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40]
        reference=[33.9,33.2,32.8,32.1,31.9,31.3,30.9,30.3,30.0,29.3,29.1,28.2,28.0,27.4,26.8,26.4,25.8]
        fact=[32.4,31.7,31.3,30.6,30.4,29.8,29.4,28.8,28.5,27.8,27.6,26.7,26.5,25.9,25.3,24.9,24.3]
        for row,(t,v,series) in enumerate([(t,v,'DEMO-'+edition+' референс') for t,v in zip(temps,reference)]+
                [(t,v,'DEMO-'+edition+' факт') for t,v in zip(temps,fact)],2):
            for j,val in enumerate([series,t,v,None,None,511],1):w.active.cell(row,j,val)
    elif key=='sst':
        # Shear-sensitivity cycles: alternating 511/100 1/s modes with recovery.
        times=[0,2,5,10,15,20,25,30,35,40,45,50,55]
        viscosity=[40,120,850,150,1000,160,1050,150,1000,140,900,120,800]
        shear=[511,511,100,511,100,511,100,511,100,511,100,511,100]
        for i,(t,v,s) in enumerate(zip(times,viscosity,shear),2):
            for j,val in enumerate(['DEMO-'+edition+' сдвиг',t,v,58,s,None,None,None],1):w.active.cell(i,j,val)
    elif key=='stability':
        # Two breaker recipes, viscosity decay and heating ramp to 85 C.
        times=[0,5,10,20,30,40,50,60,70,80,90,100]
        series={'DEMO-'+edition+' 1,5+1,0':[1450,900,800,700,600,520,450,380,320,260,200,150],
                'DEMO-'+edition+' 3,5+1,5':[1500,1000,880,760,640,540,450,360,280,200,120,60]}
        temps=[25,40,60,75,85,85,85,85,85,85,85,85]
        row=2
        for name,values in series.items():
            for t,v,tp in zip(times,values,temps):
                for j,val in enumerate([name,t,v,tp,100,None,None,None],1):w.active.cell(row,j,val)
                row+=1
    elif key=='journal':
        for i,(suffix,typ,v0,v1) in enumerate([('1','Гидратация',15.5,31.0),('2','Стабильность',1450,150),('3','Сдвиг',40,800)],3):
            for j,v in enumerate(['DEMO-TEST-'+edition+'-'+suffix,date(2026,1,10),ctx['organization'],ctx['field'],ctx['well'],ctx['pad'],'ДЕМО',typ,85,v0,v1,60],1):w.active.cell(i,j,v)
    else:
        # RCP: one independent ramp with rising viscosity under constant shear.
        times=[0,2,4,6,8,10,15,20,30,40,50,60]
        viscosity=[30,34,42,55,70,88,120,150,190,230,260,290]
        for i,(t,v) in enumerate(zip(times,viscosity),2):
            for j,val in enumerate(['DEMO-'+edition+' RCP',t,v,85,511,None,None,None],1):w.active.cell(i,j,val)
    return filename,_bytes(w)

# Original-document fixtures: a readable PDF with no approvals, no corporate
# artwork and no production values. Minimal static PDF is generated without
# adding a PDF dependency to Docker.
def demo_pdf(label,edition=DEMO_EDITION):
    safe=lambda v:v.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
    lines=['FracLab 0.7.16 - SYNTHETIC EXAMPLE',label,'Well DEMO-'+edition+' / stage 1',
           'This is a fictional document for testing file attachment only.',
           'NOT A REAL REPORT. NOT FOR ENGINEERING OR PRODUCTION USE.']
    stream=('BT /F1 17 Tf 45 790 Td ('+safe(lines[0])+') Tj /F1 12 Tf '+
            ' '.join('0 -30 Td ('+safe(t)+') Tj' for t in lines[1:])+' ET').encode('ascii')
    objs=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
          b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
          b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
          b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream']
    out=bytearray(b'%PDF-1.4\n');offsets=[0]
    for i,body in enumerate(objs,1):
        offsets.append(len(out));out+=f'{i} 0 obj\n'.encode()+body+b'\nendobj\n'
    start=len(out);out+=b'xref\n0 6\n0000000000 65535 f \n'
    for pos in offsets[1:]:out+=f'{pos:010d} 00000 n \n'.encode()
    out+=f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode()
    return bytes(out)

# One or more originals per phase, attached to specific leaves.
DEMO_ORIGINALS={
 'water':[('Партии реагентов','demo_chemical_passport.pdf','Demo chemical passport'),('Показатели партии','demo_incoming_test.pdf','Demo incoming test'),('Паспорта материалов','demo_material_passport.pdf','Demo material passport'),('Испытания материалов','demo_material_test.pdf','Demo material test')],
 'design':[('Параметры','demo_design.pdf','Demo design'),('Инклинометрия','demo_inclinometry.pdf','Demo inclinometry')],
 'equipment':[('Хвостовик','demo_tailpipe.pdf','Demo tailpipe sheet'),('Пакерный лист','demo_packer.pdf','Demo packer sheet')],
 'quality':[('ЛКК №1','demo_lkk1.pdf','Demo LKK 1'),('ЛКК','demo_lkk2.pdf','Demo LKK 2'),('ЛКК №3','demo_lkk3.pdf','Demo LKK 3')],
 'injection':[('Анализ давления','demo_injection_analysis.pdf','Demo injection analysis')],
 'mini':[('Анализ давления','demo_calibration_analysis.pdf','Demo calibration analysis')],
 'redesign':[('Изменения','demo_redesign.pdf','Demo design revision')],
 'main':[('Сводка','demo_main.pdf','Demo main operation')],
 'field':[('Сводка','demo_field_report.pdf','Demo field report')],
 'acceptance':[('Акты','demo_acceptance.pdf','Demo acceptance document'),('Технологический контроль','demo_control.pdf','Demo technical control')],
 'post_control':[('Акты отбора проб','demo_sampling.pdf','Demo sample document, preliminary')],
 'final':[('Заключения','demo_final.pdf','Demo final report')],
 'comparison':[('Отклонения','demo_comparison.pdf','Demo redesign and actual comparison')]}
def demo_sources(edition=DEMO_EDITION,ctx=None):
    from .water_registry import HEADERS
    ctx=ctx or demo_context(edition)
    sources=[]
    def add(path,data,kind,section='',leaf=''):
        sources.append(dict(path=path,filename=path.split('/')[-1],data=data,kind=kind,section=section,leaf=leaf))
    w=Workbook();ws=w.active;ws.title='ДЕМО';ws.append(HEADERS);_style(ws,1)
    # Ten distinct samples with dynamics between sampling days; no criteria row,
    # so no automatic range evaluation is claimed for this synthetic registry.
    for i in range(10):
        ws.append([f'D-W{i+1:02d}',ctx['organization'],date(2026,1,i+1),ctx['field'],'ДЕМО-источник',
            round(0.995+i*0.001,3),22+i,round(6.6+i*0.08,2),200+i*15,150+i*10,140+i*5,
            '<32' if i%2 else 25+i*2,'<0,5',40+i*3,'ДЕМО','СИНТЕТИКА'])
    add('00_water/demo_water_history.xlsx',_bytes(w),'water')
    for key in templates.SPECS:
        name,raw=_lab_demo(key,edition,ctx);add('01_lab/'+name,raw,'lab')
    add('01_lab/demo_laboratory_report.pdf',demo_pdf('Demo laboratory report',edition),'lab_pdf')
    for i,section in enumerate(V3_SECTIONS,1):
        prefix=f'02_operations/{i:02d}_{section}/'
        name,raw=book(section,ctx,True,version=V3_VERSION);add(prefix+name,raw,'operation',section)
        for leaf,name,label in DEMO_ORIGINALS.get(section,[]):
            add(prefix+'originals/'+name,demo_pdf(label,edition),'operation',section,leaf)
        if section in ('injection','mini','main'):
            text='Время\tДавление\tРасход\nмин\tатм\tм³/мин\n'+'\n'.join(f'{i}\t{50+i*40}\t{round(0.2+0.4*i,2)}' for i in range(11))
            add(prefix+'originals/demo_'+section+'_channels.txt',text.encode('utf-8'),'operation',section,'Измерения')
    return sources

def demo_zip(edition=DEMO_EDITION):
    b=BytesIO();sources=demo_sources(edition);ctx=demo_context(edition)
    with ZipFile(b,'w',ZIP_DEFLATED) as z:
        for record in sources:z.writestr(record['path'],record['data'])
        z.writestr('manifest.json',json.dumps([{k:v for k,v in x.items() if k!='data'} for x in sources],ensure_ascii=False,indent=2))
        z.writestr('README.txt',('СИНТЕТИЧЕСКИЕ ДАННЫЕ. НЕ ИСПОЛЬЗОВАТЬ ДЛЯ ПРОИЗВОДСТВЕННЫХ РЕШЕНИЙ.\n'
            'Загрузите ZIP или все 46 файлов через окно «Импорт файлов», раздел «Все разделы · полный тестовый комплект».\n'
            'Для ручной загрузки создайте тестовые ДО, месторождение, скважину и куст точно как ниже. Лабораторный отчёт DEMO-LAB-'+edition+' от 10.01.2026.\n'
            '00_water: общий реестр воды. 01_lab: обычный лабораторный импорт (journal.xlsx отдельно как журнал), PDF прикрепите к отчёту.\n'
            '02_operations: создайте операцию и стадию 1, прикрепите Excel к соответствующему этапу. PDF и TXT прикрепляйте к подразделу leaf из manifest.json.\n'
            'Паспорт каждого операционного файла должен совпадать с веткой. Демо-PDF не являются подписанными отчётами.\n'
            +'\n'.join(h+': '+str(ctx[k]) for h,k in META_FIELDS)).encode('utf-8'))
    return b.getvalue()
