
() => {
  const root = document.querySelector(".setup-row");
  if (!root || window.__checkmlStepAccess) return;
  window.__checkmlStepAccess = true;
  const checked = (id) => Boolean(document.querySelector(`#${id} input`)?.checked);
  const setAttribute = (node, name, value) => {
    if (value === null) {
      if (node.hasAttribute(name)) node.removeAttribute(name);
    } else if (node.getAttribute(name) !== value) node.setAttribute(name, value);
  };
  const setLocked = (card, locked, label, message) => {
    if (!card) return;
    const messageId = `${card.id}-lock-message`;
    const notice = document.getElementById(messageId);
    if (notice && notice.textContent !== message) notice.textContent = message;
    if (card.classList.contains("step-locked") !== locked) card.classList.toggle("step-locked", locked);
    setAttribute(card, "role", "group");
    setAttribute(card, "aria-label", label);
    setAttribute(card, "aria-disabled", locked ? "true" : null);
    setAttribute(card, "aria-describedby", locked ? messageId : null);
    setAttribute(card, "tabindex", locked ? "0" : null);
    setAttribute(card, "title", locked ? message : null);
    // Keep the explanation reachable while excluding blocked controls from
    // both pointer and keyboard interaction. Gradio still owns their values.
    for (const child of card.children) {
      if (!child.matches(".section-title, .step-lock-guidance") && child.inert !== locked) child.inert = locked;
    }
  };
  const refresh = () => {
    const target = document.querySelector("#target-column input");
    const setupLocked = !target || target.disabled || target.getAttribute("aria-disabled") === "true";
    setLocked(document.getElementById("evaluation-setup"), setupLocked, "2 · Evaluation setup",
      "Upload a valid CSV in step 1 · Dataset to unlock evaluation setup.");
    const hasScope = Boolean(document.querySelector(".descriptor-scope-needed") && document.querySelector(".datapoint-scope-needed"));
    const missing = [];
    if (!checked("descriptor-scope-confirmation")) missing.push("the final model descriptors");
    if (!checked("datapoint-scope-confirmation")) missing.push("the complete dataset");
    if (document.querySelector("#problem-type-warning .problem-type-needed") && !checked("problem-type-confirmation")) {
      missing.push("the selected problem type");
    }
    let message = "";
    if (setupLocked) {
      message = "Upload a valid CSV in step 1 · Dataset, then tick the required confirmation boxes under Dataset checks.";
    } else if (!hasScope) {
      message = "Complete the input checks in step 1 · Dataset. Fix any reported issues, reviewing the column selections and problem type in step 2 if needed, then tick the required confirmation boxes.";
    } else if (missing.length) {
      const items = missing.length === 1 ? missing[0] : `${missing.slice(0, -1).join(", ")} and ${missing.at(-1)}`;
      message = `In step 1 · Dataset checks, tick the confirmation ${missing.length === 1 ? "box" : "boxes"} for ${items} to unlock model configuration.`;
    }
    setLocked(document.getElementById("model-configuration"), setupLocked || !hasScope || missing.length > 0,
      "3 · Model configuration", message);
  };
  root.addEventListener("change", (event) => {
    if (event.target.closest("#problem-type-confirmation, #descriptor-scope-confirmation, #datapoint-scope-confirmation")) {
      refresh();
    }
  });
  const watched = "#target-column, #problem-type-warning, #problem-type-confirmation, #descriptor-scope-warning, #descriptor-scope-confirmation, #datapoint-scope-warning, #datapoint-scope-confirmation";
  let pending = false;
  new MutationObserver((records) => {
    const relevant = records.some((record) => record.target.closest?.(watched)
      || [...record.addedNodes, ...record.removedNodes].some((node) => node.matches?.(watched) || node.querySelector?.(watched)));
    if (!relevant || pending) return;
    pending = true;
    requestAnimationFrame(() => { pending = false; refresh(); });
  }).observe(root, {childList: true, subtree: true, attributes: true,
    attributeFilter: ["disabled", "aria-disabled", "checked", "class", "hidden"]});
  refresh();
}
