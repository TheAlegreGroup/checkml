Scores are indicative
=====================

.. important::

   **CheckML scores are indicative.** Scores are guides rather than rigid
   thresholds of model quality or usefulness; their interpretation depends on
   the intended application. Review the underlying metrics and diagnostic
   alerts alongside the scores. Before interpreting a report, read the protocol
   and scoring details in this documentation carefully.

CheckML scores are **not intended as quantitative metrics or acceptance
thresholds during peer review**. Do not use a particular score as a cutoff for
accepting or rejecting a paper. A high score does not establish that a model is
suitable for every application, and a low score does not automatically make
a model or publication unsuitable.

Assess the evidence for the intended use
----------------------------------------

A model intended to interpolate within a well-defined chemical domain may
remain useful despite poor boundary robustness. Conversely, strong
performance cannot justify claims outside the evaluated domain or establish that
model development was free of data leakage.

Read the metrics, plots, warnings and :doc:`cv_test_split` alongside the scores in the PDF report,
and any additional validation provided within the DOCX methods report.
