Boundary robustness
===================

.. include:: _score_substitutions.rstinc

**How well the model holds up at the edges of y ranges and on the most descriptor-wise unusual points (related to extrapolation).**

Not defined for classification: none of the sub-metrics below have a well-defined discrete-label
equivalent yet, so classification reports show only the Interpolation score.

For regression, ROBERT sorts the dataset by its target value and runs **two independent 80/20 splits**
of it — not one three-way split. The "Low" split holds out the bottom 20% of points as its test fold and
trains on the remaining top 80%; the "High" split holds out the top 20% and trains on the remaining
bottom 80%. Each split is evaluated with its own 10x 5-fold CV over its own 80% training portion, so
a point in the top 80% of one split can be in the held-out 20% of the other. The six scored components
in items 1 and 2 come from these two extreme folds; item 3 uses a different, X-descriptor space definition of
"boundary" instead.

The High boundary (item 1) and Low boundary (item 2) each contribute up to 4 points; applicability domain
(item 3) contributes up to 2. Their sum remains the 0-10 Boundary robustness score.

.. figure:: images/sorted_low_high_diagram.svg
   :width: 560
   :align: center


*Not statistical outliers — simply the most extreme 20% of real values in the dataset. Items 1 and 2*
*each contain three Low/High components: (a) sorted CV, (b) Spearman rank, and (c) degradation ratio; item 3*
*breaks the y-space pattern on purpose (see* `Applicability domain (leverage)`_ *below).*

Sorted CV RMSE
--------------

These scores use the held-out low-y or high-y 20% test-set RMSE. The separate
CV RMSE on the remaining 80% is used only in the **CV-Test Split Diagnostic** box.

The scaled RMSE score decreases linearly from 2 at 10% to 0 at 30%:

============== ======================================================================
Score          Scaled RMSE (Low or High fold)
============== ======================================================================
2              ≤ 10%
0 to 2         10% < scaled RMSE < 30% (linear interpolation; 1 at 20%)
0              ≥ 30%
============== ======================================================================

Each of these two items also carries a **crossing-rate penalty**, based on the fraction of Low/High
predictions that actually extrapolate past the training range instead of being clipped back into it
(a model that never truly leaves the training range at the boundary is not really being tested there):

============== =================================================================
Penalty        Crossing rate (Low or High fold)
============== =================================================================
-2             ≤ 20%
0 to -2        20% < crossing rate < 80% (linear interpolation; -1 at 50%)
0              ≥ 80%
============== =================================================================

.. figure:: images/crossing_rate_diagram.svg
   :width: 560
   :align: center


*Same four extreme points, two different model behaviors. "Crossing" is the fraction of Low/High*
*predictions that actually land beyond the training range rather than clipping to it — logged in the*
*PDF as* ``Beyond training range (Low/High)``. *Tree-based models (RF, GB) tend to score poorly here: a*
*decision tree's prediction is always the average of some training leaf, so it structurally cannot*
*predict a value outside the range it was trained on.*

The RMSE score and the crossing penalty are combined and floored at 0, so this item can never go negative.

.. figure:: images/boundary_low_high_real.jpg
   :width: 560
   :align: center


*Real Low/High fold scatter plots from an actual ROBERT report — this is what Section B of the*
*PDF actually shows for components 1a and 2a.*

Spearman rank
-------------

Spearman rank correlation between measured and predicted y values, computed separately within each
extreme fold, to check that the model still ranks points correctly even where it can't hit them exactly.
A model can be systematically biased at the edges (consistently predicting a bit high or low) and still
be useful if it correctly tells you which of two extreme points is more extreme than the other — getting
the order wrong is a worse sign than getting the scale wrong.

.. figure:: images/spearman_rank_diagram.svg
   :width: 560
   :align: center


*Parallel lines mean the model's predicted order matches the true order; crossings mean it doesn't.*

============== =======================================================
Score          Spearman (Low or High fold)
============== =======================================================
1              ≥ 0.5
0 to 1         0.2 < Spearman < 0.5 (linear interpolation; 0.5 at 0.35)
0              ≤ 0.2
============== =======================================================

Each fold's Spearman score is reduced by a penalty for compressed predictions. ROBERT calculates
both the predicted/measured standard-deviation ratio and predicted/measured y-range ratio, then
uses the more severe penalty for that fold. For either ratio ``r``, the penalty is
``clamp((r - 0.5) / 0.3, -1, 0)``:

