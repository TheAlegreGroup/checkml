
(result, currentRequest) => {
    if (!result || result.request !== currentRequest) return Array(6).fill({__type__: "update"});
    return result.controls;
}
