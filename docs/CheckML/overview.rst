Overview
========

.. include:: _score_substitutions.rstinc

**How can we assess whether a ML model is sufficiently robust, reliable, and applicable
to the chemical problem it is intended to address?**

In practice, model quality is often communicated through a small number of statistical metrics
(e.g., R2, RMSE, MCC). No single train/test split, performance metric, or validation strategy can fully
establish a model's reliability, making it difficult
for readers and reviewers to assess the robustness and domain of applicability of the reported models.

CheckML addresses this limitation through a standardized, multidimensional assessment of descriptor-based
tabular ML models. The framework examines predictive performance,
overfitting, generalization, prediction stability, and behavior at the boundaries of the modeled chemical space
(related to extrapolation), providing scores and diagnostic alerts that highlight potential weaknesses.
These analyses are compiled into standardized PDF and DOCX reports to make evaluations transparent and easier to review
(``CheckML_report.pdf`` and ``CheckML_report_methods.docx``).

To act on the findings, see :doc:`checkml_improve`: follow the warning
recommendations or use ROBERT to screen alternative models with your
current descriptors or a larger descriptor pool.

.. figure:: images/checkml_overview.png
   :alt: CheckML evaluation overview with prediction plots, scores, community-based standards and diagnostic warnings.
   :width: 400
   :align: center
   :class: checkml-white-background

|br|

Before interpreting the results, see :doc:`recommended_use` and :doc:`scores_indicative`.
