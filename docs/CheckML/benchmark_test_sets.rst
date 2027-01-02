.. _benchmark-test-set-selection:

Test set selection effects
==========================

To assess the impact of test set selection on CheckML scores, we used multiple linear
regression with the 50 datasets used in the CheckML manuscript, with an additional point
added to the low-data region (Pd.csv) that was only compatible with interpolation
scores. Each dataset was curated using the standard MVL protocol of the CURATE module in
ROBERT to obtain a fixed descriptor subset. For each dataset, we evaluated the
standardized y-equidistant CheckML partition and two alternative partitioning
strategies: fully random and quantile-based splits, each using ten random seeds (0–9).
Fully random splits selected test observations without stratification. For quantile
splits, observations were grouped according to quantiles of the response variable, and
test observations were randomly sampled within these groups to approximately preserve
the response distribution. All partitions used the same test set size (20% of the
dataset, with a minimum of four observations). Descriptors, algorithm, and test set size
therefore remained unchanged across evaluations, isolating the effect of partition
composition. CheckML scores were calculated using the Set column to specify each
partition. Figure 1 presents the mean and SD across the ten partitions for each
strategy. Raw data are available in `Zenodo <https://zenodo.org/records/25873163>`_.

.. figure:: images/test_set_selection_sensitivity.png
   :alt: Two panels compare interpolation-score variation under fully random and quantile-based test partitions.
   :width: 960
   :align: center
   :class: checkml-white-background

   Figure 1. Sensitivity of CheckML interpolation scores to test set selection using (A)
   fully random and (B) quantile-based splits across datasets of different sizes. Each
   point represents the mean score across ten partitions (seeds 0–9), with error bars
   indicating one SD. Blue circles indicate SD ≤ 1 point, whereas red triangles indicate
   SD > 1 point.

Boundary robustness scores remained unchanged because the corresponding CV and test
partitions are defined independently of the user-defined interpolation partition, and
models are refitted accordingly. For interpolation, test set selection generally
resulted in limited variability (SD ≤ 1 point) in datasets containing 40 or more
observations, whereas greater variability occurred in some smaller datasets. Compared
with fully random partitioning, quantile splits reduced the mean SD of CheckML scores
across datasets, although the improvement was modest and more apparent in smaller
datasets. This behavior is consistent with more balanced coverage of the response
distribution, which reduces variability arising from the uneven selection of low- and
high-response observations. Nevertheless, quantile splitting did not eliminate partition
sensitivity in small datasets, where performance metrics such as scaled RMSE and R\
:sup:`2` remain sensitive to individual test observations.
