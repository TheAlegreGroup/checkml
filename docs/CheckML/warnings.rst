List of warnings
================

.. include:: _score_substitutions.rstinc

The tables below reproduce the warning messages shown in the PDF summary, together with their
problem type, severity, trigger, and suggested actions. Warnings can occur together; resolving one
does not necessarily resolve the others.

Within each table, severe warnings appear before moderate warnings. Within each severity group,
warnings without a section reference come first, followed by B.1, B.2, and subsequent sections in order.

In the hyperparameter warning, ``{parameter}`` is replaced by the actual parameter name.
The **Pass**, **Unclear**, and **Warning** indicators in the **CV-Test Split Diagnostic** box are
explained in :doc:`cv_test_split`.

**Interpolation**

.. list-table::
   :header-rows: 1
   :widths: 28 16 33 23
   :class: checkml-warning-table

   * - Warning as printed in the PDF
     - Problem type
     - Explanation, trigger, and implications
     - Suggested actions
   * - Failing required tests (Section B.1)
     - Regression and classification
     - **Severe.** The flawed-model score is negative and at least
       one applicable VERIFY test is marked FAILED. A trivial or deliberately degraded model
       competes too closely with the original, weakening evidence that meaningful relationships were learned.
     - Inspect the failed y-shuffle, onehot, or cluster test. Check leakage, descriptor
       informativeness, and response quality; address the underlying issue and repeat VERIFY.
   * - CV MCC is zero (Section B.1)
     - Classification
     - **Severe.** The original model's CV MCC is exactly zero. Each applicable
       flawed-model test receives a -2 penalty, regardless of the baseline's result.
       Tests marked N/A remain unscored.
     - Inspect class-specific predictions and the confusion matrices. Check whether
       the model only predicts the majority class, and improve predictive ability before
       interpreting gap or stability scores as evidence of model quality.
   * - No meaningful improvement over the constant baseline (Section B.1)
     - Regression and classification
     - **Severe.** The unscored y-mean/majority comparison is FAILED. In regression,
       the constant baseline RMSE is at most 15% above the model CV RMSE; in classification,
       the model CV MCC is zero or negative against the majority baseline's MCC of zero.
       The model has insufficient advantage over constant predictions. This can reflect
       weak descriptors, underfitting, noisy responses or insufficient representative data;
       the comparison alone does not identify which cause applies. It adds no scoring penalty.
     - Check response quality, descriptor informativeness, class-specific predictions and data coverage.
       Review model choice and tuning within CV, improve the data or features where justified,
       and repeat the evaluation. Establish useful improvement over the constant baseline
       before relying on model predictions.
   * - No meaningful improvement over the X-shuffle baseline (Section B.1)
     - Regression and classification
     - **Severe.** The unscored X-shuffle comparison is FAILED, using the mean
       RMSE/MCC from five independent column-shuffling seeds. Mean RMSE is at most
       15% above model CV RMSE, or mean signed MCC is at least
       ``CV MCC - 0.15 * abs(CV MCC)``. Randomized descriptors compete too closely
       with the original descriptors. Chance, weak signal or evaluation problems
       can cause this; it does not by itself prove leakage. No extra penalty is added.
     - Inspect the five results and their SD, descriptor/target row alignment,
       model complexity and prior feature selection. Keep selection inside training
       folds and confirm useful predictive skill on independent data.
   * - Overfitting observed between train and validation (Section B.4)
     - Regression and classification
     - **Severe.** The train/validation comparison scores 0/2.
       Out-of-fold RMSE is much worse than the training fit, or training MCC substantially exceeds
       validation MCC. Training performance therefore overstates predictive ability.
       This includes regression fits with approximately zero training RMSE but substantial
       out-of-fold error. The ratio is displayed as N/A with an explanation, while the
       gap sub-score remains 0/2 and the Interpolation total remains calculable.
     - Reduce model complexity, increase appropriate regularization, and check for leakage or
       duplicates. Too many descriptors relative to the available training data can contribute
       to this behavior, but the warning alone does not establish its cause. Review unnecessary
       descriptors and refit the model before repeating the evaluation. Keep feature selection
       within training/CV; do not simply delete descriptor columns from the CSV for an unchanged model.
   * - Inconsistent results between CV and test (Section B.5)
     - Regression and classification
     - **Severe.** The CV vs. test gap score is 0/2. Regression
       test error is much larger than CV error, or classification CV and test MCC differ substantially.
       The CV result may not represent performance on held-out data.
     - Compare coverage and errors across the CV and test pools. Check data consistency and leakage,
       improve representative coverage, and rerun the standard protocol.
   * - Very uneven class distribution (Section C)
     - Classification
     - **Severe.** The largest class contains more than three times as many
       observations as the smallest. A classifier can favor the majority class while performing
       poorly on underrepresented classes.
     - Collect representative minority-class observations and inspect per-class errors and the
       confusion matrix. If using class weights or resampling, apply them within training folds only.
   * - User-defined Set split: scores may not be calibrated
     - Regression and classification
     - **Moderate.** The supplied Set column defines the held-out test entries.
       Scores and ordinary warnings remain available with their normal colors and bars,
       but the standard-split calibration may not apply. A yellow first-page notice
       identifies the custom partition; it adds no scoring penalty.
     - You may wish to document a clear chemical-ML rationale, assess test-set coverage
       and leakage risks, and independently examine critical split dependence.
   * - User-defined CV repetitions or folds: scores may not be calibrated
     - Regression and classification
     - **Moderate.** The evaluation uses CV repetitions or fold counts different from
       the standard 10-times repeated 5-fold CV. Scores and warnings retain their normal
       presentation, with a yellow first-page notice and no additional penalty.
     - You may wish to justify the custom CV settings and assess the stability of
       the conclusions independently, including comparison with the standard protocol.
   * - User-defined evaluation seed: scores may not be calibrated
     - Regression and classification
     - **Moderate.** The evaluation seed differs from the standard value 0.
       Scores remain available with normal styling and a yellow calibration notice.
       This notice adds no scoring penalty.
     - You may wish to record the seed and rationale, check sensitivity to seed or
       partition changes, and independently assess any critical dependence.
   * - Some tests are close to the thresholds (Section B.1)
     - Regression and classification
     - **Moderate.** The flawed-model score is negative without
       any test marked FAILED: at least one test is UNCLEAR (15-30% degradation), or PASSED but
       with less than 45% degradation, which still incurs a small penalty. The model's advantage
       over simple or degraded predictions is therefore uncertain.
     - Review each applicable VERIFY result and its margin from the thresholds. Improve informative
       descriptors or data coverage and check whether the advantage persists after reevaluation.
   * - A simpler MVL model performs similarly (Section B.1), consider trying MVL with the same descriptors
     - Regression
     - **Moderate.** VERIFY places the multivariate linear (MVL) baseline within
       its 15% similarity band relative to the selected model. The additional complexity has no
       clear predictive advantage in this comparison.
     - Fit MVL with the same descriptors and compare validation results, interpretability,
       and intended use before choosing the more complex model.
   * - A simpler MVL model performs better (Section B.1), consider trying MVL with the same descriptors
     - Regression
     - **Moderate.** VERIFY finds that the MVL baseline outperforms the selected
       model by its comparison threshold (15%). The more complex model may be unnecessary or poorly tuned.
     - Evaluate MVL as a candidate and review the selected model's parameters and descriptors.
       Confirm the preferred model with the same standardized validation protocol.
   * - A simpler logistic regression model performs similarly (Section B.1), consider trying LOGISTIC with the same descriptors
     - Classification
     - **Moderate.** VERIFY places logistic regression within its 15%
       similarity band relative to the selected classifier. A more complex decision rule has
       not shown a clear predictive advantage.
     - Compare LOGISTIC using the same descriptors and validation settings, including performance
       across classes, before deciding whether the additional complexity is useful.
   * - A simpler logistic regression model performs better (Section B.1), consider trying LOGISTIC with the same descriptors
     - Classification
     - **Moderate.** VERIFY finds that logistic regression outperforms the
       selected classifier by its comparison threshold (15%). The chosen classifier may add
       complexity while reducing predictive performance.
     - Evaluate LOGISTIC as a candidate. Review the chosen classifier's parameters and descriptors,
       and confirm performance with the standard validation protocol.
   * - Weak CV predictions (Section B.2)
     - Regression and classification
     - **Moderate.** The CV prediction component scores 0/2:
       the combined scaled-RMSE score and R2 penalty reach zero in regression, or the MCC-based
       score reaches zero in classification. Predictive performance on unseen CV observations is weak.
     - Check response quality, descriptor relevance, and preprocessing. Compare suitable models and
       parameters within CV, and collect more informative observations where possible.
   * - Weak test-set predictions (Section B.3)
     - Regression and classification
     - **Moderate.** The independent test prediction component
       scores 0/2 using the regression scaled-RMSE/R2 combination or classification MCC.
       Predictions on held-out observations have limited accuracy.
     - Examine individual test errors and domain coverage. Improve the model using training/CV data
       and evaluate subsequent development on fresh independent data.
   * - Imprecise predictions (Section B.6)
     - Regression and classification
     - **Moderate.** The prediction-stability score is 0/2. In regression, this comes from
       variation across repeated CV predictions and/or unequal performance between the low- and
       high-response halves; in classification, from disagreement between CV repeats and/or a
       variable MCC across repeats. These outcomes indicate sensitivity to which data are used
       for evaluation.
     - Inspect repeated-CV variability and errors across response regions or classes. Check noisy
       observations, reduce unstable model complexity, and improve coverage of poorly represented cases.
   * - Predictions do not rank the points in the lower half of the y range (Section B.6)
     - Regression
     - **Moderate.** Inside one half of the response range, the out-of-fold CV predictions are flat or
       in the wrong order (Spearman rank ≤ 0.05 between observed and predicted values), even if the
       overall error looks acceptable. The model cannot tell compounds apart in that zone, so it should
       not be used to select or rank them there.
     - Check whether the descriptors carry information in that region (e.g. plot the response against
       the most important descriptors) and add descriptors or data that cover it; otherwise, restrict
       the use of the model to the zone where it ranks the points correctly.
   * - Predictions do not rank the points in the upper half of the y range (Section B.6)
     - Regression
     - **Moderate.** Inside one half of the response range, the out-of-fold CV predictions are flat or
       in the wrong order (Spearman rank ≤ 0.05 between observed and predicted values), even if the
       overall error looks acceptable. The model cannot tell compounds apart in that zone, so it should
       not be used to select or rank them there.
     - Check whether the descriptors carry information in that region (e.g. plot the response against
       the most important descriptors) and add descriptors or data that cover it; otherwise, restrict
       the use of the model to the zone where it ranks the points correctly.
   * - Response may have two separate groups, classification might fit better (Section C)
     - Regression
     - **Moderate.** An observed response gap exceeds 25% of the response range
       and separates two sizeable groups (this check requires at least eight points).
       This is an exploratory sampling-gap flag, not proof of discrete classes.
       A failed VERIFY cluster-baseline comparison alone does not trigger this warning;
       an uninformative model can also fail that comparison on continuous random targets.
     - Inspect the response distribution and within-group predictions. Consider classification
       when scientifically meaningful discrete groups match the intended application; otherwise
       improve within-group coverage and investigate the source of the gap.
   * - Uneven y distribution (Section C)
     - Regression
     - **Moderate.** The most populated of four equal-width response intervals
       contains more than four times as many points as the least populated interval. An empty
       interval also triggers this warning. Aggregate metrics can hide weak coverage in sparse regions.
     - Inspect performance across the response range and collect observations in sparse regions.
       Explain coverage limitations and assess their relevance to intended predictions.
   * - Slightly uneven y distribution (Section C)
     - Regression
     - **Moderate.** The largest response-interval population is more than twice,
       but no more than four times, the smallest. Less populated regions can have less reliable
       predictions even when overall metrics look satisfactory.
     - Check errors separately across the four response intervals. Improve coverage where needed
       and report differences in reliability across the response range.
   * - Uneven class distribution (Section C)
     - Classification
     - **Moderate.** The largest class is more than 1.5 times, but no more
       than three times, the smallest. Overall performance can obscure weaker minority-class predictions.
     - Inspect class-specific performance and improve minority-class coverage. Evaluate appropriate
       class weighting within CV and document the balance expected in the intended application.
   * - More descriptors than training points (Section D)
     - Regression and classification
     - **Moderate.** The number of final model descriptors exceeds the number of
       training/CV observations. Individual CV fits use even fewer observations. In unregularized
       linear regression, coefficients are not uniquely identifiable in this regime. This count
       warning does not by itself establish overfitting or invalidate a regularized model.
     - Inspect CV and test performance, descriptor relevance, and the model's regularization.
       If simplifying the model, select descriptors within training/CV, refit, and repeat CheckML
       with the revised model's exact descriptor set. Additional representative observations can help.
   * - Low-relevance descriptor(s) detected, try removing them (Section D)
     - Regression and classification
     - **Moderate.** A descriptor other than the leading one has
       a reported PFI or SHAP importance magnitude below 4% of the leading magnitude or below 0.05
       in absolute terms. Such descriptors may add noise or complexity with little predictive benefit.
     - Review PFI, SHAP, and descriptor correlations together. Try removing low-impact descriptors
       and compare CV performance before adopting the reduced model.
   * - Highly correlated features (Section D)
     - Regression and classification
     - **Moderate.** At least one descriptor pair has an absolute
       Pearson correlation above 0.84. Redundant inputs can destabilize fitted coefficients and
       complicate the interpretation of individual descriptor contributions.
     - Review correlated pairs and their scientific meaning. Consider retaining a representative
       descriptor or using appropriate regularization, and compare validation performance.
   * - Moderately correlated features (Section D)
     - Regression and classification
     - **Moderate.** The strongest flagged descriptor correlation
       is above 0.80 and at most 0.84 in absolute value. Overlapping information can add redundancy
       and make individual descriptor importance harder to interpret.
     - Inspect the correlation map alongside PFI and SHAP. Test whether removing redundant
       descriptors simplifies the model without harming validated performance.
   * - Potential "faulty" outliers (Section E)
     - Regression
     - **Moderate.** At least one reported prediction error exceeds 6.5 SDs
       in the outlier analysis. Such an extreme residual may reflect an input or measurement
       problem, or a valid observation outside the model's reliable domain.
     - Check the original measurements, units, descriptors, and observation identity. Correct
       verified errors; retain and explain valid unusual observations or improve domain coverage.
   * - More than 5% of points are outliers, check and explain them (Section E)
     - Regression
     - **Moderate.** More than 5% of observations across the analyzed CV and
       test sets are marked as outliers using the configured ``t_value`` cutoff (default: 2 SDs).
       Many large residuals can indicate noise, missing relationships, or heterogeneous data.
     - Review flagged observations and shared error patterns. Check data consistency and missing
       descriptors, investigate distinct populations, and explain valid outliers without removing
       them solely to improve metrics.
   * - A simpler MVL model scores as high or higher in Interpolation (Section F)
     - Regression
     - **Moderate.** With ``--all_models``, MVL's Interpolation score is at least
       as high as the selected model's. Extra complexity has not improved the assessed
       interpolation reliability.
     - Compare the Section F scores and underlying diagnostics. Consider MVL if interpolation
       is the intended use, while accounting for the boundary-performance tradeoff.
   * - A simpler MVL model scores as high or higher in Interpolation and Boundary robustness (Section F)
     - Regression
     - **Moderate.** With ``--all_models``, MVL matches or exceeds both CheckML
       scores of the selected model. The score comparison provides no reliability advantage
       for the more complex model.
     - Review MVL's metrics and diagnostics as a simpler candidate, then validate the final
       choice for the intended application.
   * - A simpler logistic regression model scores as high or higher in Interpolation (Section F)
     - Classification
     - **Moderate.** With ``--all_models``, LOGISTIC's Interpolation score
       matches or exceeds the selected classifier's. Additional complexity has not improved
       the reliability summarized by that score.
     - Compare LOGISTIC's metrics, class-specific behavior, and diagnostics with the selected
       classifier, and consider using the simpler model.
   * - A simpler MVL model has a similar or lower error in the model screening (Section F)
     - Regression
     - **Moderate.** GENERATE's combined screening metric finds MVL similar
       to or better than the selected model under the 15% tolerance. Screening has not established
       a clear accuracy benefit from the more complex model.
     - Compare the screened MVL model using the same descriptors and full CheckML evaluation.
       Choose the model that best meets the application's accuracy and robustness needs.
   * - A simpler logistic regression model has a similar or lower error in the model screening (Section F)
     - Classification
     - **Moderate.** GENERATE's combined screening metric finds LOGISTIC
       similar to or better than the selected classifier under the 15% tolerance. The selected
       classifier has no clear screening advantage over the linear baseline.
     - Compare LOGISTIC with the same descriptors using the full evaluation, including MCC
       and class-specific errors, before retaining the more complex classifier.
   * - {parameter} = 1 (integer) means ONE sample/feature in scikit-learn, use 1.0 if all of them were intended (Section H)
     - Regression and classification
     - **Moderate.** A parameter accepting both counts and fractions
       was supplied as the integer ``1``. This selects one sample or feature, whereas ``1.0``
       represents all of them, and can unintentionally produce nearly constant predictions.
     - Check the intended parameter meaning and the saved input file. Use ``1.0`` if the full
       fraction was intended, preserve its type when exporting parameters, and rerun the evaluation.

