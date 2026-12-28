Model evaluation with user-defined data partitions
==================================================

.. include:: _score_substitutions.rstinc

A central motivation for using repeated CV is that performance derived from a single user-defined
train/test split can be highly sensitive to the selected partition, especially in low-data scenarios.
To avoid this dependence, CheckML evaluates models using its own standardized data partitions,
independently of any train/test splits originally defined by the user. The figure below illustrates
this issue using the same overall dataset and linear regression models.

.. figure:: images/user_partitions.png
   :width: 100%
   :align: center

*Example illustrating how different train/test partitions of the same dataset can lead to misleading*
*conclusions about model performance. Each partition contains 22 training points and 6 test points,*
*with separate linear regression models fitted to each training set. The linear equations show scaled*
*coefficients to facilitate comparison of feature importance. The two descriptors exhibit limited*
*correlation (R*\ :sup:`2` *= 0.32), minimizing the risk of misleading feature selection due to collinearity.*

Models A and B have similar train and test R\ :sup:`2` and RMSE values, and would therefore appear
comparably successful if judged using conventional approaches. However, the models suggest markedly
different interpretations of the same problem. In Model A, the fitted relationship is dominated by
descriptor x\ :sub:`1`, whereas in Model B it is dominated by x\ :sub:`2`. In a chemistry context, such
differences could translate into substantially different conclusions regarding which molecular property
is most relevant for the target problem. At the same time, Model C shows that a different partition of
the same dataset can yield clearly worse performance in both training and test sets.

Therefore, even when a model appears reliable, its reported performance may not reflect its behavior
across alternative data partitions. Relying on a single user-defined split can thus be misleading,
whereas repeated CV provides a more robust and representative assessment. Nevertheless, authors may
still report results from user-defined splits, using the CheckML scores and warnings to assess potential
limitations in model reliability and interpretation.

**Analyzing your own test set**

To evaluate your own train/test partition, include a column named ``Set`` in the input CSV dataset:

* Rows with the value ``Test`` (case-insensitive) are held out as the test set.
* All the other rows (e.g. ``Training``) are used for the 10x 5-fold CV.

.. csv-table::
   :header-rows: 1

   "Molecule_name", "Target_property", "descriptor_1", "descriptor_2", "Set"
   "molecule_1", "1.25", "0.41", "2.7", "Training"
   "molecule_2", "0.82", "0.36", "1.9", "Test"
   "molecule_3", "0.98", "0.46", "1.7", "Training"

The report includes the usual scores, sub-scores, colors, bars, metrics, plots and
warnings. A **yellow box with a warning triangle** at the top of the first page
explains that the partition is user-defined rather than the standard equidistant
split (stratified for classification), so the resulting scores may not be calibrated.

You may wish to interpret these scores only when there is a clear chemical-ML
rationale for using the custom partition. Experience with chemical ML can help
when assessing test-set coverage, class or response-range balance, related or
duplicate observations, and leakage from preprocessing, descriptor selection or
tuning. Independent assessment of any critical split dependence, and comparison
with the standard evaluation or a suitably independent dataset, may help support
the interpretation. **These are suggestions rather than conditions for running CheckML.**

Custom evaluation seeds, CV repetitions or fold counts also retain normal scores
and receive yellow calibration notices. When several settings differ, one compact
notice describes them together.
