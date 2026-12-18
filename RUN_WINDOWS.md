# Запуск лабораторной в Windows PowerShell

Откройте в VS Code папку `laboratory_work_4_data` (именно ту, где лежат
`services.py`, `README.md`, `requirements.txt`). Исходный README преподавателя
сохранён. Для работы нужен настоящий PostgreSQL, интернет нужен для установки
зависимостей. SQLite здесь не подходит.

## На новом ноутбуке

Установите Python 3.12 с python.org, VS Code и Git. Для базы удобен Docker Desktop
с запущенным Docker Engine и образом PostgreSQL 16. Альтернатива — отдельный
локальный PostgreSQL 16, слушающий `127.0.0.1:55432`, с отдельными пользователем
и базой `workshop`. Не направляйте setup-скрипты в существующую личную базу.

В терминале VS Code (PowerShell), из папки проекта:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Активация не обязательна: далее используется прямой путь к Python окружения.
При желании: `.\.venv\Scripts\Activate.ps1`.

Создайте новый контейнер (команда выполняется один раз):

```powershell
$labPassword = Read-Host 'Задайте пароль отдельной учебной базы'
docker run -d --name lab4-workshop -p 127.0.0.1:55432:5432 -e POSTGRES_USER=workshop -e "POSTGRES_PASSWORD=$labPassword" -e POSTGRES_DB=workshop postgres:16
docker exec lab4-workshop pg_isready -U workshop -d workshop
```

Дождитесь `accepting connections`. Если имя контейнера уже занято, сначала
проверьте `docker inspect lab4-workshop`; существующий контейнер не удаляйте.
Для уже созданного учебного контейнера используйте `docker start lab4-workshop`.

```powershell
$encodedPassword = [Uri]::EscapeDataString($labPassword)
$env:DATABASE_URL = "postgresql+psycopg2://workshop:${encodedPassword}@127.0.0.1:55432/workshop"
$env:PYTHONIOENCODING = 'utf-8'
.\.venv\Scripts\python.exe demo.py check
```

Пароль спрашивается только для вашей локальной базы, в файлы проекта его
записывать не нужно. Параметры должны указывать именно на выделенную базу:
`demo.py` перед сбросом проверяет схему URL, имя пользователя, базу, адрес и порт.
Создание такой базы — ваша предварительная настройка; совпадение URL само по себе
не доказывает, что в ней нет нужных данных. Команды стендов удаляют учебные таблицы.

## Демонстрация

Запускайте меню из того же терминала, где задали `DATABASE_URL`.
При двойном щелчке из Проводника окно не наследует переменные терминала.
Пункты 2, 3, 4 и 6 пересоздают учебные таблицы.

```powershell
.\START.cmd
```

Можно также запустить меню напрямую из PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\RUN_LAB.ps1
```

Меню на английском, чтобы корректно работать в Windows PowerShell 5.1 при любой
системной кодировке. Пункты: 1 — подключение; 2/3 — баланс двумя стратегиями;
4 — последний товар обеими; 5 — миграция и CHECK; 6 — полная проверка; 0 — выход.
Пункты 2–4 после замера восстанавливают CHECK. Пункт 5 требует уже созданных таблиц.

Полная проверка без меню:

```powershell
.\.venv\Scripts\python.exe demo.py all
```

Это 40 прогонов исходных стендов и 40 отдельных прогонов с проверкой балансов
обоих покупателей и точного класса отказа. Также проверяются отсутствующие
сущности, нехватка денег, откат после сбоя INSERT, CHECK и downgrade/upgrade.
Подробности сохраняются в `results/`. После завершения база заполнена начальными
данными `setup.py`, оба CHECK применены. Исходные стенды не изменены.

Отдельные сценарии с проверкой результатов:

```powershell
.\.venv\Scripts\python.exe demo.py balance --strategy locking
.\.venv\Scripts\python.exe demo.py balance --strategy atomic
.\.venv\Scripts\python.exe demo.py stock --strategy locking
.\.venv\Scripts\python.exe demo.py stock --strategy atomic
```

## Ручной запуск исходных стендов

Только для этой выделенной учебной базы:

```powershell
.\.venv\Scripts\python.exe demo.py check
$env:ORDER_STRATEGY = 'locking'
.\.venv\Scripts\python.exe setup.py
.\.venv\Scripts\python.exe race.py
$env:ORDER_STRATEGY = 'atomic'
.\.venv\Scripts\python.exe setup_stock.py
.\.venv\Scripts\python.exe race_stock.py
```

`locking` — значение по умолчанию. Для повторения всех комбинаций меняйте
`ORDER_STRATEGY` и используйте соответствующий setup перед каждым стендом.
Баланс: в каждой строке успехов=1, заказов=1, balance=40.00.
Склад: успехов=1, заказов=1, stock=0. Ошибок потоков быть не должно.
Одной зелёной итоговой строки недостаточно: исходный стенд не считает ноль
успехов ошибкой. `demo.py` проверяет все десять строк отдельно.

## Миграция и CHECK

Миграция уже написана, повторно `alembic revision` выполнять не нужно.

```powershell
.\.venv\Scripts\python.exe demo.py migrate
.\.venv\Scripts\python.exe check_constraints.py
.\.venv\Scripts\python.exe -m alembic current
```

`demo.py migrate` проверяет наличие двух CHECK и известную запись версии.
Если после setup оба CHECK исчезли, а версия осталась `lab4_checks`, он выполняет
`stamp base`, затем `upgrade head`. При частичной схеме или чужой версии
останавливается. Обычный `stamp` меняет только запись о версии, не саму схему.
Не запускайте `stamp base` вслепую.

Проверка отката, если миграция сейчас применена:

```powershell
.\.venv\Scripts\python.exe -m alembic downgrade base
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe check_constraints.py
```

## Завтра на том же компьютере

Откройте ту же папку, запустите базу, задайте `DATABASE_URL` в новом терминале
и выполните `demo.py check`, затем `START.cmd` или `demo.py all`.
Виртуальное окружение повторно создавать не нужно.

При подготовке этой работы Docker отсутствовал. Использован переносимый
PostgreSQL 16.16; его **локальный кластер** находится здесь:

```powershell
$labRuntime = Join-Path $env:TEMP 'lab4-workshop-20261219'
& "$labRuntime\pg16\bin\pg_ctl.exe" -D "$labRuntime\data" status
# Если сервер остановлен:
& "$labRuntime\pg16\bin\pg_ctl.exe" -D "$labRuntime\data" -l "$labRuntime\postgres.log" -o '-h 127.0.0.1 -p 55432' -w start
```

Этот кластер создан только для лабораторной. Локальный учебный пароль возьмите
из `$labRuntime\pg-password.txt` и задайте URL командами выше. Кластер и пароль
не входят в архив и Git. Временная папка может очищаться Windows; для долгого
хранения используйте Docker или самостоятельную установку PostgreSQL.
Не запускайте одновременно Docker-контейнер и этот кластер на одном порту.

Остановка переносимой базы:

```powershell
& "$labRuntime\pg16\bin\pg_ctl.exe" -D "$labRuntime\data" -m fast -w stop
```

Остановка Docker-варианта: `docker stop lab4-workshop`. Данные контейнера при
этом сохраняются. Для переноса на другой ноутбук распакуйте ZIP, создайте новую
`.venv` и новую отдельную базу по началу инструкции. Сервер PostgreSQL и `.venv`
в архив намеренно не включены.
