Interpolation
=============

.. include:: _score_substitutions.rstinc

**How reliably the model predicts within the range of data it was trained on.**

The Interpolation score ranges from 0 to 10 and applies to regression and classification.
It combines the following six elements. The flawed-model checks subtract points;
each of the other five elements contributes up to 2 points. The total is floored at zero.

Model vs flawed models
----------------------

VERIFY shows three scored flawed-model tests and three unscored baseline comparisons:

*  y-mean baseline (not scored): Predicts the mean response of the CV dataset for every observation. In classification, it predicts the majority class instead. Its pass/unclear/fail status is retained, but it never contributes a scoring penalty or a flawed-test failure count.
*  y-shuffle test: Refits and evaluates the model after shuffling the measured y values, independently for five fixed seeds. The mean of the five RMSE/MCC results determines the status and one scoring penalty.
*  X-shuffle baseline (not scored): Independently shuffles each descriptor column for five fixed seeds, keeping y unchanged. Each column retains its observed values, but its alignment with y and other columns changes. The mean RMSE/MCC determines the baseline status.
*  onehot test: Calculates the accuracy of the model after replacing descriptors with 0s and 1s. Continuous descriptors are split at their median (values at or above the median become 1; lower values become 0). The test is skipped if any descriptor has exactly two unique values or if all descriptors become constant after binarization.
*  cluster test (regression only): Calculates the accuracy of a trivial baseline that splits the descriptors (X) into two groups with k-means and predicts each point using its own group's average y value. This flags datasets that are really just two separated point clouds, where a model can look deceptively good while only having learned "which group is this point in." This baseline's own prediction (a cluster's mean y) isn't a valid class label, so it doesn't carry over to classification as-is - it's shown as N/A there instead of being scored.

The y-shuffle test checks whether performance survives destruction of the response-descriptor relationship.
The y-mean baseline checks for meaningful improvement over constant predictions; failure alone
does not distinguish overfitting from underfitting or a lack of useful descriptor signal.
The one-hot test identifies models that are insensitive to specific values but instead focus
on the presence of such values (i.e., reaction datasets filled with 0s where compounds are not used).
The cluster test checks whether a coarse split in descriptor space predicts about as well as
the evaluated model. A failed comparison can also reflect an uninformative model or random
targets; it does not by itself establish two response groups or justify classification advice.

Section 1 only subtracts points: each applicable scored test (y-shuffle, onehot, cluster) can incur up to a 2-point penalty, for a total range of -6 to 0 in regression and -4 to 0 in classification. The cluster test is not applicable to classification, and tests marked N/A are skipped. The y-mean/majority, MVL/Logistic and X-shuffle baselines are never included in these penalties or flawed-test failure counts.

**Five-seed controls.** Both randomized controls reuse the first five seeds of the
ordinary ten-repeat CV schedule (``0`` through ``9``): ``0, 1, 2, 3, 4``.
They are taken from the shared CV schedule rather than maintained as a separate seed list.
Every realization refits the same model specification using the configured repeated CV
(normally 10x 5-fold). Only the development/CV pool is randomized; held-out test sets remain
untouched. Estimator parameters and CV repeat seeds stay fixed; classification folds are
stratified on the labels used in that realization. Each realization produces one pooled
out-of-fold RMSE or signed MCC. CheckML averages these five metrics, rather than averaging
predictions across randomizations. Error bars show the **sample SD** (denominator 5-1),
not the standard error or a confidence interval. A failed fit or nonfinite metric stops
the control rather than silently omitting a realization.

Five realizations describe sensitivity to randomization; they are not a formal significance
test. Both controls use the submitted descriptor set and cannot undo feature selection
performed on the full dataset before submission. A passing control does not rule out that
type of data leakage. Keep feature selection inside training folds when evaluating a full
model-development procedure.

For each applicable test, ROBERT converts the relative degradation from the original CV result
into a penalty. Degradation means an increase in RMSE for regression, or a decrease in MCC for
classification. The penalty is capped at -2 and reaches zero at 45% degradation:

============== ======================================================================
Penalty        Relative degradation from the original CV result
============== ======================================================================
-2             ≤ 15%
0 to -2        15% < degradation < 45% (linear interpolation; -1 at 30%)
0              ≥ 45%
============== ======================================================================

The penalties are summed across applicable tests. Tests marked N/A are skipped.

**Zero-MCC rule for classification:** when the original CV MCC is exactly zero,
each applicable flawed-model test receives **-2 points, regardless of the test result**.
The baseline metric and test status are still reported, but the scoring penalty is fixed.
This gives -4 when y-shuffle and onehot both apply, or -2 when onehot is N/A;
the cluster test remains N/A for classification. This rule treats zero CV MCC as
insufficient evidence of predictive skill, rather than trying to divide by zero
to calculate relative degradation. It is an intentional change from published ROBERT 2.2.3.

For other metrics with a zero original CV score, the test status is still reported
but no relative penalty can be calculated.

**Unscored baseline comparisons.** The y-mean baseline is retained for interpretation, rather than
given a second penalty for poor predictive accuracy already captured by RMSE and Q\ :sup:`2`.
Its diagnostic fails when its error is at most 15% above the model error, is unclear above 15%
through 30%, and passes above 30%. For the majority-class baseline (MCC = 0), positive model MCC
passes; zero or negative model MCC fails. A failed comparison produces the severe warning
**No meaningful improvement over the constant baseline**, independently of the flawed-model score.

The **MVL baseline** uses LinearRegression for regression; the **Logistic baseline** uses
LogisticRegression for classification. Both are evaluated with the same descriptors, CV folds
and seed as the model. They assess whether the selected model offers an advantage over a
simple linear alternative. A 15% metric tolerance distinguishes better, similar and worse
performance. Similar or better linear-baseline performance can produce the existing
model-complexity warning, but never a scoring penalty. When the evaluated estimator is the
linear baseline itself, the comparison status is N/A and its measured bar remains visible.

The **X-shuffle baseline** is diagnostic because its purpose overlaps with y-shuffling.
It adds no extra penalty. For regression it fails when the five-run mean RMSE is at most
15% above the original CV RMSE, is unclear above 15% through 30%, and passes above 30%.
For classification it fails when mean MCC is at least ``CV MCC - 0.15 * abs(CV MCC)``,
is unclear down to ``CV MCC - 0.30 * abs(CV MCC)``, and passes below that value.
A failure produces the severe warning **No meaningful improvement over the X-shuffle
baseline (Section B.1)** in the PDF and public results/server warning lists.
Competitive randomized descriptors can reflect chance, weak signal or evaluation problems;
this comparison alone does not establish data leakage.

In the updated graphs, y-shuffle, onehot and cluster appear to the left of the dotted divider.
The constant, X-shuffle and linear baselines appear in that order on the right,
under **Baselines (not scored)**. The two shared threshold lines extend through
X-shuffle and stop before the linear baseline.
Y-shuffle and X-shuffle appear as a colored mean circle with symmetric **+/-1 SD** bars:
blue for pass, yellow for unclear and red for fail, with black circle outlines and grey SD bars.
The concise **Mean +/- SD (5 seeds)**
key sits to the right of the two existing keys in the same legend box.
Percentages above scored tests show the metric change relative to the original CV result;
the gray band at the linear baseline shows the model metric plus/minus the 15% tolerance:

.. figure:: images/reg_verify.jpg
   :width: 400
   :align: center


.. figure:: images/clas_verify.jpg
   :width: 400
   :align: center


|br|

CV predictions
--------------

This element evaluates predictions made during cross-validation. The independent
test predictions use the same scoring metrics and thresholds, as described below.

For regression, each section starts from a scaled RMSE score (0 to 2 points) and adds a penalty
(0 to -2) based on R\ :sup:`2`; the result is floored at zero. Classification uses MCC on the same
0-2 scale.

The **scaled RMSE** is the RMSE as a percentage of the y range of the whole dataset (CV and test
points), ``100 * RMSE / (max(y) - min(y))``, so it doesn't depend on the units of y. The same
scaling is used in every section of the score that uses a scaled RMSE.

**Which R**\ :sup:`2` **does ROBERT use?** The coefficient of determination of the predictions
(scikit-learn's ``r2_score``):

.. math::

   R^2 = 1 - \frac{\sum_i (y_i - \hat{y}_i)^2}{\sum_i (y_i - \bar{y})^2}

In words, it compares the error of the model's predictions (numerator) with the error of simply
predicting the mean value of y for every point (denominator):

* R\ :sup:`2` = 1: perfect predictions (all points on the y = x line).
* R\ :sup:`2` = 0: the model is no better than predicting the mean.
* R\ :sup:`2` < 0: the model is worse than predicting the mean.

This is **not** the squared Pearson correlation (r\ :sup:`2`) between measured and predicted
values, which only checks whether the points lie on *some* straight line, not on the y = x line.
For example, a model whose predictions are always exactly twice the real values has
r\ :sup:`2` = 1, although every prediction is wrong; its R\ :sup:`2` is low, as it should be.
ROBERT follows `Alexander, Tropsha and Winkler <https://doi.org/10.1021/acs.jcim.5b00206>`__
(*J. Chem. Inf. Model.* 2015, 55, 1316): *"the value of R*\ :sup:`2` *should be calculated for the
test data using Equation 1, not from a regression of observed on predicted values"*.

**Q**\ :sup:`2` **and R**\ :sup:`2`: **same formula, different predictions.** In QSAR/QSPR
modeling, the R\ :sup:`2` calculated on cross-validated predictions is called Q\ :sup:`2`. ROBERT
keeps this convention, so the only difference between the two is the set of predictions used:

**CV predictions:** Q\ :sup:`2` uses out-of-fold predictions from the 10x 5-fold CV.
Each point is predicted by models that did not see it during training. Predictions
are pooled over the 10 repetitions; this equals the average Q\ :sup:`2` of the repetitions.

**Test predictions:** R\ :sup:`2` uses predictions of the independent test set,
with the mean of the test values as :math:`\bar{y}`.

The test R\ :sup:`2` is usually lower than the CV Q\ :sup:`2` for a similar prediction error:
in low-data sets the test set has only 4-9 points and the even split keeps the most extreme
y values in training, so the denominator (the spread of the test values) is small. The scaled RMSE
(Section 3) and the CV vs test comparison (Section 5) put this value in context.

Both sections use the same penalty thresholds (table below). Alexander *et al.* consider a test
R\ :sup:`2` > 0.6 as good (here, a 1-point penalty), and values ≥ 0.8 correspond to the scaled RMSE
that already gets full points (around 10% of the y range).

============ ================================================================
Score        Scaled RMSE (regression)
============ ================================================================
2            <= 10%
0 to 2       10% < scaled RMSE < 30% (linear interpolation; 1 at 20%)
0            >= 30%
============ ================================================================

============ ================================================================
Penalty       Q\ :sup:`2` (Section 2) or R\ :sup:`2` (Section 3), regression
============ ================================================================
0             >= 0.8
0 to -2       0.4 < value < 0.8 (linear interpolation; -1 at 0.6)
-2            <= 0.4
============ ================================================================

============ ================================================================
Score        MCC (classification)
============ ================================================================
0            <= 0
0 to 2       0 < MCC < 0.6 (linear interpolation; 1 at 0.3)
2            >= 0.6
============ ================================================================

|br|

Test predictions
----------------

This element evaluates predictions of the independent held-out test set. Regression
uses scaled RMSE and test R\ :sup:`2`; classification uses MCC. It contributes
0 to 2 points using the same thresholds and zero floor as `CV predictions`_.

The test R\ :sup:`2` denominator uses the mean and spread of the **test values**,
rather than the CV values. A small or narrow test set can therefore have a lower
R\ :sup:`2` despite a similar prediction error. Review the scaled RMSE and
`CV vs. test gap`_ alongside this component.

Train vs validation gap
-----------------------

In regression, this element compares out-of-fold validation RMSE with in-fold
training RMSE, averaged across CV folds and repeats. In classification, it
compares training MCC with out-of-fold CV MCC. It contributes 0 to 2 points.

For regression, each comparison uses its ratio on the same 0-2 scale:

The train/validation ratio is calculated from unrounded errors. Errors below
``sqrt(machine epsilon) * response range`` are treated as numerical zero for
this comparison. When both errors are negligible, they do not establish a gap.
When training error is approximately zero and CV error remains substantial,
the ratio is displayed as **N/A** with a short explanation. The gap retains
its **0/2** score and severe overfitting warning, and the Interpolation total
remains calculable. This display change does not make an observed poor result
an unavailable assessment.

============== ======================================================================
Score          RMSE comparison ratio
============== ======================================================================
2              <= 1.25
0 to 2         1.25 < ratio < 1.75 (linear interpolation; 1 at 1.5)
0              >= 1.75
============== ======================================================================

For classification, both sections use the MCC difference (ΔMCC):

============ ============================================================
Score        MCC difference (ΔMCC)
============ ============================================================
2            <= 0.15
0 to 2       0.15 < ΔMCC < 0.45 (linear interpolation; 1 at 0.30)
0            >= 0.45
============ ============================================================

.. _cv-vs-test-consistency:

CV vs. test gap
---------------

In regression, this element compares test-set scaled RMSE with CV scaled RMSE.
In classification, it compares test MCC with CV MCC. It contributes 0 to 2 points
using the same comparison thresholds as `Train vs validation gap`_: full points
at an RMSE ratio up to 1.25 or an MCC difference up to 0.15, zero at a ratio
of at least 1.75 or a difference of at least 0.45, and linear interpolation between.

For regression, the ratio is test scaled RMSE divided by CV scaled RMSE.
A smaller test scaled RMSE is not penalized: this component detects higher test
error rather than requiring symmetric agreement between CV and test performance.
Classification uses the absolute MCC difference.

Prediction stability
--------------------

**Regression**

The model's uncertainty is estimated from the 10 repetitions of the 10x 5-fold CV, combining three facets
of stability into one averaged score, shown to one decimal place:

*  **(a) Test-set stability:** SD of the repeated-CV predictions on the test set, ×4 to approximate a 95% CI, as a percentage of the y range.
*  **(b) Train/validation stability:** the same SD-based check, computed instead on the out-of-fold train+validation predictions.
*  **(c) RMSE stability:** the coefficient of variation (SD / mean) of the aggregate RMSE across the 10 CV repeats.

For facets (a) and (b), the score decreases linearly from 2 at 25% y-range coverage to 0 at 75%:

============ ======================================================================
Score        4*SD as a percentage of the y range
============ ======================================================================
2            ≤ 25%
0 to 2       25% < coverage < 75% (linear interpolation; 1 at 50%)
0            ≥ 75%
============ ======================================================================

For facet (c), the score decreases linearly from 2 at 15% RMSE coefficient of variation to 0 at 35%:

============ ======================================================================
Score        RMSE coefficient of variation
============ ======================================================================
2            ≤ 15%
0 to 2       15% < CV < 35% (linear interpolation; 1 at 25%)
0            ≥ 35%
============ ======================================================================

The final score starts with the average of (a), (b) and (c), rounded to one decimal place. It then
checks that the model performs homogeneously across the y range, splitting the out-of-fold CV
predictions into the lowest and highest halves of y, and applies the more severe of two penalties:

*  **Symmetric RMSE ratio:** is the error similar in both halves? For the low/high RMSE ratio
   ``r``, the factor is ``max(r, 1/r)``; an undefined or zero ratio receives the maximum penalty.
*  **Spearman rank inside each half:** does the model still rank the points inside each half, or are
   its predictions flat (or in the wrong order) there? It uses the Spearman rank correlation between
   observed and predicted values (each point's prediction averaged over the CV repeats), and the
   worse half sets the penalty.

============== ======================================================================
Penalty        Symmetric RMSE ratio factor
============== ======================================================================
0              ≤ 1.25
0 to -2        1.25 < factor < 1.75 (linear interpolation; -1 at 1.5)
-2             ≥ 1.75
============== ======================================================================

============== ======================================================================
Penalty        Spearman rank in the worse 50% half of y
============== ======================================================================
0              ≥ 0.3
0 to -2        -0.2 < Spearman < 0.3 (linear interpolation; -1 at 0.05)
-2             ≤ -0.2
============== ======================================================================

The Spearman check catches models whose overall error looks acceptable but that cannot tell
compounds apart in part of the range, for example a model that predicts almost the same value for
every compound in the lower half of y while the observed values there span several units. In that
case the model is not useful to select or rank compounds in that zone, whether the cause is the model
or descriptors without information in that region. The thresholds are moderate on purpose: in
low-data sets each half has only ~8-25 points, so Spearman values between 0 and 0.3 cannot be told
apart from noise. R\ :sup:`2` is not used here: inside a half the y range is narrow, so R\ :sup:`2`
mostly reflects how spread that half's values are rather than the model. The final stability
score is clamped to 0-2 points.

.. figure:: images/stability_real.jpg
   :width: 560
   :align: center


*Real (a) test-set and (b) train/validation SD plots from an actual ROBERT report — facet (c),*
*RMSE coefficient of variation, is a single number and isn't plotted.*

The examples below illustrate how facet (a), the test-set stability check, is measured
(see the table above for the corresponding scores):

.. figure:: images/sd_explain.jpg
   :width: 400
   :align: center


.. figure:: images/sd_examples.jpg
   :width: 400
   :align: center


**Classification**

The same three facets, adapted for a discrete label instead of a continuous one — computed from the same
repeated-CV predictions, using the majority-voted class already reported in Sections 2 and 3:

*  **(a) Test-set stability:** disagreement rate between individual CV repeats and the majority-voted class, on the test set.
*  **(b) Train/validation stability:** the same disagreement-rate check, computed on the out-of-fold train+validation predictions.
*  **(c) MCC stability:** the coefficient of variation of the MCC computed separately for each of the 10 CV repeats.

Each classification facet decreases linearly from 2 at 15% disagreement or coefficient of variation
to 0 at 35%:

============ ===================================================================
Score        Disagreement or MCC coefficient of variation
============ ===================================================================
2            ≤ 15%
0 to 2       15% < value < 35% (linear interpolation; 1 at 25%)
0            ≥ 35%
============ ===================================================================

The final score is the average of (a), (b) and (c), rounded to one decimal place. All three facets
use percentages, so they share the same scale.

|br|
