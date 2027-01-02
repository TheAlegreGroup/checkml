CheckML calibration
===================

.. include:: _score_substitutions.rstinc

The numerical thresholds used to assign points across the different sections were calibrated using 
200 representative models across 50 datasets. Their suitability was further assessed based on the diverse perspectives of the
chemical ML community represented among the co-authors of the CheckML manuscript.

User-defined ``Set`` partitions, evaluation seeds, CV repetitions or fold counts
retain the usual scores and visual format, with a yellow calibration notice on
the first report page. The scoring thresholds are unchanged, so their calibration
may not transfer to the custom settings. You may wish to document a clear rationale,
check leakage and test-set coverage, and independently assess critical split
dependence before interpreting these scores.

Where a table shows linear interpolation, scores change gradually between the listed thresholds rather
than jumping between integer values. Component scores and section totals are displayed to one decimal
place. The total score bars use the unrounded decimal score for their fill length
and a continuous, muted color scale.

.. warning::
   In this context, a published model may still be useful for its intended application even when weak scores or
   warnings are obtained. For example, a model may receive a poor extrapolation score, but it could still be
   useful if it is intended to cover only a well-defined region of the data space. Therefore, a low score should
   not necessarily be interpreted as evidence that a model is unusable; rather, it should prompt the authors to
   assess whether the identified limitation is relevant to the intended application and to provide an
   appropriate justification within the corresponding manuscript.

|br|
