# Архитектура v0.2

MacBook / PyCharm → run.py → Docker Compose (grp-local) → FastAPI app, PostgreSQL db, одноразовый migrate. DBeaver обращается к PostgreSQL через localhost:5433 под grp_viewer. pgAdmin исключён. База и оригиналы находятся в прежних постоянных томах. Интерфейс на localhost:8000; в проекте нет CDN.

CORE: organization → field → well → frac_operation и lab_report (связь отчёта с операцией необязательна) → experiment, measurement, rheology_fit, water_sample, lab_result, recipe, recipe_component; journal_test хранит записи журналов с необязательной привязкой к well. RAW: document, document_upload, source_reference. STAGING: import_job, candidate, issue. ANALYTICS: well_overview, measurement_series. AUDIT: event, change. Таблицы общие для всех скважин, FK и уникальные ключи в PostgreSQL.

В v0.2 путь Excel → reader (неизменяемые байты, определение формата и разбор заполненных ячеек) → validate (тип шаблона, заголовки, проверки и кандидаты с адресами) → store (оригинал в томе, метаданные RAW, полные строки и кандидаты STAGING, ошибки, аудит одной транзакцией). Сохраняются исходные значения и формулы, которые может прочитать библиотека; публикация CORE запрещена на этапе импорта. Привязка, устранение смысловых дублей, правила для всех блоков и корректировка через UI будут следующими этапами. Файл, который не удалось разобрать вообще, не записывается частично.

Парсеры и валидатор отделены от UI и Docker; названия, единицы и допустимые диапазоны уточняются в app/imports/validate.py. Изменения в модели данных — только через Alembic. Для Windows в будущем планируется сохранить ядро/API и упаковать веб-интерфейс в настольное окно; PyCharm не является обязательной зависимостью конечного продукта.
