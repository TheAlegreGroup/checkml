4. Command line (offline)
===========================

.. include:: _checkml_example.rstinc

Step 1. Activate the environment and open a working directory
-------------------------------------------------------------

Install CheckML as described in
:doc:`CheckML installation guide <../installation>`. Activate that environment in an Anaconda Prompt
(Windows) or terminal (macOS/Linux). For the environment named ``checkml``:

.. code-block:: shell

   conda activate checkml
   checkml -h

The ``checkml`` command is installed with the independent CheckML package; ``robert`` is provided separately by ROBERT. Use
``robert --OPTIONS`` to train/select models and ``checkml --OPTIONS`` to evaluate
a supplied model. See :doc:`CheckML command-line guide <checkml_command_line>` for the CLI/API overview.
If your existing installation does not provide these commands, update it to a
release containing them.
For a source checkout, reinstall the updated checkout in your environment with
``python -m pip install -e .``.

.. _checkml-open-interface:

**Open the desktop interface from the terminal (optional)**

After adding the optional desktop interface with ``pip install "checkml[desktop]"``
as described in :doc:`../installation`, activate its environment and run
``checkml`` with **no options** to open the CheckML desktop interface:

.. code-block:: shell

   conda activate checkml
   checkml

Use the interface to upload your CSV, select the model, and run the evaluation
as described in the :doc:`offline executable guide <checkml_desktop>`.
Keep the terminal open while using the interface.
If you installed only the standalone executable, follow
:doc:`CheckML installation guide <../installation>` to set up the Python/conda version before using
this command.

**Run an evaluation directly from the terminal**

Create an empty folder for this evaluation and put the downloaded CSV files
there. Open your terminal in that folder. Use a different folder for each run
you want to keep, since previous module outputs in the working directory are
replaced.

Step 2. Run MVL (linear regression)
-----------------------------------

.. code-block:: shell

   checkml --csv_name "checkml_example.csv" --names "Name" --y "Target_values"

This runs the complete evaluation and creates the PDF automatically. It is
equivalent to:

.. code-block:: shell

   robert --checkml --csv_name "checkml_example.csv" --names "Name" --y "Target_values"

For scripts and Jupyter notebooks, use ``from checkml import checkml``
and call ``checkml(...)`` with keyword arguments; see :doc:`checkml_python`.

Step 3. Use other algorithms with their hyperparameters
-------------------------------------------------------

To use a model with its scikit-learn defaults, select one algorithm directly:

.. code-block:: shell

   checkml --csv_name "input.csv" --names Label --y "NddG≠" --model NN

Brackets are optional: ``--model NN`` and ``--model "[NN]"`` select the same
model. Supported shortcuts are ``MVL``, ``NN``, ``RF``, ``GB``, ``GP``, ``ADAB``,
``RIDGE`` and ``LOGISTIC``; exact scikit-learn class names are also accepted.
For classification, add ``--type clas`` and choose a classifier-compatible model.
This evaluates the selected estimator without a hyperparameter search.
Unrecognized options, invalid model names and multiple-model selections fail
with an error instead of silently evaluating MVL.

For a random forest, pass the separate ``rf_params.csv`` file containing the
estimator and its settings:

.. code-block:: shell

   checkml --csv_name "checkml_example.csv" --names "Name" --y "Target_values" --model_params "rf_params.csv"

See the :ref:`CSV format and examples <checkml-hyperparameters-csv>`
in the Python guide.
For other algorithms, replace the model class and settings in that file with
those of your model. Use ``--model_params`` for this; ``--eval_model RF`` does
not select a random forest.

Alternatively, load your own trusted saved scikit-learn estimator; CheckML
reads its hyperparameters and refits the model for evaluation:

.. code-block:: shell

   checkml --csv_name "checkml_example.csv" --names "Name" --y "Target_values" --model_file "my_model.joblib"

For classification, use a classification dataset, set the model row in
``classifier_params.csv`` to a classifier such as ``RandomForestClassifier``,
and pass ``--type clas``:

.. code-block:: shell

   checkml --csv_name "classification.csv" --names "Name" --y "Class" --type clas --model_params "classifier_params.csv"

Step 4. Open the report
-----------------------

After the command completes, open ``CheckML_report.pdf`` and its matching
``CheckML_report_methods.docx`` in your working directory. Complete the
Word report's author fields before using its sections in Supporting Information.

Section G uses the recorded CheckML command and retains model and evaluation
options needed to repeat the run. If no command was recorded (for example, for
a Python API call), the report reconstructs it from the archived settings and
lists any model configuration files that must accompany the input CSV.
The module folders contain the evaluation data, logs, and figures:
When a custom hyperparameter CSV or saved model file is used, it is also listed
in the publication checklist. CheckML copies an accessible file beside the report
and uses its local filename in the reproduction command, so the file can be
shared and downloaded with the PDF, methods document, and input dataset.
Custom cross-validation folds or repetitions, any random seed other than the
standard ``--seed 0``, and non-standard test splits retain the analyses but show
calibrated scores and sub-scores as ``N/A``. The standard protocol uses 10-times
repeated 5-fold CV and an EVEN partition for regression or STRATIFIED partition
for classification (selected automatically by ``--split auto``). The report
explains which user-defined setting differs from the standard protocol.

The flawed-model chart always includes a separately calculated, unscored linear
baseline on its right: MVL for regression or logistic regression for classification.
This comparison is also included for linear models and models screened by ROBERT.
The baseline never contributes to the flawed-test penalty. When the evaluated
model is MVL itself, its measured baseline bar is grey, labeled ``N/A``, and
produces no baseline-comparison warning. Other estimators can receive warnings
when their performance is comparable to or worse than the MVL baseline.


.. code-block:: text

   evaluation_folder/
   |-- checkml_example.csv
   |-- rf_params.csv                 (if using a hyperparameters CSV)
   |-- CHECKML/
   |-- CURATE/
   |-- GENERATE/
   |-- VERIFY/
   |-- PREDICT/
   |-- CheckML_report.pdf       <- Open this report
   `-- CheckML_report_methods.docx
