.. _checkml-recommended-use:

Recommended use
===============

The :doc:`benchmark_feature_selection`, :doc:`benchmark_test_sets`, and
:doc:`benchmark_seeds` studies support standardized evaluations as the default approach,
particularly for datasets with more than 40 observations. When split-related warnings
arise, :doc:`user_partitions` may provide complementary or alternative evaluations. For
datasets with fewer than 40 observations, we encourage complementary evaluations using
suitable user-defined test sets, where available, to assess the consistency of
standardized diagnostics and warnings.

CheckML should be used as a diagnostic tool rather than as an objective for model
optimization. Repeatedly evaluating and selecting models based on their CheckML scores
may introduce selection bias. To help identify potential sources of bias, document model
development and selection procedures in the automatically generated DOCX methods report
and include it in the Supporting Information. See :doc:`esi_files` for the files to
provide and :doc:`scores_indicative` for guidance on interpreting the scores.
