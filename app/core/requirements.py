"""Reference data from the supplied 2023 technical requirements."""
import json
from pathlib import Path
from functools import lru_cache

@lru_cache(maxsize=1)
def catalog():
    return json.loads((Path(__file__).parents[1]/'reference'/'requirements_2023.json').read_text(encoding='utf-8'))

def with_norm(result,kind,norm_id,confirmed):
    if not norm_id:return result
    rule=next((r for r in catalog()['markers'] if r['id']==norm_id),None)
    if not confirmed or not rule or rule['kind']!=kind:
        raise ValueError('Выберите норматив для этого типа графика и подтвердите условия испытания.')
    if not any(c['points'] and not c.get('reference') and c['axis']=='left' for c in result['curves']):
        raise ValueError('Сначала выберите измерения для сравнения с нормативом.')
    for p in rule['points']:
        result['curves'].append(dict(label='ЕТТ 05.06.2023 · '+p['label'],axis='left',mode='scatter',
            norm=True,points=[[p['x'],p['y'],None]]))
    result['notes'].insert(0,'Справочные точки ЕТТ: '+rule['label']+'. '+rule['conditions']+
        ' Точки обозначают критерии по времени и вязкости. Не соединяются линией, не задают коридор. Автоматический вывод о соответствии не выполняется.')
    return result
