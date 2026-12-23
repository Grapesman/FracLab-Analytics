"""Versioned empty workbooks used by the local import guide. No laboratory data embedded."""
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter

PASSPORT=[('ДО','client','text',True),('Месторождение','field','text',True),('Скважина','well','id',True),('Куст','pad','id',False),('Номер отчёта','report_number','id',True),('Дата испытания','test_date','date',True),('Дата отбора пробы','sample_date','date',True),('Источник воды','water_source','text',True),('Температура пласта, °C','formation_temp_c','number',False)]
WATER=[('Показатель','name','text',True),('Ед. изм.','unit','text',True),('Значение','value','water',True),('Условие (=, <, <=, >, >=)','comparator','text',False)]
RECIPE=[('Рецептура','recipe_block','id',True),('Назначение реагента','role','text',True),('Название реагента','name','text',True),('Ед. изм.','unit','text',True),('Концентрация от','min','number',True),('Концентрация до','max','number',False),('Номер партии','lot','id',False)]
MEASURE=[('Серия','series','text',True),('Время, мин','elapsed_min','number',True),('Вязкость, сП','viscosity_mpas','number',True),('Температура, °C','sample_temp_c','number',True),('Скорость сдвига, 1/с','shear_rate_s_inv','number',True),('Напряжение сдвига, Па','shear_stress_pa','number',False),('Давление, psi','pressure_psi','number',False),('Ротор, об/мин','rotor_rpm','number',False)]
HYDRATION=[('Серия','series','text',True),('Время, мин','elapsed_min','number',True),('Вязкость, сП','viscosity_mpas','number',True),('Нижняя граница, сП','lower_mpas','number',False),('Верхняя граница, сП','upper_mpas','number',False),('Температура, °C','sample_temp_c','number',False),('Скорость сдвига, 1/с','shear_rate_s_inv','number',False)]
TEMPERATURE=[x for x in HYDRATION if x[1]!='elapsed_min'];TEMPERATURE=[TEMPERATURE[0],('Температура, °C','sample_temp_c','number',True),* [x for x in TEMPERATURE[1:] if x[1]!='sample_temp_c']]
JOURNAL=[('№ теста','test_number','id',True),('Дата','test_date','date',True),('ДО','organization','text',True),('Месторождение','field','text',True),('Скважина','well','id',True),('Куст','pad','id',False),('Сервисная компания','contractor','text',False),('Тип тестирования','test_type','text',False),('Температура (°C)','formation_temp_c','number',False),('Начальная вязкость (сП)','initial_viscosity_mpas','number',False),('Конечная вязкость (сП)','final_viscosity_mpas','number',False),('Планируемое время закачки основного ГРП (мин.)','pump_min','number',False)]
JOURNAL += [('Вязкость линейного геля при 20 гр С, сР','viscosity_20c','number',False),('Вязкость линейного геля при 25 гр С, сР','viscosity_25c','number',False),('Вязкость линейного геля при 30 гр С, сР','viscosity_30c','number',False)] + [(f'Время до {n} сП (мин)',f'break_{n}','number',False) for n in (600,400,200,100)] + [('Серия / рецептура','series','text',False)]
SPECS={
 'report':('report.xlsx','Лабораторный отчёт','report','Состав воды / рецептуры / химические реагенты', [('Паспорт',PASSPORT,'GRP_REPORT_V1'),('Состав воды',WATER,None),('Рецептуры',RECIPE,None)],'Один паспорт на отчёт. Минерализация — отдельная строка в мг/л, укажите дату отбора и источник. Для одной концентрации заполните «от», «до» можно оставить пустым. Рецептуры обозначайте отдельными текстовыми идентификаторами.'),
 'hydration':('hydration.xlsx','Гидратация','hydration','Гидратация', [('Гидратация',HYDRATION,None)],'Время в минутах от начала испытания. Желательно измерить на 20-й минуте или иметь точки по обе стороны. Границы только из подтверждённых данных.'),
 'temperature':('temperature.xlsx','Вязкость от температуры','temperature','Вязкость от температуры', [('Вязкость от температуры',TEMPERATURE,None)],'Указывайте фактическую температуру и вязкость; серии — отдельно по рецептуре и режиму.'),
 'sst':('sst.xlsx','Чувствительность к сдвигу','sst','Устойчивость к сдвигу', [('Измерения',MEASURE,None)],'Время от начала испытания, фактические режимы сдвига; не смешивайте разные испытания в одной серии.'),
 'stability':('stability.xlsx','Стабильность и распад жидкости','stability','Стабильность жидкости', [('Измерения',MEASURE,None)],'Одна серия на независимое испытание. Укажите обозначение рецептуры в столбце «Серия». Разные концентрации можно хранить в одном файле.'),
 'rcp':('rcp.xlsx','Испытание RCP','rcp','Испытания RCP', [('Измерения',MEASURE,None)],'Одна серия на независимое испытание RCP; укажите фактические режимы и единицы.'),
 'journal':('journal.xlsx','Журнал регистрации','journal','Журналы регистрации', [('Журнал',JOURNAL,'GRP_JOURNAL_V1')],'Одна строка на зарегистрированный тест. Номера тестов/скважин — текст; даты — даты Excel или ДД.ММ.ГГГГ. Загружать целиком, не привязывать к одному отчёту.')}

