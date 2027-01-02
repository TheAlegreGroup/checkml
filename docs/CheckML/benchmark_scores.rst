.. _benchmark-scores:

Benchmarking of scores
======================

CheckML scores are intended as general-purpose diagnostics for evaluating ML models
developed from tabular, descriptor-based chemical datasets. To assess the behavior and
interpretability of the scoring system across realistic chemical ML applications, we
benchmarked CheckML against a diverse collection of examples spanning several areas of
chemistry, including catalysis, molecular property prediction, drug discovery, and
luminescent materials. The benchmark comprises 50 datasets, previously published or used
in internal discovery campaigns, evaluated using four different classes of ML algorithms
(200 models in total), covering a broad range of dataset sizes, descriptor spaces, and
predictive performances. Figure 1 illustrates representative parity plots from the
benchmark, showing examples spanning different performance ranges. Additionally,
:doc:`benchmark_model_issues` illustrates how CheckML detects model deficiencies,
reflects them in the scores, and generates corresponding warnings. Raw data and DOIs
from the original publications are available in `Zenodo
<https://zenodo.org/records/25873163>`_.

.. figure:: images/benchmark_parity_examples.png
   :alt: Eight representative parity plots illustrate four interpolation scores and four boundary robustness scores.
   :width: 960
   :align: center
   :class: checkml-white-background

   Figure 1. Examples of parity plots at different (A) interpolation and (B) boundary
   robustness scores. All examples correspond to previously published datasets. Number
   of data points and descriptors of the models are also included.

Score distributions across algorithms
-------------------------------------

The benchmark revealed several consistent trends that support the behavior of the
proposed scoring system. First, models displayed a broad distribution of interpolation
scores across all four algorithmic classes (Figure 2A). This demonstrates that the score
is sufficiently discriminative to distinguish models with substantially different
predictive performance, rather than simply reflecting the choice of algorithm. The
highest interpolation scores were frequently obtained for models that showed limited
evidence of overfitting, including relatively simple linear models, whereas more
flexible algorithms did not systematically result in higher scores. This behavior is
consistent with the principle that model complexity alone does not guarantee improved
predictive performance, particularly for the relatively small and heterogeneous datasets
commonly encountered in chemical ML.

As expected, interpolation generally resulted in higher scores than boundary robustness,
reflecting the greater difficulty of predicting observations outside the data space
represented in the training set (Figure 2B). In particular, algorithms such as random
forests and gradient boosting frequently displayed low boundary robustness scores
despite achieving better interpolation performance. This behavior is consistent with
previous observations in QSAR modeling, where tree-based algorithms have been shown to
exhibit limited extrapolation capabilities when predicting target values beyond the
range represented in the training data.  Accordingly, CheckML warns users about this
limitation when evaluating tree-based models.

.. figure:: images/benchmark_score_distributions.png
   :alt: Interpolation and boundary robustness score distributions for MVL, neural networks, random forests, and gradient boosting.
   :width: 499
   :align: center
   :class: checkml-white-background

   Figure 2. Scores for interpolation (A) and boundary robustness (B) across 50
   published datasets with different algorithms. MVL: multivariate linear models, NN:
   neural networks, RF: random forests, and GB: gradient boosting.

Complementary diagnostic dimensions
-----------------------------------

Importantly, interpolation and boundary robustness emerged as largely independent
dimensions of model quality. No strong correlation was observed between the two scores
across the benchmark datasets (R\ :sup:`2` = 0.22, Figure 3), indicating that a model
can achieve strong interpolation performance while exhibiting poor extrapolation, and
vice versa. This independence supports the use of the two scores as complementary
descriptors of ML model quality rather than as redundant measures of predictive
performance.

.. figure:: images/benchmark_score_correlation.png
   :alt: Interpolation scores plotted against boundary robustness scores; the fitted relationship has R squared 0.2193.
   :width: 377
   :align: center
   :class: checkml-white-background

   Figure 3. Correlation between interpolation and boundary robustness scores across the
   50 CheckML evaluations used for benchmarking.

Performance across dataset sizes
--------------------------------

An additional objective of the benchmark was to determine whether the CheckML scoring
procedure remains informative for the small datasets that are particularly common in
chemical ML. Despite the limited number of observations, the resulting scores retained a
broad range for datasets containing as few as 10 datapoints (Figure 4). These results
demonstrate that the 10x 5-fold CV-based scoring procedure and a 20% held-out test set
remains applicable to low-data scenarios, producing differentiated scores rather than
converging toward a narrow range as dataset size decreases. Interestingly, multiple
published models trained on small datasets achieved very high scores, demonstrating that
strong predictive performance can be obtained even in low-data regimes when the
underlying chemical problem and dataset are sufficiently well defined. Also, these
results demonstrate that CheckML can be applied consistently across a broad range of
dataset sizes and can distinguish model performance without imposing a minimum dataset
size as a prerequisite for scoring.

.. figure:: images/benchmark_scores_dataset_size.png
   :alt: Interpolation and boundary robustness scores plotted against dataset size and colored by model class.
   :width: 499
   :align: center
   :class: checkml-white-background

   Figure 4. Representation of the interpolation (A) and boundary robustness (B) scores
   against the number of data points in the different datasets.