**Boundary robustness**

.. list-table::
   :header-rows: 1
   :widths: 28 16 33 23
   :class: checkml-warning-table

   * - Warning as printed in the PDF
     - Problem type
     - Explanation, trigger, and implications
     - Suggested actions
   * - Tree-based algorithm, not designed to extrapolate outside the training range
     - Regression
     - **Severe.** The algorithm is recognized as tree based, so this warning
       appears regardless of its boundary scores. Tree predictions can flatten beyond the training
       domain, making them unsuitable for assuming a continuing response trend outside that domain.
     - Limit use to supported regions, add observations covering the intended prediction range,
       or validate a model with an appropriate extrapolating functional form for the application.
   * - Nearest-neighbour algorithm, not designed to extrapolate outside the training range
     - Regression
     - **Severe.** The algorithm is recognized as a nearest-neighbour model,
       regardless of boundary scores. Predictions average nearby training responses and cannot
       extend beyond the response range represented by those neighbours.
     - Improve training coverage around intended predictions or restrict use to supported regions.
       If extrapolation is required, compare and independently validate an appropriate alternative model.
   * - Difficult to extrapolate new predictions in the upper zone (Section B.1)
     - Regression
     - **Moderate.** The upper-zone total is below 2.0/4.0, summing prediction,
       Spearman-ranking, and degradation components (1a-1c). Predictions of the highest-response
       held-out points have weak accuracy, ordering, or robustness relative to the remaining data.
     - Inspect components 1a-1c to identify the cause. Improve high-response coverage and descriptors,
       and verify that the selected algorithm can represent the expected upper-range trend.
   * - Difficult to extrapolate new predictions in the lower zone (Section B.2)
     - Regression
     - **Moderate.** The lower-zone total is below 2.0/4.0, summing prediction,
       Spearman-ranking, and degradation components (2a-2c). Predictions of the lowest-response
       held-out points have weak accuracy, ordering, or robustness relative to the remaining data.
     - Inspect components 2a-2c to identify the cause. Improve low-response coverage and descriptors,
       and verify that the selected algorithm can represent the expected lower-range trend.
   * - Leverage assessment unavailable for boundary robustness (Section B.3)
     - Regression
     - **Moderate.** The full-data or provisional reference design is rank-saturated:
       its rank, including an intercept, equals its number of rows. The leverage component and
       Boundary robustness total are N/A. High- and low-response components and Interpolation
       remain available independently. This is an unavailable assessment, not evidence of overfitting.
     - Review the descriptor-to-observation balance and collect representative data or simplify
       and refit the model where justified. Evaluate the remaining diagnostics individually.
       Do not treat the unavailable component as zero or rescale the remaining components to 10.
   * - Poor extrapolation to descriptors very different from training (Section B.3)
     - Regression
     - **Moderate.** The applicability-domain score is below 1.0/2.0.
       Prediction error is high on the held-out, high-leverage observations, indicating limited
       reliability for unusual combinations of descriptors.
     - Inspect the leverage and applicability-domain plots. Check unusual descriptors for errors,
       add representative observations from the intended domain, and define supported prediction limits.
   * - A simpler MVL model scores as high or higher in Boundary robustness (Section F)
     - Regression
     - **Moderate.** With ``--all_models``, MVL's Boundary robustness score is at
       least as high as the selected model's. The selected model has no assessed
       boundary-robustness advantage over the linear baseline.
     - Compare boundary components and interpolation performance. Consider MVL if its behavior
       better matches the prediction domain required by the application.
   * - A simpler MVL model scores as high or higher in Interpolation and Boundary robustness (Section F)
     - Regression
     - **Moderate.** With ``--all_models``, MVL matches or exceeds both CheckML
       scores of the selected model. The score comparison provides no reliability advantage
       for the more complex model.
     - Review MVL's metrics and diagnostics as a simpler candidate, then validate the final
       choice for the intended application.

|br|
