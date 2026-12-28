3. Python - scripts and Jupyter notebooks (offline)
=====================================================

.. include:: _checkml_example.rstinc

Step 1. Prepare Python and the input files
------------------------------------------

Install CheckML and its PDF dependencies following :doc:`CheckML installation guide <../installation>`.
This installs the ``checkml`` terminal command and Python API. Use ``checkml --OPTIONS`` in a terminal; in Python, import and call
``checkml(...)`` as shown below. To train/select a model with ROBERT from Python,
see `ROBERT Python API <https://robert.readthedocs.io/en/latest/API/robert.api.html>`_.
In Jupyter, select a kernel from that same environment. Put the downloaded CSV
files in your working directory, or provide their full paths. Use a separate
working directory for each evaluation because CheckML replaces previous module
output folders in that directory.

Step 2. Run the complete evaluation
-----------------------------------

For **MVL (linear regression)**, the dataset, name column, and target column
are sufficient. The Python option is spelled ``names`` (plural). A single
``checkml(...)`` call runs the complete evaluation and generates the PDF,
just like the ``checkml --OPTIONS`` command line (the Word methods report is
generated beside the PDF):

.. code-block:: python

   from checkml import checkml

   evaluation = checkml(
       csv_name="checkml_example.csv",
       names="Name",
       y="Target_values",
   )
   print(evaluation.score_interpolation)
   print(evaluation.warnings)

Use ``csv_test="new_data.csv"`` in the same call to predict new rows with the
selected estimator. ``csv_name`` contains the evaluated data and target;
``csv_test`` contains the original descriptor columns, with an optional target.

To train/select models first, the corresponding ROBERT API is:

.. code-block:: python

   from robert import robert

   run = robert(csv_name="training.csv", names="Name", y="Target_values")
   predictions = run.predict(csv_test="new_data.csv")
   evaluation = run.checkml_
   print(evaluation.score_interpolation, evaluation.warnings)

``run.checkml_`` is created automatically from the full ROBERT evaluation,
without another model search or CheckML run. It exposes the same scores,
subscores, split diagnostics and warnings as the standalone CheckML object.

Step 3. Open the PDF report
---------------------------

When the call finishes, open ``CheckML_report.pdf`` in your working
directory. The ``CHECKML``, ``CURATE``, ``GENERATE``, ``VERIFY``, and ``PREDICT``
folders contain the supporting data, logs, and figures.

The complete PDF uses the CheckML v5 layout, from scores and diagnostics through
reproducibility and model-use guidance. Unavailable values remain ``N/A``;
plots retain their full aspect ratio and single-plot pages use the same maximum
plot size as two-column pages. Long warnings, configurations, descriptor lists
and commands continue on additional pages without dropping entries. Page
numbers and section links account for these continuations.

A matching ``CheckML_report_methods.docx`` is generated beside the PDF.
It contains editable Supporting Information text, the recorded evaluation
protocol and settings, scores, subscores and warnings. Complete every highlighted
``[COMPLETE: ...]`` field about feature generation, selection, tuning and data
splits before using the text in a publication. CheckML cannot certify the
absence of prior selection leakage.
The **Dataset and report availability** section asks where the evaluated CSV
and resulting PDF are stored and how readers can access them. Whenever possible,
upload both files with the ESI through the journal's submission portal.

New ROBERT CURATE runs save ``CURATE/curation_methods.json`` with the version,
filter settings, folds/repetitions, partition counts and fingerprints of the
curated CSVs. When matching data and provenance are available locally, the Word
report includes the recorded curation description and explicitly identifies
RFECV's repeated CV protocol (normally 10-times repeated 5-fold CV). This is
distinct from evaluation CV and does not imply nested feature selection.
For upstream data generated elsewhere or without matching provenance, the
selection history remains an author-completed field.

With matching CURATE history, **Final feature selection** and **Data used for
feature selection** are completed automatically, including the actual split
strategy and seed. CURATE and GENERATE share the EVEN splitting protocol;
GENERATE reuses the saved ``Set`` assignments from CURATE. A supplied ``Set``
partition is identified separately from a newly generated split.
The **Initial feature pool** author prompt remains above the CURATE description
unless matching AQME provenance supplies its version and executed commands.
New AQME runs save these details in a ``*.aqme_methods.json`` sidecar, which is
bound to the generated descriptor CSV and carried into CURATE's provenance.

