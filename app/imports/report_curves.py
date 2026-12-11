"""Recognize verified chart references in the modern report workbook; not arbitrary chart inference."""
from io import BytesIO
from zipfile import ZipFile
from defusedxml.ElementTree import fromstring
import re
from .reader import Cell,address

C='{http://schemas.openxmlformats.org/drawingml/2006/chart}'
A='{http://schemas.openxmlformats.org/drawingml/2006/main}'

def formulas(series):
    return [n.text for n in series.iter(C+'f') if n.text]

def extract(data,result,norm,value,rule):
    if result.format not in ('xlsx','xlsm') or result.template!='report_modern':return
    existing={c['target'] for c in result.candidates}
    specs={
      'hydration_curve':('График набора вязкости',14,13,'elapsed_min',2,12),
      'temperature_curve':('цифровые данные',16,17,'sample_temp_c',2,4),
    }
    with ZipFile(BytesIO(data)) as z:
        roots=[]
        for f in z.infolist():
            if re.fullmatch(r'xl/charts/chart\d+\.xml',f.filename) and f.file_size<=16*1024*1024:
                try:roots.append(fromstring(z.read(f)))
                except Exception:continue # Original chart remains in RAW; never fabricate a curve.
        for target,(sheet,xcol,ycol,xkey,first,last) in specs.items():
            if target in existing or sheet not in result.sheets:continue
            xp=address(first,xcol);xe=address(last,xcol);yp=address(first,ycol);ye=address(last,ycol)
            # Require the known chart formula ranges AND labeled physical axes, not just column positions.
            ref=lambda c:f"'{sheet}'!${c[0]}${c[1:]}"
            xr=ref(xp)+':'+ref(xe).split('!')[1];yr=ref(yp)+':'+ref(ye).split('!')[1];title_ref=ref(address(1,ycol))
            matched=False
            for root in roots:
                title=' '.join(t.text or '' for node in root.iter(C+'title') for t in node.iter(A+'t'))
                nt=norm(title)
                if 'вязкость' not in nt or not any(unit in nt for unit in ('сп','cp','сp')):continue
                if target=='hydration_curve' and not ('набора' in nt and 'время' in nt and 'мин' in nt):continue
                if target=='temperature_curve' and not ('температур' in nt and 'набора' not in nt):continue
                for sr in root.iter(C+'ser'):
                    fs=formulas(sr)
                    if fs==[title_ref,xr,yr]:matched=True;break
                if matched:break
            if not matched:continue
            raw=dict(result.sheets[sheet]);header=raw.get(1,{})
            head=header.get(ycol,Cell(None)).value
            xhead=norm(header.get(xcol,Cell(None)).value)
            if not isinstance(head,str) or not head.strip():continue
            if target=='hydration_curve' and xhead!='время,мин':continue
            if target=='temperature_curve' and xhead not in ('temp,c','температура,c','температура,с'):continue
            local=[];seen=set()
            for rn in range(first,last+1):
                cells=raw.get(rn,{});cx,cy=cells.get(xcol,Cell(None)),cells.get(ycol,Cell(None))
                try:
                    x=value(cx,rule(xkey,required=True,minimum=0 if xkey=='elapsed_min' else -273.15));y=value(cy,rule('viscosity_mpas',required=True,minimum=0))
                    if x in seen:raise ValueError('Повторная координата X')
                    seen.add(x)
                except (ValueError,TypeError,OverflowError) as e:
                    result.issue(sheet,rn,None,'report_curve_review',f'Кривая из отчёта не извлечена целиком: {e}','warning');local=[];break
                local.append(dict(sheet=sheet,row=rn,target=target,values={'series':head,xkey:x,'viscosity_mpas':y,'context_unverified':True},sources={'series':address(1,ycol),xkey:address(rn,xcol),'viscosity_mpas':address(rn,ycol)},status='review'))
            if not local:continue
            result.candidates.extend(local)
            result.blocks.append(dict(sheet=sheet,header=1,type=target,rows=len(local),columns={address(1,xcol):xkey,address(1,ycol):'viscosity_mpas'}))
            result.issue(sheet,1,None,'report_curve_context','Кривая извлечена по ссылкам встроенного графика и единицам осей. Контекст вспомогательного листа может относиться к другой пробе; проверьте рецепт и принадлежность. Для межотчётной гидратации используйте нормализованную таблицу.','warning')
