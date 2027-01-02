Python - scripts and Jupyter notebooks (offline)
================================================

Step 1. Prepare Python and the input files
------------------------------------------

Install CheckML following :doc:`CheckML installation guide <../installation>`.
In a prompt or terminal, activate the checkml environent. In Jupyter, select a
kernel from that same environment. Download :download:`checkml_example.csv (complete dataset, 37 rows)<examples/checkml_example.csv>`
and put it in your
working directory, or provide their full paths. Use a separate
working directory for each evaluation because CheckML replaces previous module
output folders in that directory.

.. include:: _user_partition_example.rstinc

To evaluate this partition, use ``csv_name="checkml_example_user_partition.csv"``
in the call in step 2. Keep ``names="Name"`` and ``y="Target_values"``;
no additional split options are needed.

.. include:: _smiles_example.rstinc

Step 2. Run the complete evaluation
-----------------------------------

For **MVL (linear regression)**, the dataset, name column, and target column
are sufficient. A single
``checkml(...)`` call runs the complete evaluation and generates the PDF and its matching Word methods report,
just like the ``checkml --OPTIONS`` command line:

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

For classification, add ``type="clas"`` to ``checkml(...)``.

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

A matching ``CheckML_report_methods.docx`` is generated beside the PDF.
It contains editable Supporting Information text, the recorded evaluation
protocol and settings, scores, subscores and warnings. Complete every highlighted
``[COMPLETE: ...]`` field about feature generation, selection, tuning and data
splits before using the model in a publication. See :doc:`esi_files` for the file checklist.

.. code-block:: text

   checkml(csv_name="checkml_example.csv", names="Name", y="Target_values")
                                   |
                    Complete evaluation and analyses
                                   |
            CheckML_report.pdf, CheckML_report_methods.docx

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
reuse fitted weights. The options ``model_obj``, ``model_file`` and ``model_params``
are **mutually exclusive**. If more than one is supplied, CheckML stops with a warning
listing the conflicting options. Keep only the source you intend to use and run
the evaluation again. When none is supplied, the default model remains available.

.. _checkml-hyperparameters-csv:

Hyperparameters CSV: format and example
---------------------------------------

The downloadable :download:`rf_params.csv <examples/rf_params.csv>` is a separate file from the dataset. Its
complete contents are:

.. literalinclude:: examples/rf_params.csv
   :language: text
   :caption: rf_params.csv

Use exactly two column headers, ``param,value``. Include a ``model`` row with
the exact scikit-learn class name, such as ``RandomForestRegressor`` or
``RandomForestClassifier``. Each remaining row supplies one hyperparameter.
Include all settings needed to reproduce your model; omitted parameters use
the installed scikit-learn version's defaults.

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
the CSV, and add ``type="clas"`` in Python. For example, change the model row to ``model,RandomForestClassifier``
and retain the other settings in ``rf_params.csv``.