In ROBERT workflows, each PDF has its own matching ``NAME_methods.docx`` in the
same folder, including all eight reports in ``REPORT_models`` and the best-model
copy in the working directory. GENERATE saves development-search settings with
each model so the tuning section can be filled automatically, including the
search space, budget, seed, CV protocol and any recorded PFI retuning.
Sections populated from CURATE or GENERATE use the yellow-highlighted title
``— recorded automatically``.

The Word report presents the CV-Test Split Diagnostic and warnings as separate
sections before dataset availability. Unclear/Warning diagnostics and each
warning have a highlighted ``COMPLETE:`` prompt asking authors to assess their
effect on the intended use of the model. Regression CV metrics use ``Q² (CV)``.

An optional ``SMILES`` column is handled automatically throughout the workflow.
For classification, add ``type="clas"`` to ``checkml(...)`` and provide a
classifier as described below.

.. code-block:: text

   checkml(csv_name="checkml_example.csv", names="Name", y="Target_values")
                                   |
                    Complete evaluation and analyses
                                   |
                       CheckML_report.pdf

Other algorithms: supply the model and its hyperparameters
----------------------------------------------------------

For algorithms other than MVL, specify the estimator and the hyperparameters
of the model you want to evaluate. CheckML does not optimize them for you.
Choose one of these three inputs:

.. list-table:: Model inputs for Python
   :header-rows: 1
   :widths: 25 75

   * - Option
     - What to provide
   * - ``model_params``
     - A CSV containing the scikit-learn class name and hyperparameters.
   * - ``model_obj``
     - A scikit-learn estimator in memory, for example your notebook's fitted model.
   * - ``model_file``
     - A scikit-learn model saved using joblib/pickle.

For example, replace the MVL call in step 2 with **one** of the following.
Each call runs the full evaluation and generates the PDF:

.. code-block:: python

   # Option A: read the estimator and settings from rf_params.csv.
   checkml(
       csv_name="checkml_example.csv", names="Name", y="Target_values",
       model_params="rf_params.csv",
   )

.. code-block:: python

   # Option B: pass an estimator directly (or use an existing fitted model).
   from sklearn.ensemble import RandomForestRegressor

   model = RandomForestRegressor(n_estimators=200, max_depth=5, random_state=0)
   checkml(
       csv_name="checkml_example.csv", names="Name", y="Target_values",
       model_obj=model,
   )

.. code-block:: python

   # Option C: load your own previously saved estimator.
   checkml(
       csv_name="checkml_example.csv", names="Name", y="Target_values",
       model_file="my_model.joblib",
   )

Only load joblib/pickle files you trust. CheckML reads the estimator's class
and hyperparameters and refits fresh models during evaluation; it does not
reuse fitted weights. Provide one model source per evaluation. If several
are supplied, the priority is ``model_obj``, then ``model_file``, then
``model_params``.

.. _checkml-hyperparameters-csv:

Hyperparameters CSV: format and example
---------------------------------------

The downloadable ``rf_params.csv`` is a separate file from the dataset. Its
complete contents are:

.. literalinclude:: examples/rf_params.csv
   :language: text
   :caption: rf_params.csv

Use exactly two column headers, ``param,value``. Include a ``model`` row with
the exact scikit-learn class name, such as ``RandomForestRegressor`` or
``RandomForestClassifier``. Each remaining row supplies one hyperparameter.
Include all settings needed to reproduce your model; omitted parameters use
the installed scikit-learn version's defaults. Do not use ``eval_model="RF"``
to select a random forest: ``eval_model`` is the legacy MVL option.

Numbers, booleans, ``None``/``null``, lists, and dictionaries are parsed from
the CSV. Empty value cells mean ``None``; text such as ``sqrt`` remains text.
Quote cells containing commas, as in this separate neural network example:

.. code-block:: text

   param,value
   model,MLPRegressor
   hidden_layer_sizes,"[100, 50]"
   max_iter,1000
   random_state,0

For classification, use your classification dataset and a classifier class in
the CSV, and add ``type="clas"`` in Python (or ``--type clas`` on the command
line). For example, change the model row to ``model,RandomForestClassifier``
and retain the other settings in ``rf_params.csv``.
