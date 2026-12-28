"""Canonical documentation destinations shared by PDF renderers."""

# Direct links to the scoring pages and their individual evaluation elements.
SCORE_DOCS_URL = 'https://checkml.readthedocs.io/en/latest/CheckML/calibration.html'
SCORE_DOCS_PAGES = {
    'warnings': 'warnings.html',
    'cv_test_split': 'cv_test_split.html',
    'calculation': 'calibration.html',
    'interpolation': 'interpolation.html',
    'flawed': 'interpolation.html#model-vs-flawed-models',
    'cv': 'interpolation.html#cv-predictions',
    'test': 'interpolation.html#test-predictions',
    'train_val_gap': 'interpolation.html#train-vs-validation-gap',
    'cv_vs_test': 'interpolation.html#cv-vs-test-consistency',
    'stability': 'interpolation.html#prediction-stability',
    'boundary': 'boundary_robustness.html',
    'sorted_cv': 'boundary_robustness.html#sorted-cv-rmse',
    'spearman': 'boundary_robustness.html#spearman-rank',
    'degradation': 'boundary_robustness.html#degradation-ratio',
    'applicability': 'boundary_robustness.html#applicability-domain-leverage',
}


def score_docs_url(section=None):
    """Link directly to the guide for one report component."""
    return 'https://checkml.readthedocs.io/en/latest/CheckML/' + SCORE_DOCS_PAGES[section] if section else SCORE_DOCS_URL
