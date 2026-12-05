
(...selection) => {
    window.__checkmlScopeRevision = (window.__checkmlScopeRevision || 0) + 1;
    const request = String(window.__checkmlScopeRevision);
    // Hide the previous confirmations immediately. Otherwise a user can tick
    // them while this request is pending, then lose the tick to its response.
    const reset = {__type__: "update", value: false};
    return [{request, selection}, request, "", reset, "", reset, "", reset];
}
