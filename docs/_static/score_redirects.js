// Preserve documentation links in previously generated CheckML reports.
(() => {
  if (!/\/CheckML\/score\.html$/.test(window.location.pathname)) return;
  const targets = {
    "overview-and-considerations": "overview.html",
    "protocols-followed-by-checkml": "protocols.html",
    "model-evaluation-with-user-defined-data-partitions": "user_partitions.html",
    "list-of-warnings": "warnings.html",
    "cv-test-split-diagnostic": "cv_test_split.html",
    "how-is-the-score-calculated": "calibration.html",
    "checkml-calibration": "calibration.html",
    "interpolation-0-to-10": "interpolation.html",
    "1-model-vs-flawed-models": "interpolation.html#model-vs-flawed-models",
    "2-3-cv-and-test-predictions": "interpolation.html#cv-predictions",
    "4-5-train-validation-and-cv-test-comparisons": "interpolation.html#train-vs-validation-gap",
    "6-prediction-stability": "interpolation.html#prediction-stability",
    "boundary-robustness-0-to-10-for-regression-only": "boundary_robustness.html",
    "1a-and-2a-sorted-cv-rmse": "boundary_robustness.html#sorted-cv-rmse",
    "1b-and-2b-spearman-rank": "boundary_robustness.html#spearman-rank",
    "1c-and-2c-degradation-ratio": "boundary_robustness.html#degradation-ratio",
    "3-applicability-domain-leverage": "boundary_robustness.html#applicability-domain-leverage"
};
  const anchor = window.location.hash.slice(1).toLowerCase();
  const target = new URL(targets[anchor] || "overview.html", window.location.href);
  target.search = window.location.search;
  window.location.replace(target.href);
})();