============== ==============================================================
Penalty        More severe of the SD and range ratios
============== ==============================================================
0              Both ratios ≥ 0.5
0 to -1        Lower ratio is between 0.2 and 0.5 (linear interpolation; -0.5 at ratio 0.35)
-1             Either ratio ≤ 0.2
============== ==============================================================

The penalty is added to the Spearman score for each fold, then that adjusted score is clamped to
0-1. The High and Low fold scores are shown separately as items 1b and 2b.

Degradation ratio
-----------------

Compares each extreme fold's scaled RMSE against the RMSE of the *remaining* 80% of the data, so a
model can't hide a badly-degraded boundary behind a fine-looking interior.

.. figure:: images/degradation_ratio_diagram.svg
   :width: 420
   :align: center


*Reported in the PDF as e.g.* ``Degradation vs 80% RMSE (High) = 1.65x`` *(item 1c) and*
``Degradation vs 80% RMSE (Low) = 1.61x`` *(item 2c) — both sides are scored independently, so one*
*badly-degraded side can't hide behind a fine one.*

Each fold receives up to 1 point: its score is 1 at ratios up to 1.5x, then decreases linearly to
0 at 1.75x.

============== ======================================================
Score          RMSE vs remaining 80% (Low or High fold)
============== ======================================================
1              ≤ 1.5x
0 to 1         1.5x < ratio < 1.75x (linear interpolation; 0.5 at 1.625x)
0              ≥ 1.75x
============== ======================================================

Applicability domain (leverage)
-------------------------------

Unlike items 1-2, this metric measures robustness in **X-descriptor space** rather than y-space: ROBERT
trains on the 80% "typical" points and tests on the 20% highest-leverage points, using the classical QSAR
statistical leverage (derived from the hat matrix, :math:`h_i = x_i^T (X_{ref}^T X_{ref})^{+} x_i`)
to identify which points are the most structurally/descriptor-wise extreme — the same quantity plotted on
a Williams plot, with the usual warning threshold :math:`h^* = 3(p+1)/n`.

Here :math:`+` denotes the Moore-Penrose pseudoinverse. Leverage is computed directly
from the singular value decomposition (SVD) of the standardized descriptor reference
matrix, without forming :math:`X_{ref}^T X_{ref}`. For full column rank this equals
the classical inverse formula; rank-deficient matrices use its generalized form,
with singular values retained above :math:`\epsilon\,\max(n_{ref},p)\,s_{max}`
(double-precision machine epsilon). This stabilizes classical leverage without
introducing a ridge penalty.

A first pass uses the complete internal database to select a provisional typical
80%; a second pass ranks all internal observations against that provisional
reference and selects the final high-leverage holdout. The displayed leverages use
this provisional reference, not a further recomputation against the final fitting
pool. Each boundary holdout contains ``max(4, round(0.2*n))`` observations.

Its score uses the held-out high-leverage test-set RMSE. The CV RMSE pooled over
the typical 80% supplies the corresponding **CV-Test Split Diagnostic** comparison.

Before ranking points, CheckML checks the full reference design and the provisional
typical reference, including an intercept. If either design is rank-saturated
(rank equals its number of rows), the leverage assessment is **N/A**. Its score
and the Boundary robustness total remain unavailable; the other boundary
components and Interpolation are retained independently. The report explains the
unavailable assessment in the existing applicability-domain area, without showing
a leverage RMSE or Williams plot. Redundant descriptors alone do not trigger this
rule when the effective reference rank remains below its number of rows.

.. figure:: images/leverage_diagram.svg
   :width: 560
   :align: center


*Leverage looks at X, not y. A point can have a perfectly ordinary target value and still be structurally*
*novel — an unusual combination of descriptors the model has barely seen examples of.*

.. figure:: images/boundary_leverage_real.jpg
   :width: 560
   :align: center


*Real output from an actual ROBERT report: the applicability-domain scatter (left) and the*
*Williams plot itself — leverage on the x-axis, standardized residual on the y-axis, with the*
*h\* threshold marked as a vertical dashed line (right).*

The scaled RMSE score decreases linearly from 2 at 10% to 0 at 30%, as in Section 2:

============== ======================================================================
Score          Scaled RMSE (high-leverage 20%)
============== ======================================================================
2              ≤ 10%
0 to 2         10% < scaled RMSE < 30% (linear interpolation; 1 at 20%)
0              ≥ 30%
============== ======================================================================
