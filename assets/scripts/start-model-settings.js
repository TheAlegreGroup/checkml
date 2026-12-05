
(version, problem, source, model, table, appliedKey) => {
    const skip = {__type__: "update"};
    const picker = source === "Pick a scikit-learn model";
    const csv = source === "From a hyperparameters CSV (param,value)";
    const saved = source === "From a saved model file (joblib/pickle)";
    window.__checkmlModelRevision = (window.__checkmlModelRevision || 0) + 1;
    const request = String(window.__checkmlModelRevision);
    const snapshot = {request, version, problem, source, model, table, appliedKey};
    // Clear the schema marker before validation can accept a previous version's
    // table, even when both sklearn versions happen to share the same defaults.
    return [snapshot, request, picker || csv ? "Loading model settings for CheckML " + version + "…" : "",
        {__type__: "update", visible: picker ? true : "hidden", interactive: false},
        {__type__: "update", visible: "hidden"},
        {__type__: "update", visible: csv ? true : "hidden"},
        {__type__: "update", visible: saved ? true : "hidden"},
        "", {__type__: "update", interactive: false}];
}
