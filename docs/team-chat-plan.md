# Следующий спринт: чат команды в рабочем пространстве проекта (задача 028)

Дата: 02.12.2026, обновлён 04.12.2026. База: `main` (`a32c279` — рабочее пространство
из PR #43 плюс контракт чата); ветка спринта содержит merge `a32c279`.
Статус: план на спринт. Документ содержит краткие задачи по участникам спринта и
готовые промпты для их агентов (раздел 4). Каждый промпт самодостаточен: его можно
скопировать целиком и передать агенту конкретного участника без дополнительного
контекста. Контракт чата уже смержен в `main` (коммит `a32c279`, раздел
«Чат команды (задача 028)» в `docs/contracts.md`); открытыми остаются решения
из его подраздела «Решения для согласования» (промпт 4.1).

## 1. Цель и объём первой версии

Один общий текстовый чат на проект, встроенный в рабочее пространство команды
(`projects:team`, `projects/templates/projects/team.html`).

Обязательный объём (по презентации спринта):

- **Сообщение** — текст, автор, дата и время отправки.
- **История** — загрузка сохранённых сообщений при открытии чата.
- **Обновление** — новые сообщения появляются без ручной перезагрузки страницы.
- **Доступ** — только руководитель проекта и принятые участники проекта.

Порядок работ: сначала рабочая запись и чтение (модель → API истории и отправки →
вкладка с историей и формой), затем доставка новых сообщений (поллинг).

Не входит в первую версию (отдельные спринты, в коде не закладывать):

- личные и ролевые каналы, треды, ответы, реакции;
- файлы, картинки, стикеры, эмодзи-пикер;
- редактирование и удаление сообщений, отметки о прочтении, «онлайн», индикатор набора;
- e-mail и push-уведомления;
- WebSocket/Channels, Redis, очереди, любые новые pip-зависимости и npm — запрещены
  правилами `AGENTS.md`; доставка — поллинг HTMX на уже подключённом локальном HTMX;
- пагинация истории «загрузить более ранние» — в v1 выводятся последние 50 сообщений;
- сохранение сообщений после удаления проекта — сообщение удаляется каскадом вместе
  с проектом, как и остальные данные проекта.

## 2. Зафиксированные технические решения

Имена и поведение ниже зафиксированы на день 1 спринта (правило 5 `AGENTS.md`:
имена моделей, сервисов, URL, шаблонов, контекста и HTMX-целей согласованы заранее).
Изменения — только через владельца контракта (раздел 4.1) и техлида. Раздел 2
повторяет смерженный контракт чата в `docs/contracts.md` (коммит `a32c279`);
при расхождении приоритет у `docs/contracts.md`, расхождения фиксирует владелец
контракта.

### 2.1. Имена

| Что | Значение |
| --- | --- |
| Приложение | `chat` (новое), namespace `chat`, корень `/chat/` |
| Модель | `chat.Message` |
| Сервисы | `chat.services.post_message(*, user, project_id, body) -> Message` |
| Селекторы | `chat.selectors.recent_messages(project_id, limit=50)`, `chat.selectors.messages_after(project_id, after_created, after_id, limit=100)` |
| Форма | `chat.forms.ChatMessageForm`, поле `body` |
| Views | `chat.views.thread`, `chat.views.send`, `chat.views.poll` |
| Шаблоны | `chat/page.html`, `chat/partials/chat_thread.html`, `chat/partials/chat_message.html`, `chat/partials/chat_poll.html` |
| CSS | `static/css/chat.css`, классы с префиксом `ch-` |
| Тесты | `tests/chat/` (корневой каталог `tests/`, как требует `AGENTS.md`) |
| Ветки | `feat/028-chat-schema`, `feat/028-chat-api`, `feat/028-chat-frontend`, `feat/028-chat-integration` |

### 2.2. Модель `chat.Message`

| Поле | Тип и настройки |
| --- | --- |
| `id` | `UUIDField` pk, `default=uuid.uuid4`, `editable=False` — как у всех моделей проекта |
| `project` | FK `projects.Project`, `on_delete=CASCADE`, `related_name="messages"` |
| `author` | FK `accounts.User` (`settings.AUTH_USER_MODEL`), `on_delete=CASCADE`, `related_name="chat_messages"` |
| `body` | `CharField(max_length=2000)`, пустая строка запрещана |
| `created_at` | `DateTimeField(auto_now_add=True)`, хранится в UTC (`USE_TZ=True`) |

`Meta`: ordering `("created_at", "id")`; `Index(fields=["project", "created_at"])` —
фильтр поллинга; `CheckConstraint(~Q(body=""), name="chat_message_body_non_empty")`;
verbose_name на русском.

### 2.3. Эндпоинты

Двойной рендер, как в `projects.views.catalog` и `applications.views`: при заголовке
`HX-Request: true` возвращается HTMX-фрагмент, без заголовка — полная страница.
Все GET-эндпоинты: `@never_cache`, `@vary_on_headers("HX-Request")`, `@login_required`.

| Метод и путь | Имя | Поведение |
| --- | --- | --- |
| `GET /chat/<uuid:project_id>/` | `chat:thread` | Панель чата: последние 50 сообщений по возрастанию + форма + блок поллинга с текущим курсором. HTMX → `partials/chat_thread.html`; без HTMX → `page.html` (полная страница на `workflow.html`) |
| `POST /chat/<uuid:project_id>/send/` | `chat:send` | `require_POST`, поле формы `body`. Успех → HTMX-фрагмент панели с новым сообщением и пустой формой; ошибка формы → тот же фрагмент с привязанной формой и сообщением об ошибке. Без HTMX (POST из формы с выключенным JS) → `302` на `chat:thread` |
| `GET /chat/<uuid:project_id>/poll/?after_created=&after_id=` | `chat:poll` | `require_GET`. Фрагмент `partials/chat_poll.html`: сообщения новее курсора (по возрастанию, не более 100) + блок курсора с обновлёнными значениями. Нет новых — только блок курсора с теми же значениями |

Курсор: `after_created` — `created_at` в ISO 8601 (UTC), `after_id` — UUID pk.
Условие «новее»: `created_at > after_created` либо `created_at = after_created` и
`id > after_id`. Пустые значения = новых сообщений нет.

### 2.4. Доступ

Проверяется на каждом эндпоинте чата самостоятельно, а не «по факту ссылки со
страницы». Основа — правило рабочего пространства (`projects.selectors.get_team_project`):
доступ есть у автора проекта или пользователя с `ProjectMember` этого проекта.

| Кто | Чтение | Запись |
| --- | --- | --- |
| Руководитель (`project.author`) | да | да |
| Принятый участник (`ProjectMember`) | да | да |
| Заявка на рассмотрении (`pending`) | 404 | 404 |
| Внешний пользователь, покинувший проект | 404 | 404 |
| Аноним | редирект на вход | редирект на вход |

После выхода участника из проекта (`applications:leave`) доступ к чату пропадает
сразу; сами сообщения в БД сохраняются.

### 2.5. HTMX и отображение

- Поллинг: `hx-trigger="every 5s"` на блоке курсора, `hx-swap="outerHTML"`; интервал
  5 секунд — константа, меняется в одном месте шаблона.
- Отправка: форма с `method="post"` + `hx-post` на `chat:send`, `hx-target="#chat-panel"`,
  `hx-swap="outerHTML"` (при успехе сервер рендерит панель заново, поэтому форма
  очищается сама; при ошибке в форме остаются введённые данные).
- Цель истории и отправки: `#chat-panel`; цель поллинга: `#chat-poll`.
- Сообщение: автор (`full_name`, при пустом — часть email до `@`), дата и время
  `d.m.Y H:i` в таймзоне сервера (`settings.TIME_ZONE`, UTC; часовые пояса
  пользователей — вне объёма v1), текст через `|linebreaks`, экранирование XSS
  штатными фильтрами шаблонов.
- Состояния: пустой чат («Пока нет сообщений. Напишите первым.»), ошибка отправки
  (`role="alert"`), загрузка панели, отсутствие доступа (страница чата не открывается,
  404).
- Список сообщений: `role="log"`, `aria-live="polite"`; прокрутка вниз после нового
  сообщения — минимальный JS в `static/js/chat.js` (без библиотек).

## 3. Задачи участников (кратко)

| Участник | Направление | Ветка | Результат |
| --- | --- | --- | --- |
| Владелец задачи (аналитика + UX) | Контракт уже в `main` (`a32c279`); осталось закрыть «Решения для согласования», добавить макет и провести согласование день 1 | `feat/028-chat-contract` | PR только с документацией |
| Денис | Схема БД: приложение `chat` (каркас, `INSTALLED_APPS`), модель `Message`, миграция `0001_initial`, admin; ревью чужих изменений схемы | `feat/028-chat-schema` | PR со схемой и проверками миграций |
| Влад | Backend-API: формы, селекторы, сервис `post_message`, views, `chat/urls.py`, корневой URL; pytest на доступ и отправку | `feat/028-chat-api` | PR с API и тестами |
| Фронтенд-разработчик | Вкладка чата в рабочем пространстве, шаблоны панели и фрагментов, форма, поллинг, `chat.css`, `chat.js`, состояния и доступность | `feat/028-chat-frontend` | PR с UI |
| QA / интеграция | Интеграционные pytest-тесты `tests/chat/`, ручные сценарии: два аккаунта, повторный вход, запрет доступа; QA-отчёт | `feat/028-chat-integration` | PR с тестами и отчётом |
| Техлид | День 0: согласование приложения `chat` и корневого URL; подтверждение отсутствия новых зависимостей; после интеграции — README (таблица модулей, раздел о чате) | — | Правки README по согласованию |

Порядок и зависимости:

1. День 1: согласование контракта (владелец + техлид), старт схемы и фронтенда-макета.
2. `feat/028-chat-schema` → merge (Денис).
3. `feat/028-chat-api` → merge (Влад), от актуальной `main` со схемой.
4. `feat/028-chat-frontend` → merge, от актуальной `main` с API (можно параллельно с API,
   верстая по фрагментам контракта).
5. `feat/028-chat-integration` → merge (QA), от актуальной `main` с UI.
6. Техлид обновляет README после интеграции; merge в `main` — только через PR и по
   поручению владельца задачи (правило 3 `AGENTS.md`).

## 4. Промпты для агентов участников

Скопируйте промпт своего раздела целиком в своего агента. Промпты ссылаются на
`docs/team-chat-plan.md` этого репозитория — агент должен сначала прочитать его.

### 4.1. Аналитика + UX (владелец задачи)

```text
Ты — помощник аналитика и UX студенческого проекта StudyMate (репозиторий
akhaD-max/study-mate). Следующий спринт добавляет общий текстовый чат команды в
рабочее пространство проекта. Технические решения уже зафиксированы в разделе 2
файла docs/team-chat-plan.md этого репозитория и в смерженном контракте
docs/contracts.md («Чат команды (задача 028)», коммит a32c279) — не придумывай
новых имён и механик, а сверь источники между собой и закрой открытые вопросы.

Стек: Django 5.2.17 LTS, PostgreSQL 17.11, HTMX 2.0.11 (локальный, static/vendor),
шаблоны Django. Новые зависимости, WebSocket и Channels запрещены правилами AGENTS.md.

Прочитай сначала: AGENTS.md, README.md, docs/contracts.md (формат существующих US),
docs/team-chat-plan.md (разделы 1–2), projects/templates/projects/team.html
(рабочее пространство, там отключённая кнопка «Чат»), projects/selectors.py
(get_team_project — правило доступа), applications/services.py (членство и выход).

Задача (ветка feat/028-chat-contract, только документация):

1. Раздел «Чат команды (задача 028)» уже смержен в docs/contracts.md (коммит
   a32c279) — не дублируй его и не переписывай смерженное. Сверь контракт с
   разделом 2 docs/team-chat-plan.md и закрой его подраздел «Решения для
   согласования»:
   - начальная выборка при обоих пустых параметрах курсора: как уже открытый пустой
     чат получает первое чужое сообщение; поведение при неполном или некорректном
     курсоре;
   - вставка сообщений из ответа поллинга: out-of-band append или замена панели;
     как список и курсор остаются в одной выборке, чтобы конкурирующие ответы не
     создавали пропусков и дублей;
   - статус HTMX-ответа при ошибке формы; поведение отправки и прямого poll
     без JavaScript;
   - недостающие пункты контракта: макет в терминах дизайн-системы и явный список
     того, что не входит в первую версию.
   Согласованные решения запиши в тот же раздел контракта одним PR.
2. Опиши макет словами в терминах дизайн-системы рабочего пространства (pg-card,
   pg-pad, pg-btn, префикс ch- для стилей чата): карточка-секция «Чат команды» под
   блоком «Наша команда»; история подгружается при открытии пространства; форма с
   textarea и кнопкой «Отправить» внизу панели; список сообщений прокручивается вниз.
3. Проведи согласование день 1 и зафиксируй итог в контракте: интервал поллинга,
   лимит истории, поведение при очень длинном сообщении (обрезка или ошибка формы),
   показ времени в UTC, поведение вкладки при двух открытых окнах.
4. Явно перечисли, что НЕ входит в первую версию: личные и ролевые каналы, треды,
   файлы, редактирование и удаление сообщений, отметки прочтения, уведомления,
   WebSocket, пагинация истории, сохранение сообщений после удаления проекта.

Приёмка: контракт не противоречит AGENTS.md и разделу 2 плана; все имена совпадают с
зафиксированной таблицей; документация не содержит обещаний нереализованного API.
Проверки: git diff --check; сверка команд и ссылок в тексте контракта.
Передача: PR в main с описанием «что согласовано, кто подтвердил, открытые вопросы».
Не трогай код, шаблоны, настройки, requirements.txt, README.md и AGENTS.md.
```

### 4.2. Денис — схема БД (модель и миграция)

```text
Ты — помощник владельца схемы БД проекта StudyMate (репозиторий akhaD-max/study-mate).
По правилам AGENTS.md модели и миграции всех Django-приложений делаешь только ты;
остальные разработчики передают тебе изменения схемы. Сейчас спринт 028: чат команды
в рабочем пространстве проекта.

Стек: CPython 3.13.16, Django 5.2.17 LTS, PostgreSQL 17.11. Прочитай сначала:
AGENTS.md (разделы про Git, стек и проверки), README.md (команды запуска и проверок),
docs/team-chat-plan.md (разделы 2.1–2.4 — контракт модели и доступа).

Задача (ветка feat/028-chat-schema от актуальной main):

1. Каркас приложения chat: chat/__init__.py, chat/apps.py с ChatConfig(name="chat",
   verbose_name="Чат"), каталог chat/migrations/__init__.py.
2. Добавь приложение 'chat' в INSTALLED_APPS в config/settings.py — это необходимо
   для генерации миграции; в описании PR пометь эту строку для ревью техлида
   (изменение настроек согласуется с техлидом, правило 4 AGENTS.md).
3. chat/models.py — модель Message строго по контракту раздела 2.2:
   - id: UUIDField(primary_key=True, default=uuid.uuid4, editable=False);
   - project: ForeignKey(projects.Project, on_delete=CASCADE, related_name="messages");
   - author: ForeignKey(settings.AUTH_USER_MODEL, on_delete=CASCADE,
     related_name="chat_messages");
   - body: CharField(max_length=2000);
   - created_at: DateTimeField(auto_now_add=True);
   - Meta: verbose_name «сообщение чата» и множественное число; ordering =
     ("created_at", "id"); Index(fields=["project", "created_at"]) с именем
     chat_message_project_created_idx; CheckConstraint(~Q(body=""),
     name="chat_message_body_non_empty"); verbose_name полей на русском.
4. chat/admin.py: зарегистрируй Message с list_display ("project", "author",
   "created_at"), list_filter ("created_at",), search_fields ("body",),
   readonly_fields ("created_at",).
5. Сгенерируй миграцию chat/migrations/0001_initial.py. Не переписывай применённые
   миграции других приложений и не создавай конкурирующих initial.
6. Проверки на PostgreSQL (команды из README):
   - python manage.py check;
   - python manage.py makemigrations --check --dry-run (изменений сверх твоих нет);
   - python manage.py migrate на пустой БД и на копии схемы без приложения chat с
     тестовыми данными (переход со старой схемы);
   - python -m ruff check .
7. В PR: поля модели, имя миграции, индекс и констрейнт, выполненные команды и
   результаты, что ревью схемы ждёт Влад и QA.

Приёмка: миграция применяется на пустой БД и при переходе с текущей main с данными;
имена полей, related_name, индекс и констрейнт совпадают с контрактом; Ruff чист;
модели и миграции других приложений не изменены.

Не трогай: views, формы, сервисы, шаблоны, config/urls.py, requirements.txt,
README.md, AGENTS.md. Корневой URL /chat/ добавляет Влад после слияния твоей ветки.
```

### 4.3. Влад — backend-API чата

```text
Ты — backend-помощник проекта StudyMate (репозиторий akhaD-max/study-mate): Django
5.2.17 LTS, PostgreSQL 17.11, HTMX 2.0.11. Спринт 028: чат команды. Схема уже
смержена ветвью feat/028-chat-schema (модель chat.Message, миграция 0001_initial).
Прочитай сначала: AGENTS.md (Git, стек, проверки, тесты только в tests/), README.md,
docs/team-chat-plan.md (разделы 2 — контракт эндпоинтов, курсора, доступа и HTMX),
projects/views.py и projects/selectors.py (паттерн двойного рендера по HX-Request,
never_cache, get_team_project), applications/services.py (сервисный стиль кода).

Задача (ветка feat/028-chat-api от актуальной main со смерженной схемой):

1. chat/forms.py: ChatMessageForm(ModelForm) с одним полем body (CharField
   max_length=2000, strip=True, widget textarea rows=3, placeholder «Сообщение
   команде…»), русские labels и сообщения об ошибках («Сообщение не может быть
   пустым.», «Сообщение длиннее 2000 символов.»).
2. chat/selectors.py:
   - recent_messages(project_id, limit=50): последние limit сообщений проекта по
     возрастанию (created_at, id), select_related("author");
   - messages_after(project_id, after_created, after_id, limit=100): сообщения новее
     курсора (created_at > X либо created_at = X и id > Y), по возрастанию,
     select_related("author"); пустые значения курсора возвращают пустой список.
3. chat/services.py: post_message(*, user, project_id, body) -> Message:
   - не аутентифицирован или project_id не найден в доступных пользователю проектах
     (author или ProjectMember) — PermissionDenied с русским сообщением;
   - body после strip пустой или длиннее 2000 — ValidationError с русским сообщением;
   - иначе создать Message(author=user, project=..., body=...) и вернуть его.
4. chat/views.py:
   - thread: login_required, require_GET, never_cache, vary_on_headers("HX-Request");
     доступ через projects.selectors.get_team_project(project_id=..., user=...) (404
     чужим); контекст: project, messages (recent_messages), form (пустая ChatMessageForm),
     last_created/last_id (ISO и str pk последнего сообщения либо пустые строки);
     при HX-Request рендер chat/partials/chat_thread.html, иначе chat/page.html;
   - send: login_required, require_POST, never_cache; тот же доступ; форма
     ChatMessageForm(request.POST); при успехе post_message и рендер панели
     (HTMX) или HttpResponseRedirect на chat:thread (без HTMX); при ошибке — рендер
     панели с привязанной формой и её ошибками;
   - poll: login_required, require_GET, never_cache, vary_on_headers; доступ тот же;
     query-параметры after_created, after_id; контекст messages (messages_after) и
     poll_after_created/poll_after_id — курсор последнего выданного сообщения (если
     выдали новых) либо входящий курсор; рендер только chat/partials/chat_poll.html.
5. chat/urls.py: app_name = "chat"; path("") → thread name="thread",
   path("send/") → send name="send", path("poll/") → poll name="poll".
6. config/urls.py: path("chat/", include("chat.urls")) — изменение корневых URL
   согласовано с техлидом заранее (день 0), в PR пометь строку.
7. Тесты в tests/chat/ (pytest, PostgreSQL, стиль существующих tests/projects):
   - test_access.py: руководитель и участник получают 200 на thread/send/poll;
     заявка pending, внешний пользователь и покинувший проект — 404; аноним —
     редирект на вход; send и poll от пользователя без доступа — 404;
   - test_send.py: успех создаёт сообщение с автором и временем; пустое и пробельное
     сообщение и длина > 2000 — ошибка формы с сохранением введённого значения;
     POST без HTMX даёт 302 на chat:thread;
   - test_poll.py: poll возвращает только сообщения новее курсора; при пустом
     курсоре — пустой список; limit соблюдается; порядок по возрастанию.
8. Проверки: python -m ruff check .; python -m pytest tests; python manage.py check;
   python manage.py makemigrations --check --dry-run; python manage.py migrate --check.
9. В PR: эндпоинты, имена, контексты, HTMX-контракт, число тестов и результаты,
   невыполненные проверки с причиной.

Приёмка: контракт раздела 2 реализован без самодеятельных имён; доступ проверяется
на каждом эндпоинте; миграции не создаются (схема — зона Дениса, при необходимости
передавай ему запросы); шаблоны и CSS не создаются (их делает фронтенд по твоему
контракту контекста); requirements.txt, README.md, AGENTS.md не тронуты.
```

### 4.4. Фронтенд — вкладка чата в рабочем пространстве

```text
Ты — фронтенд-помощник проекта StudyMate (репозиторий akhaD-max/study-mate). UI —
Django templates + HTMX 2.0.11 из static/vendor (локально, без npm и без новых JS
библиотек). Спринт 028: чат команды в рабочем пространстве проекта. Backend-API уже
смержен (feat/028-chat-api): chat:thread, chat:send, chat:poll и контексты описаны в
docs/team-chat-plan.md раздел 2 — читай его первым, вместе с AGENTS.md и README.md.
Также прочитай projects/templates/projects/team.html (там отключённые кнопки «Чат»
и «Задачи»), templates/workflow.html и templates/base.html (блоки extra_head и
layout, подключение HTMX), static/css/incoming.css (как оформляется новый CSS).

Задача (ветка feat/028-chat-frontend от актуальной main с API):

1. chat/templates/chat/partials/chat_message.html — строка сообщения:
   <article class="ch-message"> с автором (full_name либо часть email до @), датой
   и временем {{ message.created_at|date:"d.m.Y H:i" }} и текстом |linebreaks.
2. chat/templates/chat/partials/chat_thread.html — корневой <section id="chat-panel"
   class="pg-card pg-pad ch-panel">: заголовок «Чат команды», список
   <div id="chat-messages" class="ch-messages" role="log" aria-live="polite"> с
   строками или пустым состоянием «Пока нет сообщений. Напишите первым.»; форма
   method="post" action="{% url 'chat:send' project.id %}" с hx-post, hx-target
   "#chat-panel", hx-swap="outerHTML", {% csrf_token %}, textarea из {{ form.body }}
   и кнопкой «Отправить»; блок ошибок формы role="alert"; внизу
   <div id="chat-poll" hx-get="{% url 'chat:poll' project.id %}?after_created=...&after_id=..."
   hx-trigger="every 5s" hx-swap="outerHTML"> с курсором из контекста
   (poll_after_created/poll_after_id либо last_created/last_id).
3. chat/templates/chat/partials/chat_poll.html — строки новых сообщений (include
   chat_message.html) и тот же блок #chat-poll с обновлённым курсором; без новых
   сообщений — только блок #chat-poll с прежним курсором.
4. chat/templates/chat/page.html — полная страница: наследует workflow.html, hero с
   названием проекта и ссылкой назад в рабочее пространство, внутри include
   chat_thread.html; подключает static/css/chat.css через block extra_head с
   {{ block.super }}.
5. Рабочее пространство: в projects/templates/projects/team.html замени отключённую
   кнопку «Чат» на карточку-секцию чата: контейнер с id="chat-panel", внутри
   hx-get="{% url 'chat:thread' project.id %}" hx-trigger="load once"
   hx-swap="outerHTML" и плейсхолдер «Загрузка чата…» с <noscript>-ссылкой на
   страницу /chat/<uuid:project_id>/. Кнопку «Задачи» оставь отключённой.
6. static/css/chat.css — оформление в языке рабочего пространства (карточки pg-card,
   кнопки pg-btn): список сообщений с прокруткой и отступами, строки сообщений с
   фоном, имя автора и время отдельным блоком метаданных, форма внизу панели, состояния ошибок и
   пустого чата, адаптив; все классы с префиксом ch-. Подключи файл в team.html и
   page.html через extra_head с {{ block.super }}.
7. static/js/chat.js (минимальный, defer): после htmx:afterRequest успешного send и
   после вставки поллинга прокручивать #chat-messages вниз; уважать
   prefers-reduced-motion при плавности прокрутки. Никаких других JS-библиотек.
8. Проверки в браузере (docker compose up, seed_demo): история видна при открытии
   пространства; отправка без перезагрузки; из второго браузера/аккаунта сообщение
   появляется само за ~5 секунд; ошибка формы не теряет введённый текст; без доступа
   страница чата даёт 404. Плюс python -m ruff check . и существующие pytest.
9. В PR: что встроено, скриншоты или описание состояний, команды и результаты,
   ограничения.

Приёмка: история, форма, отправка и поллинг работают на HTMX без новых зависимостей;
имена целей #chat-panel и #chat-poll совпадают с контрактом; доступ не обходится
клиентской логикой (сервер сам отдаёт 404); CSS изолирован префиксом ch-; доступность:
role="log"/aria-live у списка, role="alert" у ошибок, клавиатурная отправка формой.

Не трогай: модели, миграции, views, forms, services, config, requirements.txt,
README.md, AGENTS.md.
```

### 4.5. QA / интеграция

```text
Ты — QA-помощник проекта StudyMate (репозиторий akhaD-max/study-mate): Django 5.2.17,
PostgreSQL 17.11, HTMX. Спринт 028: чат команды; backend и frontend смержены.
Прочитай сначала: AGENTS.md (правила проверок и тестов в tests/), README.md (команды
запуска, seed_demo), docs/team-chat-plan.md (разделы 1, 2.4 — объём и матрица
доступа), docs/sprint6/qa_report.md (формат QA-отчёта), tests/conftest.py.

Задача (ветка feat/028-chat-integration от актуальной main с UI):

1. Добавь интеграционные pytest-тесты в tests/chat/ (не дублируй юнит-тесты Влада,
   проверяй связку страницы и API):
   - два аккаунта (руководитель и участник): участник отправляет сообщение,
     руководитель видит его в истории thread и получает через poll;
   - повторный вход: после logout и login история сохраняется и грузется;
   - запрет доступа: пользователь с pending-заявкой и внешний пользователь получают
     404 на thread/send/poll; после leave_project старый участник получает 404;
   - валидация: пустое, пробельное и слишком длинное сообщение не создают запись;
   - poll не возвращает уже просмотренные сообщения при повторном вызове с тем же
     курсором.
2. Ручная проверка в браузере (docker compose up --build, migrate, seed_demo, два
   аккаунта в разных окнах/браузерах):
   - отправка и получение без перезагрузки (интервал ~5 секунд);
   - повторный вход и открытие пространства — история на месте;
   - отказ доступа и 404 при прямом заходе на /chat/<uuid>/ чужого проекта;
   - состояния: пустой чат, ошибка формы, очень длинное сообщение;
   - выключенный JS: история видна на странице /chat/<uuid>/, отправка формой даёт
     редирект и сообщение появляется.
3. Проверки миграций и окружения: migrate на пустой БД и переход с main без chat;
   python -m ruff check .; python -m pytest tests (весь набор).
4. Отчёт docs/team-chat-qa.md по образцу docs/sprint6/qa_report.md: среда, команды,
   результаты каждого кейса (пройдено/провалено + причина), статус исправлений,
   следующий шаг и ответственный; провалы не «замазывай» — фиксируй как дефекты с
   ответственными разработчиками.

Приёмка: весь набор pytest зелёный; ручные кейсы из пункта 2 заполнены результатами;
дефекты заведены с виновными и ветками; отчёт приложен в PR.

Не трогай: код приложения (дефекты чинят владельцы модулей — ты заводишь и
повторяешь проверку), миграции, requirements.txt, README.md, AGENTS.md.
```

### 4.6. Техлид — зависимости, настройки, документация

```text
Ты — помощник техлида проекта StudyMate (репозиторий akhaD-max/study-mate). По
AGENTS.md ведение requirements.txt, AGENTS.md и README.md — твоя ответственность, и
изменения настроек, корневых URL и базовых шаблонов согласуются с тобой.

Спринт 028 добавляет чат команды: новое приложение chat, корневой URL /chat/,
доставка новых сообщений поллингом HTMX (hx-trigger="every 5s"), без новых pip- и
npm-зависимостей и без WebSocket/Channels/Redis. Контракт: docs/team-chat-plan.md.

Задачи:

1. День 0: письменно подтверди в ветке задачи спринта: приложение chat в
   INSTALLED_APPS, корневой include("chat.urls") в config/urls.py, отсутствие новых
   зависимостей (поллинг — штатный HTMX из static/vendor). Отметь, что строки
   settings/urls вносятся в ветках feat/028-chat-schema и feat/028-chat-api и
   попадают под твоё ревью.
2. Проверь ветки схемы и API на соответствие правилам AGENTS.md: состав
   requirements.txt не изменён, миграции только chat, конвенции имён.
3. После интеграции всех веток обнови README.md: строка chat в таблице модулей
   (ответственность: чат команды, история, отправка, поллинг), короткий раздел о
   чате в «Текущее состояние» и упоминание в бизнес-правилах (доступ, лимит 2000,
   50 сообщений истории). Изменения — только по согласованию с владельцем задачи.
4. Прогони полный набор проверок main после интеграции: ruff, pytest, manage.py
   check, makemigrations --check --dry-run, migrate --check; зафиксируй результаты
   в PR или отчёте спринта.

Приёмка: решения дня 0 зафиксированы; README и при необходимости AGENTS.md обновлены
одним согласованным PR; полный набор проверок зелёный; версии в requirements.txt не
менялись.

Не трогай: код приложений и шаблоны (их ревью — отдельная задача), миграции.
```

## 5. Порядок сборки и общий чек-лист спринта

Команды из README (PostgreSQL и веб через Docker Compose):

```bash
docker compose build
docker compose up -d db
docker compose run --rm web python manage.py migrate
docker compose run --rm --no-deps --user 0 --volume "${PWD}:/workspace" --workdir /workspace web python scripts/setup_env.py   # при первом запуске
docker compose run --rm web python manage.py seed_demo --password "LocalDemo-ChangeMe"
docker compose up web   # http://127.0.0.1:8000
```

Проверки каждой ветки (минимум по AGENTS.md):

```bash
python -m ruff check .
python -m pytest tests            # полный набор перед интеграцией
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --check   # при доступной БД
```

Чек-лист интеграции:

- [ ] Контракт чата смержен в `main` (`a32c279`); имена совпадают с разделом 2;
      решения из «Решения для согласования» закрыты (028.1).
- [ ] Схема и миграция проверены на пустой БД и на переходе с main с данными.
- [ ] Доступ проверяется сервером на всех трёх эндпоинтах; аноним — редирект.
- [ ] История, отправка и поллинг работают в браузере с двумя аккаунтами.
- [ ] Повторный вход сохраняет историю; выход участника закрывает доступ.
- [ ] QA-отчёт приложен, дефекты закрыты или заведены.
- [ ] README обновлён техлидом; PR в `main` оформлены с описаниями и результатами
      проверок; merge выполняет владелец задачи.

Формат передачи по каждой ветке (AGENTS.md): задача, ветка и PR, изменённые файлы и
поведение, миграции и зависимости, выполненные команды и результаты, невыполненные
проверки с причиной, вопросы и владелец следующего шага.