Command line (offline)
======================

Step 1. Activate the environment and open a working directory
-------------------------------------------------------------

Install CheckML as described in
:doc:`CheckML installation guide <../installation>`. Activate that environment in an Anaconda Prompt
(Windows) or terminal (macOS/Linux). For the environment named ``checkml``:

.. code-block:: shell

   conda activate checkml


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

**Run an evaluation directly from the terminal**

Create an empty folder for this evaluation and put the :download:`checkml_example.csv (complete dataset, 37 rows)<examples/checkml_example.csv>`
file there. Open your terminal in that folder. Use a different folder for each run
you want to keep, since previous module outputs in the working directory are
replaced.

.. include:: _user_partition_example.rstinc

To evaluate this partition, replace ``checkml_example.csv`` with
``checkml_example_user_partition.csv`` in the commands below. Keep the same
name and target options; no additional split options are needed.

.. include:: _smiles_example.rstinc

Step 2a. Run MVL (linear regression)
------------------------------------

.. code-block:: shell

   checkml --csv_name "checkml_example.csv" --names "Name" --y "Target_values"

This runs the complete evaluation and creates the PDF and DOCX reports automatically.

Step 2b. Use other algorithms with their hyperparameters
--------------------------------------------------------

To use a model with its scikit-learn defaults, select one algorithm directly:

.. code-block:: shell

   checkml --csv_name "input.csv" --names Label --y "NddG≠" --model NN

Brackets are optional: ``--model NN`` and ``--model "[NN]"`` select the same
model. Supported shortcuts are ``MVL``, ``NN``, ``RF``, ``GB``, ``GP``, ``ADAB``,
``RIDGE`` and ``LOGISTIC``; exact scikit-learn class names are also accepted.
For classification, add ``--type clas`` and choose a classifier-compatible model.
This evaluates the selected estimator without a hyperparameter search.

For a model with custom hyperparameters, pass the separate :download:`rf_params.csv <examples/rf_params.csv>`
file containing the estimator and its settings:

.. code-block:: shell

   checkml --csv_name "checkml_example.csv" --names "Name" --y "Target_values" --model_params "rf_params.csv"

See the :ref:`CSV format and examples <checkml-hyperparameters-csv>`
in the Python guide.

Alternatively, load your own trusted saved scikit-learn estimator; CheckML
reads its hyperparameters and refits the model for evaluation:

.. code-block:: shell

   checkml --csv_name "checkml_example.csv" --names "Name" --y "Target_values" --model_file "my_model.joblib"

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
