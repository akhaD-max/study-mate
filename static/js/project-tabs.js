// Ссылки открывают вкладки и без JavaScript.
function activateTab(tab, focus = true) {
    const tablist = tab.closest('[role="tablist"]');
    if (!tablist) return;
    const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
    tabs.forEach((item) => {
        const selected = item === tab;
        item.setAttribute("aria-selected", String(selected));
        item.tabIndex = selected ? 0 : -1;
        const panel = document.getElementById(item.getAttribute("aria-controls"));
        if (panel) {
            panel.hidden = !selected;
            if (selected) {
                const content = panel.querySelector("#chat-panel[hx-get], #tasks-panel[hx-get]");
                if (content) window.htmx?.trigger(content, "workspace-open");
            }
        }
    });
    if (focus) tab.focus();
}

document.addEventListener("click", (event) => {
    const tab = event.target.closest('[role="tab"]');
    if (!tab || event.defaultPrevented) return;
    if (tab instanceof HTMLAnchorElement) {
        if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        const url = new URL(tab.dataset.workspaceUrl || tab.href, location.href);
        if (url.href !== location.href) history.pushState(null, "", url);
    }
    activateTab(tab);
});

window.addEventListener("popstate", () => {
    const name = new URLSearchParams(location.search).get("tab") || "info";
    const tab = document.getElementById(`pg-tab-${name}`) || document.getElementById("pg-tab-info");
    if (tab) activateTab(tab, false);
});

document.addEventListener("keydown", (event) => {
    const tab = event.target.closest('[role="tab"]');
    if (!tab) return;
    const tablist = tab.closest('[role="tablist"]');
    if (!tablist) return;
    const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
    const index = tabs.indexOf(tab);
    if (index < 0) return;
    let next = null;
    if (event.key === "ArrowRight") next = tabs[(index + 1) % tabs.length];
    if (event.key === "ArrowLeft") next = tabs[(index - 1 + tabs.length) % tabs.length];
    if (event.key === "Home") next = tabs[0];
    if (event.key === "End") next = tabs[tabs.length - 1];
    if (event.key === " " && tab instanceof HTMLAnchorElement) next = tab;
    if (!next) return;
    event.preventDefault();
    next.click();
});
