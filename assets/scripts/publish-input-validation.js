
(result, currentRequest) => {
    const skip = {__type__: "update"};
    if (!result || result.request !== currentRequest) return [skip, skip];
    if (!document.querySelector("#target-column input:not(:disabled)")) {
        return [skip, {__type__: "update", interactive: false}];
    }
    return [result.status ?? skip, {__type__: "update", interactive: result.valid === true}];
}
