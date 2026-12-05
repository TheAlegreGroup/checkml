
(result, currentRequest) => {
    const skip = {__type__: "update"};
    if (!result || result.request !== currentRequest) return [skip, skip];
    return [result.status ?? skip, {__type__: "update", interactive: result.valid === true}];
}
