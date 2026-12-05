
(...selection) => {
    const skip = {__type__: "update"};
    const signature = JSON.stringify(selection);
    if (window.__checkmlValidationSelection === signature) return [skip, skip, skip, skip];
    window.__checkmlValidationSelection = signature;
    const [csv, target, names, smiles, type, source, typeConfirmed,
        descriptorsConfirmed, entriesConfirmed, paramsFile, estimator, parameters, version, catalogKey] = selection;
    const snapshot = [target, names, smiles, type, source, typeConfirmed,
        descriptorsConfirmed, entriesConfirmed, estimator, parameters, version, catalogKey];
    window.__checkmlValidationRevision = (window.__checkmlValidationRevision || 0) + 1;
    const request = String(window.__checkmlValidationRevision);
    const checking = '<div class="input-status-panel info" role="status">'
        + '<div class="input-status-title">Checking current inputs...</div>'
        + '<p>Evaluation is disabled while the dataset and model settings are checked.</p></div>';
    // The upload inspector owns rejection/loading text until it enables the
    // column controls. A partial selection must not erase that explanation.
    const loaded = document.querySelector("#target-column input:not(:disabled)");
    return [snapshot, request, csv && loaded ? checking : skip, {__type__: "update", interactive: false}];
}
