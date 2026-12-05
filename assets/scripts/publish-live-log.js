
(result) => {
    const skip = {__type__: "update"};
    if (!result || result.request !== String(window.__checkmlLogRevision || 0)) return [skip, skip, skip];
    return [result.console ?? skip, result.progress ?? skip, {__type__: "update", active: result.active === true}];
}
