(() => {
    if (document.studyMateNotifications) return;
    document.studyMateNotifications = true;

    const types = {
        task_assigned: ["Задача", "К задаче"],
        application_submitted: ["Новая заявка", "К входящим заявкам"],
        invitation_received: ["Приглашение", "К приглашению"],
        application_decided: ["Решение по заявке", "К моим заявкам"],
    };
    const date = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" });
    const pageSize = 50;
    const validDate = value => typeof value === "string"
        && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z$/.test(value) && Number.isFinite(Date.parse(value));
    const validItem = item => item && Object.hasOwn(types, item.type)
        && /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(item.id)
        && typeof item.message === "string" && validDate(item.createdAt)
        && (item.readAt === null || validDate(item.readAt))
        && (item.projectTitle === null || typeof item.projectTitle === "string")
        && (item.targetUrl === null || typeof item.targetUrl === "string");

    function text(element, value) {
        if (element.textContent !== value) element.textContent = value;
    }

    function mount(entry, center) {
        const { listUrl, readUrl, csrf, logoutUrl } = entry.dataset;
        const csrfCookie = () => document.cookie.split("; ").find(part => part.startsWith("csrftoken="));
        const originalCookie = csrfCookie();
        const trigger = entry.querySelector(".nt-trigger");
        const counter = entry.querySelector("[data-count]");
        const find = selector => center.querySelector(selector);
        const status = find(".nt-status");
        const list = find(".nt-list");
        const more = find(".nt-more");
        const retry = find(".nt-retry");
        const events = new AbortController();
        const patches = new Map();
        let items = new Map();
        let timer, loading;
        let stopped = false;
        let retryAppend = false;

        function notice(message, failed = false) {
            text(status, message);
            retry.hidden = !failed;
            entry.classList.toggle("nt-stale", failed);
            text(entry.querySelector("[data-note]"), failed ? " Данные не обновлены" : "");
        }

        function pause() {
            clearInterval(timer);
            timer = null;
            loading?.abort();
            loading = null;
            for (const [row, request] of patches) {
                request.abort();
                result(row, "Чтение не подтверждено.", true);
            }
            patches.clear();
        }

        function endSession() {
            stopped = true;
            pause();
            items.clear();
            list.replaceChildren();
            more.hidden = true;
            text(counter, "—");
            notice("Чтобы увидеть уведомления, войдите в аккаунт.");
            find(".nt-login").hidden = false;
            if (center.open) find(".nt-login").focus();
        }

        // Django меняет CSRF при входе. Не смешиваем данные разных сессий при возврате из истории.
        function sameSession() {
            if (csrfCookie() === originalCookie) return true;
            endSession();
            return false;
        }

        async function api(url, request, method = "GET") {
            const headers = { Accept: "application/json" };
            if (method === "PATCH") headers["X-CSRFToken"] = csrf;
            const signal = AbortSignal.any([request.signal, AbortSignal.timeout(12000)]);
            const response = await fetch(url, {
                method, headers, signal, credentials: "same-origin", mode: "same-origin",
                cache: "no-store", redirect: "error",
            });
            signal.throwIfAborted();
            if (response.status === 401) endSession();
            if (response.status !== 200) throw response;
            const data = await response.json();
            signal.throwIfAborted();
            return data;
        }

        function result(row, message, failed = false, reload = false) {
            text(row.querySelector(".nt-result"), message);
            row.querySelector(".nt-repeat").hidden = !failed || reload;
            row.querySelector(".nt-reload").hidden = !reload;
        }

        function update(row, item) {
            const field = selector => row.querySelector(selector);
            const [type, action] = types[item.type];
            const url = item.targetUrl;
            const available = /^\/(?![\/\\])/.test(url) && new URL(url, location.href).origin === location.origin;
            text(field(".nt-type"), type);
            text(field(".nt-project"), available ? item.projectTitle || "" : "");
            text(field(".nt-message"), item.message);
            text(field("time"), date.format(new Date(item.createdAt)));
            field("time").dateTime = item.createdAt;
            row.classList.toggle("nt-new", !item.readAt);
            text(field(".nt-state"), item.readAt ? "Прочитано" : "Новое");
            if (item.readAt && !patches.has(row) && !row.dataset.failed) {
                result(row, "Прочитано " + date.format(new Date(item.readAt)));
            }
            const link = field(".nt-target");
            text(link, action);
            link.hidden = !available;
            if (available) link.href = url;
            else link.removeAttribute("href");
            field(".nt-unavailable").hidden = available;
        }

        // Обновляем существующие строки на месте. Порядок прежних UUID не меняется.
        function render(firstNew) {
            const focused = document.activeElement;
            const body = find(".nt-body");
            const top = body.getBoundingClientRect().top;
            const rows = new Map(Array.from(list.children, row => [row.dataset.id, row]));
            const anchor = Array.from(rows.values()).find(row =>
                items.has(row.dataset.id) && row.getBoundingClientRect().bottom > top);
            const before = anchor?.getBoundingClientRect().top;
            for (const [id, row] of rows) {
                if (!items.has(id)) row.remove();
            }
            let next = list.firstElementChild;
            for (const [id, item] of items) {
                let row = rows.get(id);
                if (!row) {
                    row = find(".nt-template").content.firstElementChild.cloneNode(true);
                    row.dataset.id = id;
                    row.querySelector(".nt-detail").id = "nt-" + id;
                    row.querySelector(".nt-summary").setAttribute("aria-controls", "nt-" + id);
                }
                update(row, item);
                if (row !== next) list.insertBefore(row, next);
                next = row.nextElementSibling;
            }
            if (anchor && body.scrollTop) body.scrollTop += anchor.getBoundingClientRect().top - before;
            if (firstNew && focused === more) {
                find('[data-id="' + firstNew.id + '"] .nt-summary').focus();
            } else if (focused && (!focused.isConnected || focused.hidden)) {
                (find(".nt-summary") || find(".nt-close") || find("#nt-title")).focus({ preventScroll: true });
            }
        }

        async function refresh(append = false) {
            if (!timer || loading || patches.size || !sameSession()) return;
            const request = loading = new AbortController();
            const previous = Array.from(items.values()).at(-1);
            const merged = append ? new Map(items) : new Map();
            let cursor = append ? previous : null;
            let data;
            try {
                // Новые записи сдвигают страницы. Доходим до прежней границы по паре из API.
                do {
                    const url = new URL(listUrl, location.href);
                    if (cursor) {
                        url.searchParams.set("beforeCreatedAt", cursor.createdAt);
                        url.searchParams.set("beforeId", cursor.id);
                    }
                    data = await api(url, request);
                    if (request.signal.aborted || !sameSession()) return;
                    if (!Number.isSafeInteger(data.unreadCount) || data.unreadCount < 0
                        || !Array.isArray(data.items) || data.items.length > pageSize
                        || !data.items.every(validItem)) throw Error();
                    for (const item of data.items) merged.set(item.id, item);
                    const last = data.items.at(-1);
                    if (last && cursor && last.createdAt + last.id >= cursor.createdAt + cursor.id) throw Error();
                    cursor = last;
                } while (!append && previous && data.items.length === pageSize
                    && cursor.createdAt + cursor.id > previous.createdAt + previous.id);

                items = merged;
                text(counter, String(data.unreadCount));
                notice(items.size ? "" : "Пока нет уведомлений");
                render(append && data.items[0]);
                if (document.activeElement === more && !data.items.length) {
                    list.lastElementChild?.querySelector(".nt-summary").focus();
                }
                more.hidden = data.items.length < pageSize;
            } catch {
                if (request.signal.aborted) return;
                retryAppend = append;
                notice(counter.textContent === "…"
                    ? "Не удалось загрузить уведомления. Проверьте соединение."
                    : "Не удалось обновить уведомления. Счётчик может быть устаревшим.", true);
            } finally {
                if (loading === request) loading = null;
            }
        }

        async function read(row) {
            if (!timer || patches.has(row) || !sameSession()) return;
            const id = row.dataset.id;
            const request = new AbortController();
            patches.set(row, request);
            loading?.abort();
            loading = null;
            result(row, "Отмечаем прочитанным…");
            try {
                const url = readUrl.replace("00000000-0000-0000-0000-000000000000", id);
                const data = await api(url, request, "PATCH");
                if (request.signal.aborted || !sameSession()) return;
                if (data.id !== id || !validDate(data.readAt)) throw Error();
                delete row.dataset.failed;
                items.get(id).readAt = data.readAt;
            } catch (error) {
                if (request.signal.aborted) return;
                row.dataset.failed = "true";
                const reload = error.status === 403;
                result(row, reload ? "Не удалось подтвердить запрос. Обновите страницу."
                    : "Не удалось подтвердить прочтение. Попробуйте ещё раз.", true, reload);
            } finally {
                if (patches.get(row) === request) {
                    patches.delete(row);
                    update(row, items.get(id));
                    refresh();
                }
            }
        }

        function resume() {
            if (stopped || timer || document.hidden) return;
            timer = setInterval(() => refresh(), 15000);
            refresh();
        }

        const on = (target, name, handler) => target.addEventListener(name, handler, { signal: events.signal });
        on(trigger, "click", () => {
            if (!stopped) sameSession();
            if (center.showModal) center.showModal();
            else find("#nt-title").focus();
        });
        on(center, "click", event => {
            const button = event.target.closest("button");
            if (!button) return;
            if (button.matches(".nt-close")) center.close();
            if (button === more) refresh(true);
            if (button === retry) refresh(retryAppend);
            if (button.matches(".nt-reload")) location.reload();
            const row = button.closest(".nt-item");
            if (!row) return;
            const summary = row.querySelector(".nt-summary");
            if (button === summary) {
                const detail = row.querySelector(".nt-detail");
                detail.hidden = !detail.hidden;
                summary.setAttribute("aria-expanded", String(!detail.hidden));
                if (!detail.hidden) read(row);
            } else if (button.matches(".nt-repeat")) {
                summary.focus({ preventScroll: true });
                read(row);
            }
        });
        on(document, "submit", event => {
            if (event.target.action === new URL(logoutUrl, location.href).href) endSession();
        });
        on(document, "visibilitychange", () => document.hidden ? pause() : resume());
        on(window, "pagehide", pause);
        on(window, "pageshow", resume);
        if (/^#(?:tk-task|application)-[a-f0-9-]{36}$/.test(location.hash)
            && !document.getElementById(location.hash.slice(1))) {
            const missing = entry.querySelector(".nt-missing");
            missing.hidden = false;
            on(missing.querySelector("button"), "click", () => {
                missing.hidden = true;
                trigger.focus();
                trigger.click();
            });
        }
        resume();
        return () => {
            pause();
            events.abort();
        };
    }

    let currentEntry, currentCenter, dispose;
    function connect() {
        const entry = document.querySelector("[data-notifications]");
        const center = document.getElementById("nt-center");
        if (entry === currentEntry && center === currentCenter) return;
        dispose?.();
        currentEntry = entry;
        currentCenter = center;
        dispose = entry && center ? mount(entry, center) : null;
    }
    document.addEventListener("htmx:afterSwap", connect);
    document.addEventListener("htmx:historyRestore", connect);
    connect();
})();
