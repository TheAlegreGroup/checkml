() => {
    if (window.__checkmlProgressAnnouncements) return;
    window.__checkmlProgressAnnouncements = true;
    let previousKey = null;
    let scheduled = false;
    const update = () => {
        scheduled = false;
        const progress = document.querySelector("#evaluation-workflow-progress .workflow-progress");
        const announcement = document.getElementById("evaluation-announcement");
        if (!progress || !announcement) return;
        const { progressKey, progressState, progressMessage } = progress.dataset;
        if (!progressKey || !progressMessage || progressKey === previousKey) return;
        const initialIdle = previousKey === null && progressState === "idle";
        previousKey = progressKey;
        if (!initialIdle) announcement.textContent = progressMessage;
    };
    const observer = new MutationObserver((mutations) => {
        const relevant = mutations.some(({ target, addedNodes }) =>
            target instanceof Element && target.closest("#evaluation-workflow-progress") ||
            [...addedNodes].some(node => node instanceof Element && (
                node.matches("#evaluation-workflow-progress, #evaluation-announcement") ||
                node.querySelector("#evaluation-workflow-progress, #evaluation-announcement")
            ))
        );
        if (relevant && !scheduled) {
            scheduled = true;
            requestAnimationFrame(update);
        }
    });
    observer.observe(document.body, { childList: true, subtree: true, attributes: true,
        attributeFilter: ["data-progress-key"] });
    update();
}
