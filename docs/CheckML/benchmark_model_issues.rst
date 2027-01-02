.. _benchmark-model-issues:

Detection of model issues
=========================

We constructed four fully synthetic systems containing 40, 120, 300 and 480
observations. All data were generated from scratch with NumPy default_rng (PCG64), using
generation seeds 20270101, 20270102, 20270103 and 20270104 for A–D, respectively. All
Gaussian noise terms and nuisance descriptors were sampled independently. The generative
formulas and sampling rules are given in each example.

Each system was evaluated in two conditions, giving eight evaluations in total. The
introduced limitations are known from the data-generating process or the model
construction: omission of an informative descriptor, an unpruned model that fits
training noise, a local averaging model unable to predict outside its training-response
range, and strongly imbalanced class coverage. Matched reference evaluations distinguish
these limitations from the corresponding comparisons with more appropriate descriptors,
a correctly specified linear model, or balanced class coverage.

The resulting scores are summarized in Table 1. These examples demonstrate how
individual metrics, subscores and warnings complement the total scores.

.. list-table:: Table 1. Eight CheckML evaluations on four synthetic systems.
   :header-rows: 1
   :widths: 25 16 6 23 15 15

   * - Case
     - Model
     - p
     - CV / test metric
     - Interpolation
     - Boundary
   * - A reference (n=40)
     - Linear
     - 2
     - 0.23 / 0.22
     - 9.3
     - 8.9
   * - A missing x (n=40)
     - Linear
     - 1
     - 2.70 / 2.20
     - 0.0
     - 0.6
   * - B reference (n=120)
     - Ridge
     - 2
     - 1.50 / 1.30
     - 9.0
     - 5.9
   * - B unpruned (n=120)
     - Tree
     - 2
     - 2.30 / 1.40
     - 2.1
     - 3.2
   * - C reference (n=300)
     - Linear
     - 2
     - 0.14 / 0.16
     - 10.0
     - 10.0
   * - C local average (n=300)
     - 5-neighbor
     - 2
     - 0.29 / 0.22
     - 9.5
     - 2.0
   * - D balanced (n=480)
     - Logistic
     - 2
     - 0.94 / 0.98
     - 8.0
     - N/A
   * - D 19:1 (n=480)
     - Logistic
     - 2
     - 0.94 / 0.62
     - 8.9
     - N/A

The paired CV/test metric is RMSE for A–C (arbitrary response units) and Matthews
correlation coefficient (MCC) for D. p is the number of descriptors.

A. Missing informative descriptor: 40 observations
--------------------------------------------------

Independent descriptors x and z were sampled uniformly from −1 to 1, and the response
was defined as y = 4x + ε, where ε is independent Gaussian noise with SD 0.20. Both
evaluations used ordinary linear regression on the same observations and responses. The
reference included x and z, whereas the flawed input included only z. Thus, the flawed
input lacks the variable carrying the response signal.

With x available, the interpolation and boundary scores were 9.3 and 8.9 (Figure 1,
left). Omitting x reduced these scores to 0.0 and 0.6. CheckML reported ‘Failing
required tests’, ‘No meaningful improvement over the constant baseline’ and ‘No
meaningful improvement over the X-shuffle baseline’. The y-shuffle, onehot and cluster
comparisons all failed. The CV parity plot shows predictions compressed near the
response mean (Figure 1, right). The reference also received a low-relevance-descriptor
warning, consistent with the deliberately irrelevant z; a strong score therefore did not
imply that all supplied descriptors were useful.

.. figure:: images/synthetic_missing_descriptor.png
   :alt: Synthetic missing-signal example: paired scores and out-of-fold predictions with and without the informative descriptor.
   :width: 960
   :align: center
   :class: checkml-white-background

   Figure 1. Left: CheckML scores for synthetic system A evaluated under paired
   reference and known-issue conditions. Right: Diagnostic evidence for the known
   limitations: per-point mean out-of-fold predictions from the 32-point CV pool with
   and without x.

B. Training fit conceals overfitting: 120 observations
------------------------------------------------------

Descriptors x and z were sampled independently from U(−1,1), and y = 4x + 2z + ε with
Gaussian noise SD 1.40. The same observations, descriptors and response values were
supplied to ridge regression (alpha=1.0) and to an unpruned decision tree
(max_depth=None, min_samples_leaf=1).

