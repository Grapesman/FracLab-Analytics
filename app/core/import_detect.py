"""Read-only routing hints for mixed import. Save still uses established validators."""
from pathlib import Path
from io import BytesIO
from fastapi import APIRouter, UploadFile, HTTPException
from openpyxl import load_workbook
from . import stage_templates as st, water_registry as wr, report_pdf
from app.imports import validate, purpose, reader

router=APIRouter()

def detect(name,payload):
    ext=Path(name).suffix.lower()
    if ext=='.pdf':
        report_pdf.check_pdf(payload,name)
        return {'kind':'original','format':'pdf','message':'PDF: укажите назначение.'}
    if ext in ('.txt','.csv'):
        if not payload:raise ValueError('Пустой файл.')
        return {'kind':'original','format':ext[1:],'message':'Укажите этап и подраздел.'}
    if reader.detect_format(payload) in ('xlsx','xlsm'):
        st.check_zip(payload)
        w=load_workbook(BytesIO(payload),read_only=True,data_only=False,keep_links=False)
        try:
            section=w[st.META]['B1'].value if st.META in w and str(w[st.META]['A1'].value or '').startswith('GRP_STAGE') else None
        finally:w.close()
        if section:
            if section not in st.SECTIONS:raise ValueError('Неизвестный раздел паспорта операции.')
            d=st.parse(payload,section)
            return {'kind':'operation','section':section,'context':d['context'],'rows':d['row_count'],'warnings':len(d['warnings'])}
        try:a=wr.inspect(payload)
        except ValueError as exc:
            if str(exc)!='Слишком большая таблица.':raise
            # A large instrument sheet is not a water registry.
            a={'recognized':False}
        if a['recognized']:
            if a['errors']:raise ValueError('Реестр воды содержит ошибки.')
            locations=sorted({(r['Заказчик'],r['Месторождение']) for r in a['rows']})
            return {'kind':'water','rows':a['count'],'warnings':a['warnings'],'locations':locations}
    r=validate.analyze(payload);summary=r.summary()
    if summary['errors'] and r.template!='unknown':
        issue=next(i for i in r.issues if i['severity']=='error')
        location=' · '.join(str(v) for v in [issue.get('sheet'),issue.get('cell') or issue.get('row')] if v)
        title='Журнал испытаний' if r.template=='journal' else 'Лабораторный файл'
        return dict(kind='invalid',template=r.template,rows=summary['candidates'],errors=summary['errors'],
                    message=f"{title} · ошибок {summary['errors']}. {location} {issue['message']}")
    if r.template=='unknown':
        return {'kind':'unknown','message':'Excel не прошёл автоматическое распознавание; выберите раздел вручную или исправьте файл.'}
    if r.template=='journal':return {'kind':'journal','rows':summary['candidates'],'warnings':summary['warnings']}
    import re
    cleanname=re.sub(r'\s*\(\d+\)$','',Path(name).stem.split('__')[-1])+ext
    p=purpose.suggest(cleanname,r.template)
    targets={x['target'] for x in r.candidates}
    if r.template=='lab_series':
        if targets=={'hydration_curve'}:p='hydration'
        elif targets=={'temperature_curve'}:p='temperature'
    passport={}
    for x in r.candidates:
        if x['target']=='report_passport':passport.update(x.get('values',{}))
    return {'kind':'lab','purpose':p,'template':r.template,'passport':passport,'rows':summary['candidates'],'warnings':summary['warnings']}

@router.post('/api/import-detect')
def detect_file(file:UploadFile):
    try:
        payload=file.file.read(reader.MAX_BYTES+1)
        if not payload or len(payload)>reader.MAX_BYTES:raise ValueError('Пустой файл или превышен лимит 40 МБ.')
        return detect(file.filename or '',payload)
    except (ValueError,TypeError) as e:raise HTTPException(422,str(e)) from e
    except Exception as e:raise HTTPException(422,'Не удалось распознать формат документа.') from e
    finally:file.file.close()
