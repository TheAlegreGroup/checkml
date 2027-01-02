.. _checkml-data-leakage:

Feature selection and data leakage
==================================

Considerations on data leakage and data partitioning
----------------------------------------------------

Standardized data partitions may introduce data leakage depending on how the original
model was developed. Figure 1 illustrates three representative scenarios.

.. figure:: images/development_evaluation_scenarios.png
   :alt: Three model-development scenarios distinguish fixed-model partition sensitivity, partition selection, and inherited selection bias.
   :width: 499
   :align: center
   :class: checkml-white-background

   Figure 1. Model development and evaluation scenarios illustrating data leakage,
   selection bias, and partition sensitivity. Blue and orange rectangles denote
   training/CV and test sets.

While scenario A represents an ideal approach to preventing data leakage, scenarios B
and C reflect common modeling practices in chemistry. The prevalence of low-data regimes
and the interest in model interpretability often lead researchers to explore multiple
feature sets, data partitions, algorithms, and hyperparameters using the same dataset.
In scenarios B and C, conventional evaluations may be subject to data leakage and
selection bias when test observations inform model development or partition selection.
CheckML prevents partition-selection bias during standardized evaluations but may
inherit bias from previous model development. In scenario B, however, CheckML scores
remain identical across original partitions because the dataset, features, algorithm,
and hyperparameters remain unchanged. In scenario C, data-driven feature or model
selection may influence CheckML scores, as observations used during model development
may subsequently become part of the evaluation sets. Expert assessments performed by the
co-authors of the CheckML manuscript indicated that, in all cases examined, standardized
CheckML scores were consistent with their expectations of model quality. Further
benchmarking across multiple datasets suggested that score sensitivity to the
investigated model development choices is generally limited, although datasets with
fewer than 40 observations may be more affected (see the
:doc:`benchmark_feature_selection`).

CheckML also supports user-defined test sets to mitigate potential data leakage arising
from standardized partitioning. User-defined test sets also provide a valuable
alternative when standardized partitioning leads to split diagnostic warnings or is
unsuitable for the intended prediction task. However, CheckML scores were calibrated
through expert feedback using a standardized test set size (20%) and partitioning
strategy (y-equidistant for regression and stratified for classification). Changes to
either may affect performance estimates and score interpretation. Where appropriate,
user-defined test sets should therefore provide adequate coverage of the target range or
class distribution and preferably contain more than four observations. Our benchmarking
suggests that user-defined and standardized partitions generally yield similar scores
for datasets with more than 40 observations, whereas smaller datasets are more sensitive
to partition selection (see the :doc:`benchmark_test_sets`).

When feature selection was performed with ROBERT
------------------------------------------------

In the workflow described in the `ROBERT CURATE guide
<https://robert.readthedocs.io/en/latest/Modules/curate.html>`_, CURATE reserves the
test set before fitting preprocessing and selecting descriptors on the training/CV pool.
When RFECV is used, its default feature-selection protocol is **10x 5-fold CV**; consult
the recorded settings for the actual run. The selected columns are then applied to
held-out rows in CheckML.

See :doc:`recommended_use` for guidance on interpreting and reporting these evaluations.
