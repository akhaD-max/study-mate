(() => {
    let lastCursor = "";
    const panelFor = (element) => element?.closest?.("#chat-panel");
    const scrollHistory = () => {
        const history = document.getElementById("chat-messages");
        if (!history) return;
        history.scrollTo({
            top: history.scrollHeight,
            behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
        });
    };

    const scrollOnNewMessages = () => {
        const cursor = document.getElementById("chat-poll")?.dataset.chatCursor;
        if (cursor && cursor !== lastCursor) {
            lastCursor = cursor;
            scrollHistory();
        }
    };
    document.addEventListener("DOMContentLoaded", scrollOnNewMessages);
    document.addEventListener("htmx:afterSettle", (event) => {
        if (panelFor(event.detail.elt)) scrollOnNewMessages();
    });
    document.addEventListener("htmx:beforeSwap", (event) => {
        if (!panelFor(event.detail.target)) return;
        const response = event.detail.xhr;
        // Истёкшая сессия не должна вставлять страницу входа внутрь чата.
        if (response.responseURL && new URL(response.responseURL).pathname === "/accounts/login/") {
            event.detail.shouldSwap = false;
            const login = new URL(response.responseURL);
            login.searchParams.set("next", window.location.pathname + window.location.search);
            window.location.assign(login.href);
        }
    });
    document.addEventListener("htmx:afterRequest", (event) => {
        if (!event.detail.successful) return;
        const panel = panelFor(event.detail.elt);
        const error = panel?.querySelector(".ch-network-error");
        if (error) error.hidden = true;
    });
    const showNetworkError = (event) => {
        const panel = panelFor(event.detail.elt);
        const error = panel?.querySelector(".ch-network-error");
        if (!error) return;
        const status = event.detail.xhr?.status;
        error.hidden = false;
        error.textContent = status === 404
            ? "Доступ к чату закрыт. Обновите страницу."
            : "Не удалось обновить чат. Проверьте соединение и повторите попытку.";
        if (status === 404) document.getElementById("chat-poll")?.remove();
    };
    for (const name of ["htmx:responseError", "htmx:sendError", "htmx:timeout"]) {
        document.addEventListener(name, showNetworkError);
    }
})();