The ridge model scored 9.0 for interpolation, whereas the overfitting tree scored 2.1
(Figure 2, left). The tree’s training-fit scaled RMSE was 0.00%, but its repeated-CV
scaled RMSE rose to 16.43% (Figure 2, right). CheckML assigned 0/2 to its
train/validation-gap component and issued ‘Overfitting observed between train and
validation’. In contrast, ridge had scaled RMSEs of 10.00% for the training fit and
10.71% for CV, retaining 2/2 for this component.

.. figure:: images/synthetic_overfitting.png
   :alt: Synthetic overfitting example: paired scores and training versus repeated-CV scaled RMSE for ridge and an unpruned tree.
   :width: 960
   :align: center
   :class: checkml-white-background

   Figure 2. Left: CheckML scores for synthetic system B evaluated under paired
   reference and known-issue conditions. Right: Diagnostic evidence for the known
   limitations: scaled training-fit and repeated-CV RMSEs for the ridge and
   unpruned-tree models (n=120).

C. Strong interpolation with weak boundary predictions: 300 observations
------------------------------------------------------------------------

The third system followed y = 4x + 2z + ε, with independent uniform descriptors and
Gaussian noise SD 0.15. A uniform five-neighbor regressor was compared with ordinary
linear regression using the same two descriptors. The neighbor model gave an
interpolation score of 9.5. Its boundary score, however, was only 2.0, compared with
10.0 for the linear reference (Figure 3, left). This contrast shows why reliable
predictions within the sampled domain do not establish reliable predictions at its
edges.

None of the boundary predictions of the neighbor model crossed the corresponding
training-response limit (0% at either boundary), whereas the linear model crossed in 92%
and 93% of the respective held-out points (Figure 3, right). CheckML issued the
algorithm-specific warning ‘Nearest-neighbour algorithm, not designed to extrapolate
outside the training range’ and warnings about difficulty predicting in both response
extremes.

.. figure:: images/synthetic_boundary_failure.png
   :alt: Synthetic boundary-failure example: paired scores and boundary-crossing rates for linear regression and a five-neighbor regressor.
   :width: 960
   :align: center
   :class: checkml-white-background

   Figure 3. Left: CheckML scores for synthetic system C evaluated under paired
   reference and known-issue conditions. Right: percentages of held-out boundary
   predictions extending beyond their own CV-pool response limit for the linear and
   five-neighbor models (n=300).

D. Class imbalance can coexist with a high score: 480 observations
------------------------------------------------------------------

For binary classification, x was sampled from :math:`N(-1, 0.45^2)` for class 0 and
:math:`N(1, 0.45^2)` for class 1; an independent nuisance descriptor z followed
:math:`N(0, 0.45^2)`. Logistic regression was evaluated on balanced (240:240) and
imbalanced (456:24, or 19:1) samples.

The imbalanced evaluation retained an interpolation score of 8.9 (Figure 4, left), but
CheckML issued the severe warning ‘Very uneven class distribution’. Its stratified test
set contained 91 class-0 and only 5 class-1 observations. Although test accuracy was
96.9%, the model identified only 2/5 minority observations (40.0% recall; 3 false
negatives), giving test MCC = 0.62 (Figure 4, right). The balanced reference identified
47/48 minority test observations (97.9% recall), with 99.0% accuracy and test MCC =
0.98. The small number of minority test observations in the imbalanced case makes its
recall estimate coarse and uncertain; the example motivates inspecting class-specific
results and coverage rather than treating accuracy alone as sufficient.

The balanced reference itself scored 8.0 and received a required-test warning:
median-binarizing the descriptors retained the simple class-separating signal (onehot
MCC approximately 0.95 versus original CV MCC 0.94). The imbalanced evaluation did not
fail this test and therefore had a higher total score despite poorer class coverage and
minority test performance.

.. figure:: images/synthetic_class_imbalance.png
   :alt: Synthetic class-imbalance example: paired interpolation scores, held-out accuracy, and minority-class recall.
   :width: 960
   :align: center
   :class: checkml-white-background

   Figure 4. Left: CheckML scores for synthetic system D evaluated under paired
   reference and known-issue conditions. Right: overall accuracy and minority-class
   recall on the stratified test sets (n=96 each).
