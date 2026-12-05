() => {
    if (window.__checkmlPdfPreviewsStarted) return [];
    window.__checkmlPdfPreviewsStarted = true;
    const observed = new Set();
    const observer = new IntersectionObserver(entries => {
        for (const entry of entries) {
            const page = entry.target;
            if (!entry.isIntersecting || !page.isConnected || entry.boundingClientRect.width <= 0) continue;
            observer.unobserve(page);
            observed.delete(page);
            const url = page.dataset.previewSrc;
            const image = page.querySelector('[data-preview-image]');
            const status = page.querySelector('.pdf-page-status');
            if (!image || !status || !/^\/checkml-preview\/[a-f0-9]{32}\/[a-f0-9]{64}\.png$/.test(url || '')) continue;
            page.dataset.previewStarted = 'true';
            status.textContent = 'Loading page preview…';
            image.onload = () => {
                if (!page.isConnected) return;
                image.hidden = false;
                status.hidden = true;
            };
            image.onerror = () => {
                if (!page.isConnected) return;
                image.hidden = true;
                status.textContent = 'This page preview is unavailable or expired. Use Download PDF to open the report.';
                page.style.aspectRatio = 'auto';
                page.style.minHeight = '80px';
            };
            image.src = url;
        }
    }, {rootMargin: '200px 0px'});
    let scheduled = false;
    function bind() {
        scheduled = false;
        for (const page of observed) {
            if (!page.isConnected) { observer.unobserve(page); observed.delete(page); }
        }
        document.querySelectorAll('.pdf-preview-page[data-preview-src]:not([data-preview-started])').forEach(page => {
            if (!observed.has(page)) { observed.add(page); observer.observe(page); }
        });
    }
    new MutationObserver(() => {
        if (!scheduled) { scheduled = true; requestAnimationFrame(bind); }
    }).observe(document.body, {subtree: true, childList: true});
    bind();
    return [];
}
