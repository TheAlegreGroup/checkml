Considerations
==============

.. include:: _score_substitutions.rstinc

* **Selection history matters.** CheckML evaluates the final supplied
  descriptors and estimator configuration. It cannot detect earlier feature
  selection, preprocessing or tuning using evaluation data. Selection on
  the union of training and test observations might influence the scores;
  repartitioning those observations does not remove that leakage.
  We suggest to complete the feature-generation, selection and tuning section of the
  generated Word methods report before reporting the results. See
  :doc:`checkml_data_leakage` for illustrated workflows and reporting guidance.
* **Custom evaluation settings include a calibration notice.** The standard protocol
  uses random seed 0, 10-times repeated 5-fold CV, and the automatic EVEN
  (regression) or STRATIFIED (classification) partition. Changing the evaluation
  seed, CV folds or repetitions retains the usual scores, colors, bars and warnings,
  with a yellow first-page notice stating the actual and standard settings.
  Scores may not be calibrated for these custom settings.
* **User-defined train/test splits retain scores with a notice.** A ``Set`` column
  can define the test entries. The report retains normal scores and warnings and
  adds a yellow warning triangle and calibration notice. You may wish to interpret
  these scores only with a clear chemical-ML rationale, representative test data,
  leakage checks and independent assessment of critical split dependence.
  See :doc:`user_partitions` for suggestions.
* **CheckML scores are indicative.** Scores are guides rather than rigid thresholds of model quality
  or usefulness; their interpretation depends on the intended application. Review the underlying metrics
  and diagnostic alerts alongside the scores. Scores should not be used as quantitative
  performance metrics or thresholds for accepting or rejecting models during peer-review.
  Before interpreting a report, read the protocol and scoring
  details in this documentation carefully.

.. note::

   Please note that the CheckML score was developed based on the following:

   * Established recommendations for robust ML
   * Experience with chemical ML models across a broad community of expert chemists
   * A comprehensive benchmarking process

   **We are completely open to discuss any advice on how to improve the thresholds used in the score or make the score more robust!**

Please, see the CheckML publication for more details.

|br|
