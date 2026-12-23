# Dashboard DB · v0.7.22 поверх v0.7.21

- app/static/dashboard.js — прямой переход к конечным разделам, скрытие пустых колонок. В правой колонке стрелка раскрывает папку, название открывает её страницу.
- app/static/dashboard.css — вложенные строки занимают доступную ширину, статусы выровнены справа. В узком окне возможен перенос длинных названий.
- app/main.py — версия приложения и обновление адресов статических ресурсов.
- docs/PATCH-v0.7.22.md — инструкция.

16 проверок навигации в JavaScriptCore с имитацией DOM. В Safari визуально не проверено. Изменений БД нет.

```bash
patch="$HOME/Downloads/FracLab-Analytics-v0.7.22-PATCH.zip"
test -f run.py && grep -Fq "version='0.7.21'" app/main.py &&
unzip -tq "$patch" &&
docker compose up -d --wait db &&
python3 run.py backup &&
unzip -o "$patch" &&
python3 run.py start
```
