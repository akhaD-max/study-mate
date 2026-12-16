(() => {
    const focusAfterUpdate = new WeakMap();
    const boardFor = (element) => element?.closest("#tasks-panel");
    let draggedCard = null;
    let draggedBoard = null;

    function closestElement(target, selector) {
        return target instanceof Element ? target.closest(selector) : null;
    }

    function transitionButton(card, status) {
        return Array.from(card.querySelectorAll('.tk-transitions button[name="status"]'))
            .find((button) => button.value === status);
    }

    function clearDropTargets(board) {
        board?.querySelectorAll(".tk-column.is-drop-target").forEach((column) => {
            column.classList.remove("is-drop-target");
        });
    }

    function finishDrag(card = draggedCard, board = draggedBoard) {
        card?.classList.remove("is-dragging");
        clearDropTargets(board);
        draggedCard = null;
        draggedBoard = null;
    }

    document.addEventListener("dragstart", (event) => {
        const handle = closestElement(event.target, ".tk-drag-handle");
        if (!handle) return;
        const card = handle.closest(".tk-card");
        const board = boardFor(card);
        if (!card || !board || !event.dataTransfer
            || !card.querySelector('.tk-transitions button[name="status"]')) {
            event.preventDefault();
            return;
        }
        draggedCard = card;
        draggedBoard = board;
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", card.id);
        card.classList.add("is-dragging");
    });

    document.addEventListener("dragover", (event) => {
        if (!draggedCard || !draggedBoard) return;
        const column = closestElement(event.target, ".tk-column");
        if (!column || !draggedBoard.contains(column)) {
            clearDropTargets(draggedBoard);
            return;
        }
        event.preventDefault();
        if (!transitionButton(draggedCard, column.dataset.dropStatus)) {
            if (event.dataTransfer) event.dataTransfer.dropEffect = "none";
            clearDropTargets(draggedBoard);
            return;
        }
        if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
        draggedBoard.querySelectorAll(".tk-column.is-drop-target").forEach((target) => {
            if (target !== column) target.classList.remove("is-drop-target");
        });
        column.classList.add("is-drop-target");
    });

    document.addEventListener("drop", (event) => {
        const column = closestElement(event.target, ".tk-column");
        if (!draggedCard || !draggedBoard || !column || !draggedBoard.contains(column)) return;
        event.preventDefault();
        const button = transitionButton(draggedCard, column.dataset.dropStatus);
        if (!button) {
            clearDropTargets(draggedBoard);
            return;
        }
        finishDrag();
        button.click();
    });

    document.addEventListener("dragend", (event) => {
        const card = closestElement(event.target, ".tk-card");
        finishDrag(card || draggedCard, boardFor(card) || draggedBoard);
    });

    function showDialog(dialog) {
        if (dialog.open) dialog.removeAttribute("open");
        dialog.showModal();
        const field = dialog.querySelector('[aria-invalid="true"]') || dialog.querySelector('input[name="title"]');
        field?.focus();
    }

    function showRequestedDialog() {
        const dialog = document.querySelector("#tk-dialog[open]:not(:modal)");
        if (!dialog || typeof dialog.showModal !== "function") return false;
        showDialog(dialog);
        return true;
    }

    document.addEventListener("click", (event) => {
        const trigger = event.target.closest("#tk-open, #tk-cancel");
        if (!trigger || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        const dialog = document.getElementById("tk-dialog");
        if (!dialog || typeof dialog.showModal !== "function") return;
        event.preventDefault();
        if (trigger.id === "tk-open") showDialog(dialog);
        else dialog.close();
    });

    document.addEventListener("close", (event) => {
        if (event.target.id !== "tk-dialog") return;
        const cancel = document.getElementById("tk-cancel");
        const action = new URL(event.target.querySelector("form").action);
        if (location.pathname === action.pathname || new URLSearchParams(location.search).has("create")) {
            history.replaceState(null, "", cancel.href);
        }
        document.getElementById("tk-open")?.focus();
    }, true);

    document.addEventListener("htmx:beforeRequest", ({ detail }) => {
        const form = detail.elt;
        if (!boardFor(form)) return;
        const error = form.querySelector(".tk-network-error")
            || boardFor(form).querySelector(".tk-network-error");
        if (error) error.hidden = true;
        if (form.matches(".tk-create-form")) focusAfterUpdate.set(detail.xhr, "tk-open");
        else if (form.closest(".tk-card")) focusAfterUpdate.set(detail.xhr, form.closest(".tk-card").id);
    });

    document.addEventListener("htmx:beforeSwap", ({ detail }) => {
        if (!boardFor(detail.target) || !detail.xhr.responseURL) return;
        const response = new URL(detail.xhr.responseURL);
        if (!response.pathname.endsWith("/accounts/login/")) return;
        detail.shouldSwap = false;
        response.searchParams.set("next", location.pathname + location.search);
        location.assign(response);
    });

    document.addEventListener("htmx:afterSettle", ({ detail }) => {
        if (detail.elt.id !== "tasks-panel" || showRequestedDialog()) return;
        const target = document.getElementById(focusAfterUpdate.get(detail.xhr));
        if (!target) return;
        const details = target.querySelector(".tk-card-details");
        if (details) {
            details.open = true;
            (details.querySelector('[aria-invalid="true"]') || details.querySelector("summary")).focus();
        } else {
            target.focus();
        }
    });

    function showNetworkError({ detail }) {
        const board = boardFor(detail.elt);
        if (!board) return;
        const error = detail.elt.querySelector(".tk-network-error") || board.querySelector(".tk-network-error");
        if (!error) return;
        error.hidden = false;
        error.textContent = [403, 404].includes(detail.xhr?.status)
            ? "Действие недоступно. Обновите страницу."
            : "Не удалось обновить задачи. Проверьте соединение и повторите попытку.";
    }

    for (const name of ["htmx:responseError", "htmx:sendError", "htmx:timeout"]) {
        document.addEventListener(name, showNetworkError);
    }
    showRequestedDialog();
})();
