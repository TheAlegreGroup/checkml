Protocols followed by CheckML
=============================

.. include:: _score_substitutions.rstinc

**Data partitioning.** Before evaluation, CheckML applies a standardized equidistant (stratified for classification) splitting procedure
as implemented in ROBERT. The random seed is fixed, and rows
and columns are sorted so that the results are independent of the order in which data are provided. 80% of
the data are used for cross-validation (CV), while the remaining 20% (or a minimum of four data points)
are reserved as an independent test set.

For regression, the default ``EVEN`` split selects representative observations
from target-quantile bins. Its bin boundaries follow a fixed internal calculation
with explicit rounding and duplicate-boundary rules, rather than pandas' quantile
defaults (to avoid mismatched selections of points across different pandas versions).

For classification, the default ``STRATIFIED`` split samples observations by
class label, approximately preserving the class proportions in both the CV and
test sets. It uses a fixed random seed and supports both binary and multiclass
classification.

**CV protocols.** CheckML uses 10-times repeated 5-fold CV (10x 5-fold CV) as part of its evaluation protocol.
Importantly, alternative CV strategies have been explored in the literature, including
5x 2-fold, 2x 5-fold, and 1x 10-fold CV, among many others. Although alternative CV strategies
may also be valid, we selected 10x 5-fold CV because it is a well-established approach widely
used in the ML community. Benchmarking across low-data regimes also showed that 10x 5-fold CV
remains informative across a broad range of dataset sizes (16–4200 data points,
see the :doc:`benchmark_scores` section).

.. note::
  Although leave-one-out CV (LOOCV) is sometimes used for low-data chemical problems,
  each validation estimate is based on a single observation and the resulting
  estimates can be highly correlated. Thus, 10x 5-fold CV provides a more informative
  validation framework for the intended application of CheckML.

**Random seeds.** The program uses fixed random seeds to ensure repro-ducibility, and alternative choices have little effect in most cases except for a few very small datasets (see the :doc:`benchmark_seeds` section).
For ordinary repeated CV, each repeat uses its index as the fold-shuffling seed:
``0, 1, 2, 3, 4, 5, 6, 7, 8, 9`` for ten repetitions. The five-realization
y-shuffle and X-shuffle controls reuse the first five seeds of this same schedule;
their seeds and measured results are recorded in ``VERIFY/randomization_diagnostics.json``.

Limitations
-----------

Algorithms not available in the scikit-learn library are not 
supported in the current version. CheckML also lacks standardized partitioning 
strategies for grouped data, which are relevant to applications such as regioselectivity 
prediction across competing positions and combinatorial datasets. In these cases, 
standardized evaluations may introduce data leakage and unreliable scores by distributing 
observations from the same group across CV and test sets or within CV folds. Although 
researchers can use user-defined test sets to hold out entire groups, group-aware validation 
strategies, such as scaffold-based CV or LOCO CV, are not yet implemented.
