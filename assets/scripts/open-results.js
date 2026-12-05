
(destination) => {
    if (!destination) return [];
    const results = document.getElementById("results-tab-button");
    if (results?.getAttribute("aria-selected") === "false") results.click();
    window.requestAnimationFrame(() => {
        const tab = document.getElementById(`${destination}-tab-button`);
        if (tab?.getAttribute("aria-selected") === "false") tab.click();
        document.getElementById("main-navigation")?.scrollIntoView({block: "start"});
    });
    return [];
}
