
(result, currentRequest) => {
    const skip = {__type__: "update"};
    if (!result || result.request !== currentRequest) return [skip, skip, skip, skip];
    if (result.inactive) return ["", skip, skip, result.key || ""];
    const picker = result.picker === true;
    const ready = !result.error && result.key;
    const rows = result.rows || [];
    return [result.message || "",
        {__type__: "update", choices: (result.names || []).map(name => [name, name]),
            value: result.model ?? null, interactive: Boolean(ready), visible: picker ? true : "hidden"},
        {__type__: "update", value: {headers: ["Parameter", "Your value (optional)", "Default if blank"], data: rows, metadata: null},
            row_count: [rows.length, "fixed"], column_count: [3, "fixed"], static_columns: [0, 2],
            visible: picker && ready ? true : "hidden"}, result.key || ""];
}
