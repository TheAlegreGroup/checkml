() => {
    if (window.__checkmlInspectorStarted) return [];
    window.__checkmlInspectorStarted = true;
    const controllers = new WeakMap();
    const plots = new WeakMap();
    const optionLimit = 200;

    function controller(root) {
        const encoded = root.getAttribute("data-inspector-payload");
        const previous = controllers.get(root);
        if (previous?.encoded === encoded) return previous;
        let payload;
        try { payload = JSON.parse(encoded); } catch { return null; }
        const points = payload.points || [];
        const byRow = new Map(points.map(point => [String(point[0]), point]));
        const search = root.querySelector("#inspector-search");
        const cell = root.querySelector("#inspector-cell");
        const select = root.querySelector("#inspector-point");
        const count = root.querySelector("#inspector-count");
        const mode = root.querySelector("[data-inspector-mode]");
        if (!search || !cell || !select || !count || !mode) return null;
        const cells = new Map();
        const classes = new Set();
        const keyFor = (actual, predicted) => JSON.stringify([String(actual), String(predicted)]);
        // Regression has no matrix filter. Avoid creating thousands of hidden
        // native options for distinct continuous observed/predicted values.
        if (payload.classification) {
            for (const point of points) {
                classes.add(String(point[6]));
                classes.add(String(point[7]));
                const key = keyFor(point[6], point[7]);
                if (!cells.has(key)) cells.set(key, []);
                cells.get(key).push(point);
            }
        }
        const alive = () => root.isConnected && root.getAttribute("data-inspector-payload") === encoded;
        const text = (name, value) => {
            const element = root.querySelector(`[data-robert="${name}"]`);
            if (element) element.textContent = value;
        };
        const label = point => `${point[1]} · ${point[2]} · ${point[6]} → ${point[7]}`;
        const state = {encoded, payload, selected: "", filter: "", hoverTimer: null, searchTimer: null};

        function show(point, preview = false) {
            if (!alive()) return;
            mode.textContent = point ? (preview ? "Hover preview" : "Selected datapoint") : "No datapoint selected";
            const image = root.querySelector('[data-robert="structure"]');
            const placeholder = root.querySelector('[data-robert="placeholder"]');
            if (!image || !placeholder) return;
            const url = point ? String(point[3] || "") : "";
            if (url.startsWith("/gradio_api/file=") || /^\/checkml-preview\/[a-f0-9]{32}\/[a-f0-9]{64}\.png$/.test(url)) {
                image.alt = `2D structure of ${point[1]}`;
                const loaded = () => {
                    if (!alive() || image.getAttribute('src') !== url || !image.naturalWidth) return;
                    image.hidden = false;
                    placeholder.hidden = true;
                };
                image.onload = loaded;
                image.onerror = () => {
                    if (!alive() || image.getAttribute('src') !== url) return;
                    image.hidden = true;
                    placeholder.hidden = false;
                    placeholder.textContent = 'No molecular structure is available for this point.';
                };
                if (image.getAttribute('src') !== url) {
                    image.hidden = true;
                    placeholder.hidden = false;
                    placeholder.textContent = 'Loading molecular structure…';
                    image.src = url;
                } else if (image.complete) loaded();
            } else {
                image.onload = image.onerror = null;
                image.removeAttribute("src");
                image.alt = "";
                image.hidden = true;
                placeholder.hidden = false;
                placeholder.textContent = point ? "No molecular structure is available for this point."
                    : "Choose a datapoint to view its structure and values.";
            }
            if (!point) {
                text("identifier", "No datapoint selected");
                text("summary", state.filter && !(cells.get(state.filter) || []).length
                    ? "This confusion-matrix cell contains no datapoints."
                    : "Search by name/ID or choose a datapoint above.");
                text("metrics", "");
                text("diagnostics", "");
                return;
            }
            text("identifier", String(point[1]));
            if (payload.classification) {
                text("summary", `Set: ${point[2]} · Observed class: ${point[6]} · Predicted class: ${point[7]}`);
                text("metrics", point[6] === "Missing" || point[7] === "Missing" ? "Class information is missing."
                    : point[6] === point[7] ? "Correct prediction" : "Misclassified");
                text("diagnostics", "");
            } else {
                text("summary", `Set: ${point[2]} · Observed: ${point[6]} · Predicted: ${point[7]}`);
                text("metrics", `Residual: ${point[4]} · Prediction SD: ${point[5]}`);
                text("diagnostics", `Outlier score: ${point[11]} SD · AD group: ${point[12]} · Std. residual: ${point[9]} · Leverage: ${point[10]}`);
            }
        }
        function refreshCells() {
            const options = [new Option("All datapoints", "")];
            for (const [key, cases] of cells) {
                const [actual, predicted] = JSON.parse(key);
                options.push(new Option(`Observed: ${actual} · Predicted: ${predicted} (${cases.length})`, key));
            }
            cell.replaceChildren(...options);
            cell.value = state.filter;
        }
        function refreshChoices() {
            if (!alive()) return;
            const cases = state.filter ? cells.get(state.filter) || [] : points;
            const query = search.value.trim().toLocaleLowerCase();
            const matches = query ? cases.filter(point => label(point).toLocaleLowerCase().includes(query)) : cases;
            const visible = matches.slice(0, optionLimit);
            const selected = byRow.get(state.selected);
            if (selected && matches.includes(selected) && !visible.includes(selected)) {
                visible.splice(optionLimit - 1, 1, selected);
            }
            const options = [new Option(matches.length ? "Choose a datapoint…" : "No matching datapoints", "")];
            for (const point of visible) options.push(new Option(label(point), String(point[0])));
            select.replaceChildren(...options);
            select.value = state.selected;
            select.disabled = !matches.length;
            const message = matches.length > optionLimit
                ? `Showing ${visible.length} of ${matches.length.toLocaleString()} matching datapoints. Search to find other entries.`
                : `${matches.length.toLocaleString()} matching datapoint${matches.length === 1 ? "" : "s"}.`;
            if (count.textContent !== message) count.textContent = message;
        }
        function cancelPreview() {
            clearTimeout(state.hoverTimer);
            show(byRow.get(state.selected));
        }
        function chooseFilter(key, fromPlot = false) {
            if (!alive()) return;
            state.filter = key;
            state.selected = "";
            if (fromPlot) search.value = "";
            clearTimeout(state.searchTimer);
            clearTimeout(state.hoverTimer);
            refreshCells();
            refreshChoices();
            show(null);
        }
        state.preview = point => {
            clearTimeout(state.hoverTimer);
            if (payload.classification) return;
            state.hoverTimer = setTimeout(() => {
                if (alive()) show(byRow.get(String(point[0])), String(point[0]) !== state.selected);
            }, 45);
        };
        state.unhover = cancelPreview;
        state.click = custom => {
            if (!alive()) return;
            clearTimeout(state.hoverTimer);
            if (custom[0] === "classification-cell") {
                if (!payload.classification || !classes.has(String(custom[2])) || !classes.has(String(custom[3]))) return;
                const key = keyFor(custom[2], custom[3]);
                if (!cells.has(key)) cells.set(key, []);
                chooseFilter(key, true);
                return;
            }
            const row = String(custom[0]);
            if (payload.classification || !byRow.has(row)) return;
            state.selected = row;
            search.value = "";
            clearTimeout(state.searchTimer);
            refreshChoices();
            show(byRow.get(row));
        };
        search.addEventListener("input", () => {
            clearTimeout(state.searchTimer);
            clearTimeout(state.hoverTimer);
            state.selected = "";
            show(null);
            state.searchTimer = setTimeout(refreshChoices, 100);
        });
        cell.addEventListener("change", () => chooseFilter(cell.value));
        select.addEventListener("focus", () => {
            // Apply the current search before native keyboard navigation starts.
            clearTimeout(state.searchTimer);
            refreshChoices();
        });
        select.addEventListener("change", () => {
            clearTimeout(state.hoverTimer);
            state.selected = select.value;
            show(byRow.get(state.selected));
        });
        root.addEventListener("focusin", cancelPreview);
        refreshCells();
        refreshChoices();
        show(null);
        controllers.set(root, state);
        return state;
    }

    function current() {
        const root = document.querySelector("#hover-detail-panel .datapoint-inspector");
        return root ? controller(root) : null;
    }
    function owner(custom) {
        if (!Array.isArray(custom)) return null;
        const key = custom[0] === "classification-cell" ? custom[1] : custom[8];
        const target = current();
        return target && target.payload.sourceKey && key === target.payload.sourceKey ? target : null;
    }
    function bind() {
        document.querySelectorAll(".datapoint-inspector").forEach(controller);
        document.querySelectorAll(".interactive-plot .js-plotly-plot").forEach(plot => {
            if (typeof plot.on !== "function" || plots.get(plot) === plot.on) return;
            plots.set(plot, plot.on);
            plot.on("plotly_hover", event => {
                const custom = event?.points?.[0]?.customdata;
                owner(custom)?.preview(custom);
            });
            plot.on("plotly_click", event => {
                const custom = event?.points?.[0]?.customdata;
                owner(custom)?.click(custom);
            });
            plot.on("plotly_unhover", () => current()?.unhover());
        });
    }
    let scheduled = false;
    const observer = new MutationObserver(() => {
        if (scheduled) return;
        scheduled = true;
        requestAnimationFrame(() => { scheduled = false; bind(); });
    });
    observer.observe(document.body, {subtree: true, childList: true});
    bind();
    return [];
}
