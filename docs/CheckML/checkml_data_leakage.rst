.. _checkml-data-leakage:

Feature selection and data leakage
==================================

.. important::

   **A test set must stay out of model development.** If its observations or
   outcomes influence feature selection, preprocessing, model choice or tuning,
   the reported test performance can be overly optimistic. Refitting the model
   or running more cross-validation does not undo that earlier influence.

Where leakage enters
--------------------

Selecting descriptors is part of fitting a model. Even if the final estimator
never sees the test targets during fitting, a descriptor list chosen using
those targets has already carried information from the test set into the model.

.. grid:: 1 1 2 2
   :gutter: 3

   .. grid-item-card:: Test data influenced selection

      #. Start with **all observations**, including the future test set.
      #. Use their targets or prediction metrics to choose descriptors or tune
         the model.
      #. Split the data and report performance on the test portion.

      **The problem:** the test set helped decide what was being tested.

   .. grid-item-card:: Protect the test set first

      #. Reserve the **test observations before selection or tuning**.
      #. Fit preprocessing and select descriptors/hyperparameters using only
         the training/development data.
      #. Freeze those choices and evaluate on the untouched test set.

      **The distinction:** the test results did not guide development choices.

For example, consider 100 observations and a pool of 1,000 candidate descriptors.
Choosing the ten descriptors that look best using all 100 target values, and
then reserving 20 observations as a test set, has already used those 20 targets
for selection. A good test score can therefore reflect selection overfitting.
This example illustrates the mechanism; the counts are not experimental results.

Computing fixed, pre-specified descriptors independently for each sample is
different from selecting descriptors using test outcomes. However, learned
transformations such as imputation, scaling or dimensionality reduction must
also be fitted on training data when assessing performance on unseen samples.

Feature-selection CV and evaluation CV are different
----------------------------------------------------

.. list-table:: What each validation step can establish
   :header-rows: 1
   :widths: 30 70
   :class: checkml-warning-table

   * - Procedure
     - What it tells you
   * - RFECV within development data
     - Helps choose the descriptor set. Its CV results helped make that choice;
       they are not an independent evaluation of the complete selection process.
   * - CV with a previously selected descriptor set
     - Assesses that fixed configuration. If selection used the validation
       observations, the estimates can still be optimistic.
   * - Nested CV
     - Repeats preprocessing, selection and tuning within each outer training
       fold; each outer validation fold stays outside those decisions.
   * - Untouched external test set
     - Provides an independent evaluation when it has not guided any development
       choices. Repeatedly adapting the model after inspecting it compromises
       that independence.

.. note::

   **10-times repeated 5-fold CV is not automatically nested CV.** Repeating CV
   for RFECV does not protect a later evaluation if the observations being
   evaluated already influenced the selected descriptors.

What this means for CheckML
---------------------------

CheckML receives the **final descriptors and model configuration**. It evaluates
that configuration; it cannot reconstruct how the original descriptor pool was
generated, which alternatives were tried, or which observations guided selection.
Its robustness checks and scores do not certify the absence of earlier leakage.

.. warning::

   **A new split does not create new, unseen data.** CheckML's standard partition
   may include observations previously used for descriptor selection or tuning.
   Treat its results as conditional on the supplied descriptors/configuration,
   and disclose the original selection procedure and data splits.

An originally untouched test set can be examined separately using a ``Set``
column, as described in :doc:`user_partitions`. This mode provides analyses
with normal scores and a yellow notice that they may not be calibrated for that partition.
For an assessment of the complete development procedure, use appropriately
nested validation or genuinely untouched external data.

When feature selection was performed with ROBERT
------------------------------------------------

In the workflow described in the `ROBERT CURATE guide <https://robert.readthedocs.io/en/latest/Modules/curate.html>`_, CURATE reserves the test
set before fitting preprocessing and selecting descriptors on the training/CV
pool. When RFECV is used, its default feature-selection protocol is **10-times
repeated 5-fold CV**; consult the recorded settings for the actual run.

The selected columns are then applied to held-out rows. This protects that
original test partition, but subsequent CV on the already selected columns is
not a nested evaluation of selection. A later CheckML repartition need not
preserve the original holdout. Report the ROBERT version, selection settings and
original partition, including any subsequent manual or PFI-based selection.

What to include in a publication
--------------------------------

#. Download the **Word methods report** from **Results → Downloads**.
#. Complete its author fields: descriptor generation, selection/tuning methods,
   data splits, and dataset/report availability. Verify
   any automatically populated ROBERT details.
#. Include the completed sections in the article's **Supporting Information**,
   together with the recorded evaluation methods, scores, subscores, full-data
   diagnostics and warnings. Identify how readers can obtain the evaluated CSV
   and PDF report.

Further reading
---------------

* `scikit-learn: data leakage and feature selection
  <https://scikit-learn.org/stable/common_pitfalls.html#data-leakage>`_.
* `scikit-learn: nested versus non-nested cross-validation
  <https://scikit-learn.org/stable/auto_examples/model_selection/plot_nested_cross_validation_iris.html>`_.
