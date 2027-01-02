.. _benchmark-feature-selection:

Data leakage and partitioning effects
=====================================

To assess the sensitivity of CheckML scores to partition-dependent feature selection and
associated potential data leakage, we used multivariate linear regression with selected
diverse datasets containing between 3 and 225 descriptors, allowing for variability in
the selected features across different data partitions. The same feature selection
protocol was applied to all datasets using ten random partitions (seeds 0–9). For each
seed:

#. Generate a random 80:20 train:test split.
#. Consider descriptor counts of 1, 2, 3, 5, and 10, capped by the number of available
   descriptors and the training set size.
#. Evaluate each descriptor count using five-fold CV within the training set. In each CV
   fold, rank descriptors by their absolute Pearson correlation with the target, retain
   the top-ranked descriptors, fit the scaler, and train an ordinary linear regression
   model using only the corresponding training fold.
#. Select the descriptor count yielding the lowest mean validation RMSE, favoring fewer
   descriptors in the event of a tie.
#. Recalculate the descriptor ranking using the complete training set and retain the
   selected number of descriptors.

Each resulting descriptor subset was kept fixed during a standardized CheckML evaluation
of the complete dataset, including y-equidistant test set partitioning and model
refitting using 10x 5-fold CV. This procedure may introduce data leakage during CheckML
evaluations, as observations previously involved in feature selection may become part of
the standardized test set or CV validation folds. Datasets yielding identical descriptor
subsets across all ten partitions were excluded, as they do not capture the effect of
partition-dependent feature selection on CheckML scores. For the remaining 25 datasets,
the mean and SD of the ten CheckML scores are presented in Figure 1. Raw data are
available in `Zenodo <https://zenodo.org/records/25873163>`_.

.. figure:: images/feature_selection_sensitivity.png
   :alt: Mean interpolation score and standard deviation across ten feature-selection partitions, plotted against dataset size.
   :width: 488
   :align: center
   :class: checkml-white-background

   Figure 1. Sensitivity of CheckML interpolation scores to partition-dependent feature
   selection as a function of dataset size. Each point represents the mean score across
   ten evaluations, with error bars indicating one SD. Blue circles indicate SD ≤ 1
   point, whereas red triangles indicate SD > 1 point. Boundary robustness results are
   summarized in the text.

Despite changes in the selected descriptors and data leakage, CheckML scores exhibited
limited variability (SD ≤ 1 point) in most cases (22 of 25 datasets for interpolation
and 21 of 25 for boundary robustness). These results suggest that standardized CheckML
evaluations are generally robust to partition-dependent feature selection when a
consistent selection protocol is maintained, potentially because alternative descriptor
subsets retain similar predictive capabilities. However, in our benchmark, greater
variability was observed in some datasets containing fewer than 40 observations. This
finding highlights the importance of assessing partition sensitivity, particularly in
low-data scenarios. Similar considerations may apply to algorithm selection and
hyperparameter optimization.
