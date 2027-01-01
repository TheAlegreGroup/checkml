Web interface
=============

Step 1. Connect to the server
-----------------------------

Open the `CheckML web server <https://www.checkml.org>`_
in your browser. Wait for the application to finish loading before uploading
files. Keep the page open while the evaluation runs. No local Python
installation is needed.

Before uploading files, read the :doc:`data privacy notice <checkml_privacy>`.

.. code-block:: text

   Open www.checkml.org -> Wait for the interface -> Upload your CSV

Step 2. Upload and confirm the dataset
--------------------------------------

#. Download :download:`checkml_example.csv (complete dataset, 37 rows)
   <examples/checkml_example.csv>` and save it to your computer.

.. csv-table:: Example dataset: checkml_example.csv (preview)
   :header: "Name", "Target_values", "x2", "x5"
   :widths: 15, 25, 30, 30

   "1", "1.854766065", "110.9270401", "89.87553406"
   "2", "2.034511341", "110.6553116", "78.65235138"
   "3", "0.860667495", "112.0635071", "88.85021973"

.. include:: _user_partition_example.rstinc

Upload either example as the dataset in the following steps.

For your own model, include all original training, validation, and test points,
and only the name, target, and descriptors used by that model. Optionally,
include ``Set`` to define your own partition and SMILES columns for molecule
traceability, as described below. See
:doc:`checkml_database` for the complete dataset requirements.

.. include:: _smiles_example.rstinc

#. In the web interface, in **1 · Dataset**, use the dataset upload control to select the saved
   file. Wait for the upload to finish.
#. Under **Dataset checks**, read and confirm the final descriptor count and
   complete dataset statements.
#. Acknowledge that the evaluation generates PDF and DOCX reports. Including both
   reports and the CSV dataset with your published model in the Supporting
   Information is recommended.
#. In **2 · Evaluation setup**, explicitly select the target and name/ID
   columns and the problem type as shown below. All three choices start empty.
#. Read the status at the bottom of **2 · Evaluation setup**. Correct any errors
   or confirm an intended problem type when a warning appears. A green check
   indicates that the selected columns and problem type passed the input checks.

.. list-table:: Worked example: evaluation setup
   :header-rows: 1
   :widths: 40 60

   * - Field in the web interface
     - Select
   * - Target column
     - ``Target_values``
   * - Name / ID column
     - ``Name``
   * - Problem type
     - Regression

Step 3. Configure the model
---------------------------

For a first evaluation, select **Multivariate linear model (MVL)**. No
hyperparameters file is required for this linear regression model.

For other scikit-learn models, either select the estimator and enter its
hyperparameters in the interactive table, or choose **From a hyperparameters
CSV**, download :download:`rf_params.csv <examples/rf_params.csv>`, and upload
the saved file. This example selects
``RandomForestRegressor`` with 200 trees, a maximum depth of 5, and a random
seed of 0. The :ref:`hyperparameters CSV example <checkml-hyperparameters-csv>`
in the Python guide shows its contents and formatting rules.

.. note::

   Saved pickle/joblib uploads are disabled by default on public Spaces because
   loading them can execute code. Use the hyperparameters CSV route there.

Step 4. Evaluate and download the report
----------------------------------------

Press **Evaluate model**. The evaluation may take a few minutes depending on
the dataset and model. When it finishes, inspect the scores and warnings in
**Results**, under **Diagnosis**. Open **PDF report** to view the report, or
**Downloads** to save the PDF, editable Word methods report (``*_methods.docx``)
and result ZIP. Figures are included in the report and downloads.

Complete **Dataset and report availability** with the storage/access locations
for the exact evaluated CSV and resulting PDF. Submit the downloaded PDF,
completed DOCX methods document, evaluated dataset CSV and hyperparameter CSV
when used with the publication ESI. See :doc:`esi_files` for the file checklist.

.. code-block:: text

   checkml_example.csv + MVL (or rf_params.csv)
                         |
                   Evaluate model
                         |
                   Scores and warnings
                         |
      Downloads -> PDF report, DOCX methods
