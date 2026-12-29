Protocols followed by CheckML
=============================

.. include:: _score_substitutions.rstinc

Before evaluation, CheckML applies a standardized equidistant (stratified for classification) splitting procedure
as implemented in ROBERT. The random seed is fixed, and rows
and columns are sorted so that the results are independent of the order in which data are provided. 80% of
the data are used for cross-validation (CV), while the remaining 20% (or a minimum of four data points)
are reserved as an independent test set.

For regression, the default ``EVEN`` split selects representative observations
from target-quantile bins. Its bin boundaries follow a fixed internal calculation
with explicit rounding and duplicate-boundary rules, rather than pandas' quantile
defaults. Frozen row-selection tests guard the existing selections. The rules for
extreme values, tied targets and seeded filling remain unchanged.

CheckML uses 10-times repeated 5-fold CV (10x 5-fold CV) as part of its evaluation protocol.
Importantly, alternative CV strategies have been explored in the literature, including
5x 2-fold, 2x 5-fold, and 1x 10-fold CV, among many others. Although alternative CV strategies
may also be valid, we selected 10x 5-fold CV because it is a well-established approach widely
used in the ML community. CheckML explicitly sets 10 repetitions and 5 folds
rather than relying on scikit-learn defaults. Benchmarking across low-data regimes also showed that 10x 5-fold CV
remains informative across a broad range of dataset sizes (16–4200 data points,
see the CheckML publication).

For ordinary repeated CV, each repeat uses its index as the fold-shuffling seed:
``0, 1, 2, 3, 4, 5, 6, 7, 8, 9`` for ten repetitions. The five-realization
y-shuffle and X-shuffle controls reuse the first five seeds of this same schedule;
their seeds and measured results are recorded in ``VERIFY/randomization_diagnostics.json``.

.. note::
  Although leave-one-out CV (LOOCV) is sometimes used for low-data chemical problems,
  each validation estimate is based on a single observation and the resulting
  estimates can be highly correlated. Thus, 10x 5-fold CV provides a more informative
  validation framework for the intended application of CheckML.
