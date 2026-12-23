"""Fixed reference curves. Never fit a limit to the measurements under test."""
from bisect import bisect_left
from math import isfinite, isclose

def limits(rows,x,mode,width):
    if mode not in ('columns','percent','absolute'):
        raise ValueError('Неизвестный тип допуска.')
    if mode!='columns' and (width is None or not isfinite(width) or width<=0 or (mode=='percent' and width>100)):
        raise ValueError('Задайте положительный допуск. Процент не должен превышать 100.')
    points=[]
    for row in rows:
        v=row['values']
        t,y=v.get(x),v.get('viscosity_mpas')
        if t is None or y is None or y<0:
            raise ValueError('Не заполнены координаты эталона.')
        if mode=='columns':
            lo,hi=v.get('lower_mpas'),v.get('upper_mpas')
        else:
            delta=y*(width/100) if mode=='percent' else width
            lo,hi=y-delta,y+delta
        if any(z is None or not isfinite(z) for z in (t,y,lo,hi)) or not 0<=lo<=y<=hi:
            raise ValueError('Проверьте обе границы и номинал в каждой строке эталона.')
        points.append((t,lo,y,hi,row['row']))
    points.sort()
    if not points or any(a[0]==b[0] for a,b in zip(points,points[1:])):
        raise ValueError('Нужны уникальные координаты эталона.')
    return points

def compare(curves,points,source,notes,records):
    xs=[p[0] for p in points]
    counts=[[0,0,0],[0,0,0]]
    for curve in curves:
        count=counts[int(bool(curve.get('history')))]
        bad=[]
        for x,y,row in curve['points']:
            i=bisect_left(xs,x)
            if i<len(xs) and x==xs[i]:
                lo,_,hi=points[i][1:4]
            elif 0<i<len(xs):
                a,b=points[i-1:i+1]
                k=(x-a[0])/(b[0]-a[0])
                lo,hi=(a[j]+(b[j]-a[j])*k for j in (1,3))
            else:
                count[2]+=1
                continue
            count[1]+=1
            if (y<lo and not isclose(y,lo,rel_tol=1e-12)) or (y>hi and not isclose(y,hi,rel_tol=1e-12)):
                count[0]+=1
                bad.append([x,y,row])
                records.append({'series':curve['label'],'row':row,'X':x,'Факт, сП':y,'Мин., сП':round(lo,6),
                                'Макс., сП':round(hi,6),'status':'Ниже' if y<lo else 'Выше'})
        curve['outside']=bad
    if not curves:raise ValueError('Выберите отдельную фактическую серию для сравнения.')
    for j,title in [(1,'Нижняя граница'),(2,'Эталон'),(3,'Верхняя граница')]:
        curves.append(dict(label=title+' · '+source,points=[[p[0],p[j],p[4]] for p in points],
                           axis='left',mode='line' if j==2 else 'dash',reference=j))
    parts=[]
    for title,(outside,total,missing) in zip(('Текущие серии','История'),counts):
        if total or missing:
            parts.append(f'{title} — за границами {outside} из {total} проверенных точек. Вне диапазона эталона {missing}.')
    notes.insert(0,' '.join(parts)+' Красные маркеры показывают выходы. Между узлами — линейная интерполяция без экстраполяции.')
