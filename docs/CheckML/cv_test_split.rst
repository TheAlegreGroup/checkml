CV-test split diagnostic
========================

.. include:: _score_substitutions.rstinc

For a user-defined test set supplied through the ``Set`` column, the first-page
diagnostic is marked **Not applicable**. Its message and assessment table are
replaced by a short explanation, because the partition was supplied by the user
rather than selected automatically by CheckML. The model's CV and test metrics
and scores remain available. Custom CV repetitions, folds, or evaluation seeds
alone do not suppress this diagnostic.

.. note::
  A potential concern during development of the scoring system was whether reserving
  20% of the data as an independent test set, in addition to the CV set,
  could adversely affect model performance. See below.

For each regression or classification model, PREDICT also uses 10x 5-fold
CV on the full internal dataset (the 80% CV pool plus the 20% test pool). For regression, the
report's **CV-Test Split Diagnostic** box compares this full-data baseline with
CV RMSEs from the four CV pools used in CheckML: the interpolation CV pool,
the bottom 80% remaining after holding out high-y points, the top 80% remaining after holding out
low-y points, and the 80% remaining after holding out high-leverage points. For classification,
only the interpolation CV pool is compared, using the MCC instead of the RMSE.

Classification's GENERATE objective is separate: it combines ordinary CV
and an automatic high-leverage holdout within the training+validation pool,
with equal weights when leverage validation is available. The objective
never includes the independent internal test rows, a CV-consistency term,
or a consistency tie-breaker. This change does not add a classification
Boundary robustness score. See `ROBERT model generation <https://robert.readthedocs.io/en/latest/Modules/generate.html>`_ for the exact
procedure, small-data fallback and saved partition metadata.

Each absolute percentage difference is
``abs((CV RMSE / full-data CV RMSE) - 1) * 100`` (or the same with MCC). Differences up to 15% show **Pass** (small
differences between CV and full-data CV), above 15% through 30% show **Unclear**, and above
30% show **Warning**. These indicators do not change the CheckML scores, but indicate whether
the four different sub-scores can be reliably used for analyzing the model.

The table describes **Pass** as **Reliable**, **Unclear** as **Semi-reliable**,
and **Warning** as **Unreliable**. Unclear and Warning indicate increasing
sensitivity to the held-out partition. Additional validation splits, overfitting
analysis, y-shuffling, checks of split dependence or external validation may help
clarify the affected aspect of model behavior. These labels describe reliability
of the sub-score for this partition rather than giving an instruction to use or
discard a model.

The PREDICT DAT file contains all the metrics used to perform the different diagnostics.

|br|
