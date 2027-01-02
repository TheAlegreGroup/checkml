.. _benchmark-evaluation-seeds:

Sensitivity to changes in evaluation seeds
==========================================

To assess whether CheckML scores depend strongly on the fixed random seeds used for
evaluation, we evaluated the same 50 regression dataset files used in the
:doc:`benchmark_scores`. Each dataset was evaluated ten times using multivariate linear
regression. The curated datasets contained the observations, final descriptor sets and
encoded descriptor values from :doc:`benchmark_test_sets`; feature selection and model
optimization were not repeated.

The ten main evaluation seeds were 0, 64, 128, 192, 256, 320, 384, 448, 512 and 576,
selected before inspecting these results. For an evaluation with main seed s, the ten
repeated-CV fold-shuffling seeds were s, s+1, …, s+9. The five y-shuffle and five
X-shuffle realizations used s, s+1, …, s+4, and the cluster-baseline KMeans used s.
Thus, for example, main seed 64 was coupled to 10x 5-fold CV seeds 64–73 and y- and
X-shuffle-control seeds 64–68.

Each evaluation used CheckML’s standard target-equidistant 80:20 partition, with a
minimum of four test observations and no user-defined Set column. Changing the main seed
was allowed to affect the seeded steps of that standard selection; the study therefore
measures coordinated seed sensitivity of the complete evaluation, rather than CV-only
sensitivity under a fixed test partition. Deterministic sorted-response and
leverage-based boundary rules were retained. Main-seed changes also propagated to other
applicable seeded routines.

For interpolation, 46 of 50 datasets had sample SD ≤ 1 point and 4 exceeded 1 point. For
boundary robustness, 50 of 50 datasets had sample SD ≤ 1 point. Figure 1 shows the
arithmetic mean ± one sample SD of the ten native CheckML scores for each dataset,
against its number of curated observations. Raw data are available in `Zenodo
<https://zenodo.org/records/25873163>`_.

The results indicate limited sensitivity of CheckML scores to the choice of random
seeds, except for a few datasets with fewer than 25 observations. As explained in
:doc:`recommended_use`, for datasets with fewer than 40 observations, we encourage
complementary evaluations using suitable user-defined test sets, where available, to
assess the consistency of the standardized diagnostics and warnings.

.. figure:: images/evaluation_seed_sensitivity.png
   :alt: Interpolation-score means and sample standard deviations across ten coordinated evaluation seeds for 50 regression dataset files.
   :width: 488
   :align: center
   :class: checkml-white-background

   Figure 1. Sensitivity of CheckML interpolation scores to coordinated changes in
   evaluation seeds across 50 regression dataset files. Each point is the mean of ten
   evaluations; error bars show one sample SD. Blue circles indicate SD ≤ 1 point and
   red triangles indicate SD > 1 point. Boundary robustness results are summarized in
   the text.
