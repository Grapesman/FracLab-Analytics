"""Sparse, read-only Excel reader. Never executes macros or recalculates formulas."""
from dataclasses import dataclass
from pathlib import Path
from datetime import date, datetime, time, timedelta
from io import BytesIO
from zipfile import ZipFile, is_zipfile
from math import isfinite
from openpyxl import load_workbook
from openpyxl.worksheet._reader import WorkSheetParser
from openpyxl.utils import get_column_letter

MAX_BYTES=40*1024*1024
MAX_CELLS=1_000_000
@dataclass
class Cell:
    value: object
    formula: str|None=None
    error: bool=False
    def as_json(self):
        v=self.value
        if isinstance(v,(date,datetime,time)):v=v.isoformat()
        elif isinstance(v,timedelta):v=str(v)
        elif isinstance(v,float) and not isfinite(v):v=str(v)
        return {'value':v,'type':type(self.value).__name__,'formula':self.formula,'error':self.error}

def address(row,col):return f'{get_column_letter(col)}{row}'

def detect_format(data):
    if not data or len(data)>MAX_BYTES:raise ValueError('Пустой файл или размер более 40 МБ.')
    if data.startswith(bytes.fromhex('d0cf11e0a1b11ae1')):return 'xls'
    if is_zipfile(BytesIO(data)):
        with ZipFile(BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist())>350*1024*1024:raise ValueError('Слишком большой распакованный Excel.')
            names=set(z.namelist())
            if 'xl/workbook.bin' in names:return 'xlsb'
            if 'xl/workbook.xml' in names:return 'xlsm' if 'xl/vbaProject.bin' in names else 'xlsx'
    raise ValueError('Формат файла не распознан как Excel.')

def xml_rows(data):
    w=load_workbook(BytesIO(data),read_only=True,data_only=False,keep_links=False)
    try:
        for s in w.worksheets:
            args=dict(epoch=w.epoch,date_formats=w._date_formats,timedelta_formats=w._timedelta_formats)
            with s._get_source() as a,s._get_source() as b:
                # Pinned openpyxl 3.1.5: actual populated rows, not inflated Excel dimensions.
                fa=WorkSheetParser(a,s._shared_strings,data_only=False,**args).parse()
                fb=WorkSheetParser(b,s._shared_strings,data_only=True,**args).parse()
                for (n,raw),(m,cached) in zip(fa,fb,strict=True):
                    if n!=m:raise ValueError('Несогласованные строки формул и результатов.')
                    values={c['column']:c for c in cached}; cells={}
                    for c in raw:
                        col=c['column'];v=values.get(col,{}); formula=c.get('value') if c.get('data_type')=='f' else None
                        if formula is not None and not isinstance(formula,str):formula=str(getattr(formula,'text',None) or type(formula).__name__)
                        val=v.get('value')
                        if val is not None or formula is not None:cells[col]=Cell(val,formula,v.get('data_type')=='e')
                    if cells:yield s.title,n,cells
    finally:w.close()

def binary_rows(data):
    from pyxlsb import open_workbook
    with open_workbook(BytesIO(data)) as w:
        for name in w.sheets:
            with w.get_sheet(name) as s:
                if s.dimension.w>16384:raise ValueError('Недопустимая ширина листа.')
                for row in s.rows(sparse=True):
                    cells={c.c+1:Cell(c.v) for c in row if c.v is not None}
                    if cells:yield name,row[0].r+1,cells

def legacy_rows(data):
    import xlrd
    try:
        w=xlrd.open_workbook(file_contents=data,on_demand=True)
    except xlrd.compdoc.CompDocError as exc:
        # Some instrument writers pad the last sector chain. Read the declared
        # Workbook stream only, retaining the complete original for storage.
        if 'Workbook: size exceeds expected' not in str(exc):raise
        doc=xlrd.compdoc.CompDoc(data)
        entry=doc._dir_search(['Workbook'])
        if not entry or not 0<entry.tot_size<=len(data):raise
        stream=doc.get_named_stream('Workbook')
        if not stream or len(stream)!=entry.tot_size or stream[:2]!=b'\x09\x08':raise
        w=xlrd.open_workbook(file_contents=stream,on_demand=True)
    try:
        for s in w.sheets():
            if s.nrows*s.ncols>20_000_000:raise ValueError('Слишком большой лист XLS.')
            for i in range(s.nrows):
                cells={}
                for j,c in enumerate(s.row(i)):
                    if c.ctype in (xlrd.XL_CELL_EMPTY,xlrd.XL_CELL_BLANK):continue
                    v=c.value
                    if c.ctype==xlrd.XL_CELL_DATE:
                        v=xlrd.xldate_as_datetime(v,w.datemode)
                        if v.year==1899 or v.year==1900 and c.value<1:v=v.time()
                    elif c.ctype==xlrd.XL_CELL_BOOLEAN:v=bool(v)
                    elif c.ctype==xlrd.XL_CELL_ERROR:v=xlrd.error_text_from_code.get(v,str(v))
                    cells[j+1]=Cell(v,error=c.ctype==xlrd.XL_CELL_ERROR)
                if cells:yield s.name,i+1,cells
    finally:w.release_resources()

def read(data):
    fmt=detect_format(data);sheets={};count=0
    rows={'xlsx':xml_rows,'xlsm':xml_rows,'xlsb':binary_rows,'xls':legacy_rows}[fmt]
    for sheet,row,cells in rows(data):
        count+=len(cells)
        if count>MAX_CELLS:raise ValueError('Более миллиона заполненных ячеек; файл не обработан частично.')
        sheets.setdefault(sheet,[]).append((row,cells))
    return fmt,sheets

def xlsb_epoch(data):
    """BrtWbProp.f1904, MS-XLSB 2.4.866; missing/invalid property stays unknown."""
    from pyxlsb.reader import BIFF12Reader
    from pyxlsb import biff12
    with ZipFile(BytesIO(data)) as z:
        raw=z.read('xl/workbook.bin')
    stream=BytesIO(raw); r=BIFF12Reader(fp=stream)
    while stream.tell()<len(raw):
        rid=r.read_id(); size=r.read_len()
        if rid is None or size is None or size>len(raw)-stream.tell():return None
        payload=stream.read(size)
        if rid==biff12.WORKBOOKPR:
            if len(payload)<4:return None
            return 1904 if int.from_bytes(payload[:4],'little')&1 else 1900
    return None

def serial_date(v,epoch):
    from openpyxl.utils.datetime import from_excel, WINDOWS_EPOCH, MAC_EPOCH
    if epoch not in (1900,1904) or not isinstance(v,(int,float)) or isinstance(v,bool) or not isfinite(v) or v<1 or (epoch==1900 and 60<=v<61):raise ValueError('Неоднозначная серийная дата Excel.')
    x=from_excel(v,MAC_EPOCH if epoch==1904 else WINDOWS_EPOCH)
    if not isinstance(x,datetime):raise ValueError('Ожидается дата, а не время.')
    return x.date().isoformat()