def catalog():
    return [{'id':key,'filename':v[0],'label':v[1],'purpose':v[2],'section':v[3],'sheets':[{'name':name,'columns':[{'header':h,'required':req,'type':kind} for h,k,kind,req in cols]} for name,cols,marker in v[4]],'instructions':v[5]} for key,v in SPECS.items()]

def workbook(key):
    if key not in SPECS:raise ValueError('Шаблон не найден.')
    return _generate(SPECS[key])

def instrument_workbook(device,purpose):
    from .validate import B,G,norm
    if purpose not in ('sst','stability','rcp','experiments') or device not in ('brookfield','grace'):
        raise ValueError('Неизвестный формат прибора.')
    if device=='brookfield':
        sheet='Raw Data'
        headers=['Viscosity','Speed','% Torque','Shear Stress','Shear Rate','Temperature','Data Interval','Bob','Torque Multiplier','Date/Time','Bath Temperature','Pressure','Test Time','Raw Data']
        rules=B
        note='Test Time — ЧЧ:ММ:СС, Data Interval — ММ:СС.с. Время вводите текстом. Проверьте единицы в настройках прибора.'
    else:
        sheet='Detail'
        headers=['Ramp NO','Cycle No','Ramp Step No','Elapsed Time(min)','Sample Temp (°C)','Pressure (psi)','Rotor(RPM)','Shear Rate(1/s)','Shear Stress ( Pa)','Viscosity (mPa.s)','Bath Temp(°C)','Fann dial reading(deg.)','PV','YP']
        rules=G
        note='Скопируйте строки Detail без заголовков. Время указывайте в минутах.'
    cols=[]
    for h in headers:
        r=rules[norm(h)]
        cols.append((h,r.key,'number' if r.kind=='int' else r.kind,r.required))
    return _generate((purpose+'_'+device+'.xlsx',device.upper(),purpose,'Первичные измерения',[(sheet,cols,None)],note))

def _generate(spec):
    filename,label,purpose,section,sheets,instructions=spec
    w=Workbook();w.remove(w.active)
    for name,cols,marker in sheets:
        ws=w.create_sheet(name);header=2 if marker else 1
        if marker:ws.cell(1,1,marker);ws.cell(1,1).font=Font(color='718096',italic=True,size=9)
        for i,(h,k,kind,required) in enumerate(cols,1):
            c=ws.cell(header,i,h);c.fill=PatternFill('solid',fgColor='244C70' if required else '52788D');c.font=Font(name='Calibri',size=11,bold=True,color='FFFFFF');c.alignment=Alignment(wrap_text=True,vertical='center')
            c.comment=Comment(('Обязательно' if required else 'Необязательно')+'; '+{'id':'текстовый идентификатор','date':'дата','text':'текст','number':'число в указанных единицах','water':'числовое значение, для цвета/запаха — текст'}[kind],'GRP')
            ws.column_dimensions[get_column_letter(i)].width=max(16,min(34,len(h)+4))
            for row in range(header+1,header+101):
                b=ws.cell(row,i);b.number_format='@' if kind in ('id','text') else 'dd.mm.yyyy' if kind=='date' else 'General'
        ws.row_dimensions[header].height=32;ws.freeze_panes=f'A{header+1}';ws.auto_filter.ref=f'A{header}:{get_column_letter(len(cols))}{header+100}'
    guide=w.create_sheet('Инструкция');guide.append(['GRP · стандарт 1',label]);guide.append(['Имя файла',filename]);guide.append(['Раздел',section]);guide.append(['Правила',instructions]);guide.append(['Заполнение','Тёмно-синие заголовки обязательны; серо-синие — дополнительные. Не меняйте смысл или единицы заголовков. Порядок столбцов можно менять.']);guide.append(['Пропуски','Не заменяйте отсутствующие значения нулями. Не заполняйте примерными значениями.']);guide.append(['Идентификаторы','Сохраните ведущие нули. Серия должна однозначно идентифицировать испытание.']);guide.append(['Принадлежность','В окне импорта выберите лабораторный отчёт и подтвердите принадлежность комплекта. Журнал — отдельно.']);guide.column_dimensions['A'].width=24;guide.column_dimensions['B'].width=85
    for row in guide.iter_rows():
        row[0].font=Font(bold=True,color='244C70');row[1].alignment=Alignment(wrap_text=True,vertical='center');guide.row_dimensions[row[0].row].height=42
    out=BytesIO();w.save(out);return filename,out.getvalue()
