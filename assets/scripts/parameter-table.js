
() => {
    if (window.__checkmlParameterTableStarted) return [];
    window.__checkmlParameterTableStarted = true;

    const configure = () => {
        const component = document.querySelector("#model-parameters-table");
        if (!component) return;

        component.querySelectorAll("button").forEach((button) => {
            const label = `${button.getAttribute("aria-label") || ""} ${button.getAttribute("title") || ""} ${button.textContent || ""}`.toLowerCase();
            if (label.includes("copy table") || label.includes("copy data") || label.includes("fullscreen") || label.includes("full screen")) {
                button.style.setProperty("display", "none", "important");
            }
        });

        const table = component.querySelector("table");
        const scroller = table && table.parentElement;
        if (!scroller) return;
        scroller.style.setProperty("display", "block", "important");
        scroller.style.setProperty("height", "460px", "important");
        scroller.style.setProperty("max-height", "460px", "important");
        scroller.style.setProperty("overflow-y", "auto", "important");
        scroller.style.setProperty("overflow-x", "auto", "important");
        scroller.style.setProperty("overscroll-behavior", "contain", "important");
    };

    configure();
    new MutationObserver(configure).observe(document.body, {childList: true, subtree: true});
    return [];
}
