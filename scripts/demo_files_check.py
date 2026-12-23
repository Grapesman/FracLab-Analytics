"""Validate every generated demo document with the real production parsers.

Runs fully offline, no database required:
- operation workbooks -> stage_templates.parse (structure, types, warnings);
- laboratory workbooks -> imports.validate.analyze (the same analysis store.store uses);
- water registry -> water_registry.inspect (recognition, errors, ranges);
- PDF/TXT originals -> workflow.validate (technical acceptance).

Usage: python3 scripts/demo_files_check.py
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core import stage_templates as st, water_registry, workflow
from app.imports.validate import analyze
from app.imports.reader import detect_format


def main():
    sources = st.demo_sources()
    assert len(sources) == 46, f'Изменился состав комплекта: {len(sources)} файлов'
    failures = []
    for src in sources:
        name, payload, kind = src['filename'], src['data'], src['kind']
        try:
            if kind == 'operation' and Path(name).suffix.lower() in ('.xlsx', '.xlsm'):
                dataset = st.parse(payload, src['section'], st.DEMO)
                assert dataset is not None, 'шаблон не распознан'
                counts = {t['name']: len(t['rows']) for t in dataset['tables']}
                empty = [s for s, n in counts.items() if n == 0]
                assert not empty, f'пустые листы: {empty}'
                assert not dataset['warnings'], f'замечания: {dataset["warnings"][:3]}'
                print(f"OK {src['path']}: {dataset['row_count']} строк, 0 замечаний")
            elif kind == 'lab':
                result = analyze(payload)
                summary = result.summary()
                assert summary['errors'] == 0, f'ошибки: {[i for i in result.issues if i["severity"] == "error"][:2]}'
                assert summary['warnings'] == 0, f'замечания: {result.issues[:2]}'
                assert summary['candidates'] > 0, 'нет распознанных записей'
                print(f"OK {src['path']}: {summary['template']}, {summary['candidates']} записей, 0 ошибок/замечаний")
            elif kind == 'water':
                result = water_registry.inspect(payload)
                assert result['recognized'], 'реестр не распознан'
                assert result['errors'] == 0, f"ошибки: {result['issues'][:2]}"
                assert result['warnings'] == 0, f"замечания: {result['issues'][:2]}"
                assert result['outside'] == 0 and result['uncertain'] == 0, 'есть выходы за диапазоны'
                assert result['count'] == 10, f"проб: {result['count']}"
                print(f"OK {src['path']}: {result['count']} проб, 0 ошибок/замечаний")
            else:
                workflow.validate(payload, name)
                print(f"OK {src['path']}: техническая проверка пройдена")
        except Exception as exc:
            failures.append((src['path'], str(exc)))
            print(f"FAIL {src['path']}: {exc}")
    if failures:
        raise SystemExit(f'{len(failures)} файлов не прошли проверку')
    print(f'PASS: все {len(sources)} файлов принимаются без ошибок и замечаний')


if __name__ == '__main__':
    main()
