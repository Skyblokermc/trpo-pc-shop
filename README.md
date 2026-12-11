# ТРПО — лабораторные работы 3 и 4
Занько Арсений Сергеевич, группа 2520, ИСИТ, 2 курс.

Репозиторий: https://github.com/Skyblokermc/trpo-pc-shop
Первый коммит содержит ЛР3 (вариант 17), второй — расширение проекта для ЛР4.

## Реализация
Python + Flask + PostgreSQL. 28 операций магазина: регистрация, подтверждение email,
вход, восстановление пароля, профиль, выход; каталог; заказы; накладные; Операторы.
Сохранён endpoint ЛР3 `/api/v1/time-to-words`.
Две middleware проверяют права (403) и частоту запросов (429).
SQL создаёт таблицы, ключи, ограничения, индексы, триггеры и учебные записи.
`generate_openapi.py` создаёт `openapi.yaml` из каталога операций и схем полей.

## Требования и запуск
Python 3.11+ (проверено на 3.15), PostgreSQL 17 с расширением pgcrypto.
Установите и запустите PostgreSQL. Пользователь БД должен иметь права CREATEDB
и создания расширения pgcrypto.
На этом Mac PostgreSQL установлен через Homebrew. Запуск после перезагрузки:
```sh
/opt/homebrew/opt/postgresql@17/bin/pg_ctl -D /opt/homebrew/var/postgresql@17 -l "$HOME/Library/Logs/trpo-postgres.log" start
```
Если сервер уже запущен, повторно запускать его не надо.
В Windows запустите службу PostgreSQL из установщика и задайте в PowerShell:
```powershell
$env:PGHOST="localhost"
$env:PGUSER="postgres"
$env:PGPASSWORD="ваш пароль PostgreSQL"
```
В macOS/Linux при необходимости используйте `export PGHOST=localhost`,
`export PGUSER=...`, `export PGPASSWORD=...`.

Откройте терминал в папке проекта:
```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python setup_db.py
python server.py
```
Windows: вместо первых двух команд `py -m venv .venv`, затем
`.venv\Scripts\Activate.ps1`. Остальные команды одинаковые.
`setup_db.py` создаёт отдельную БД pc_shop_lab4, загружает схему и данные.
Если в БД уже есть таблицы, завершается без изменения данных.
Альтернатива через psql: выполнить sql/00_create_database.sql в БД postgres,
затем sql/01_schema_seed.sql в БД pc_shop_lab4 с ON_ERROR_STOP=1.

Откройте http://127.0.0.1:8000/ — панель запросов.
http://127.0.0.1:8000/docs — описание API.
http://127.0.0.1:8000/openapi.yaml — полный контракт.
http://127.0.0.1:8000/time — задание ЛР3.
Остановка: Ctrl+C. Другой порт: `python server.py --port 8001`.
Для иного подключения задайте DATABASE_URL (пример: `dbname=pc_shop_lab4 host=localhost user=postgres`).
.env.example — образец; автоматического чтения .env нет.

## Учебные аккаунты
Пароль всех: `Study12345!`
- admin@shop.example — ADMIN, Занько Арсений Сергеевич;
- operator@shop.example — OPERATOR;
- buyer@shop.example — USER.
Изначально email подтверждены, is_logged_in=false. В панели нажмите «Войти»;
поле X-User-Id заполнится автоматически.

## Как показать преподавателю
1. Под Администратором откройте «Операторы» — получите список.
2. Войдите Покупателем и снова откройте «Операторы» — HTTP 403 FORBIDDEN.
3. Создайте POST /api/v1/orders:
```json
{"items":[{"productId":"22222222-2222-4222-8222-222222222201","quantity":2}],"recipientName":"Иванов Павел","recipientPhone":"+375291234567"}
```
Сохраните id ответа. Сумма — 700.00 BYN.
4. Войдите Оператором и выполните три PATCH /api/v1/orders/ID/status с телами
`{"status":"PROCESSING"}`, `{"status":"READY"}`, `{"status":"COMPLETED"}`.
5. Создайте POST /api/v1/invoices:
```json
{"orderId":"ID завершённого заказа","number":"НК-НОВАЯ-001","date":"2026-12-11"}
```
Укажите действительную дату не позже сегодняшней. Сохраните id накладной.
POST /api/v1/invoices/ID/issue без тела оформит её. Повторное оформление — 409.
6. Администратор отменяет её через POST /api/v1/invoices/ID/cancel,
тело `{"reason":"Ошибка оформления"}`. Документ сохраняется.

## Middleware
RateLimitMiddleware: скользящее окно по IP, 60 запросов к /api/* за 60 секунд,
включая ошибки; следующий запрос — 429 TOO_MANY_REQUESTS с Retry-After.
Счётчик в памяти одного процесса; после перезапуска обнуляется.
Для демонстрации задайте RATE_LIMIT=3 перед запуском и сделайте четыре запроса.
AccessMiddleware проверяет X-User-Id, вход, блокировку и роль до контроллера.
Чужие заказы и накладные дополнительно проверяются сервисом.

## База и целостность
Таблицы accounts, products, orders, invoices. Товары заказа хранятся в JSONB,
как в ЛР2. Сервер берёт цены из каталога, использует Decimal и сохраняет снимок.
Статусы контролирует сервер; первичные/внешние ключи, уникальность и ограничения — БД.
Advisory-блокировка 2520 сериализует изменения связанных документов,
FOR UPDATE блокирует строку. UNIQUE(order_id) исключает две накладные по заказу.
При ошибке транзакция откатывается. Списания товара нет.
Пароль перед bcrypt преобразуется в SHA-256 hex: поддерживаются 128 символов
без усечения bcrypt после 72 байт. При восстановлении пароля и блокировке вход снимается.
Хэши не возвращаются клиенту. Подтверждение email без письма, восстановление без кода
и X-User-Id воспроизводят упрощённый контракт методички. Такая авторизация
предназначена для учебной демонстрации. Сервер слушает только 127.0.0.1.

## Проверки
Создайте тестовую БД: `python setup_db.py --database pc_shop_lab4_test`.
В папке проекта: `python -m pytest tests -q`.
Тесты очищают только схему отдельной БД с суффиксом _test.
Покрыты полный цикл заказа/накладной, CRUD, роли, владение, блокировка, сброс пароля,
неверные данные, 403, 429, сохранение ЛР3 и конкурентное создание накладных.
Дополнительная проверка OpenAPI:
```sh
python -m pip install openapi-spec-validator
python -m openapi_spec_validator openapi.yaml
```
Перегенерация документации: `python generate_openapi.py`.

## Файлы
- server.py — приложение, проверки ввода, middleware, операции API;
- operations.py — каталог 28 операций из ЛР2;
- generate_openapi.py, openapi.yaml — генератор и полный контракт API;
- sql/ — развёртывание схемы и данных;
- setup_db.py — создание отдельной учебной БД;
- dashboard.html, docs.html — демонстрация и локальный справочник;
- time_words.py, index.html, lab3_server.py — логика и исходный сервер ЛР3;
- tests/ — проверки ЛР3 и интеграционные проверки ЛР4.
