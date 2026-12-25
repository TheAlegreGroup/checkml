Improving model quality and scores
==================================

Start with the warnings in your CheckML PDF. Whenever possible, address the
underlying issues before evaluating the model again. The
`List of warnings <score.html#list-of-warnings>`_ explains each warning and
recommends actions, such as checking data quality, collecting more representative
data, or reducing model complexity.

You can also use **ROBERT** to search for potentially more robust models with
minimal manual setup. ROBERT automates data curation, descriptor selection,
model screening, validation, and CheckML reporting. It trains new candidate
models from your dataset; you do not need to supply your existing fitted model.

.. figure:: images/improving_models.svg
   :alt: Start with the descriptors used by your current model or a larger pool of relevant descriptors. ROBERT curates the data, selects descriptors and screens models, validates predictions, and produces CheckML reports for review.
   :width: 900
   :align: center

   Two ways to start, followed by the same automated ROBERT workflow.

1. Prepare your dataset
-----------------------

Create a CSV with **one row per sample**, a **name/ID column**, a **target column**
(the property or class to predict), and **descriptor columns** (the input
variables). You have two options:

* **Use your current descriptors.** Start with the same dataset and descriptors
  used by your existing model. ROBERT will screen alternative models and
  settings, with automatic descriptor selection.
* **Supply a larger descriptor pool.** Add other relevant descriptors to the
  same samples. ROBERT will automatically curate the data and select descriptor
  subsets for the models. You do not need to choose the final subset yourself.
  Extra descriptors should be available when predicting new samples and must
  not be calculated from the target values.

For a first try, download :download:`checkml_example.csv <examples/checkml_example.csv>`.
Its name column is ``Name``, its target is ``Target_values``, and its descriptors
are ``x2`` and ``x5``. Use the complete downloaded file, rather than a few example
rows. For your own CSV, see the `ROBERT database guide <https://robert.readthedocs.io/en/latest/Modules/database.html>`_.

.. note::

   A larger descriptor pool is an input for **ROBERT's model search**. When
   evaluating a particular model separately in CheckML, include only the
   descriptors that model actually uses, as explained in :doc:`checkml_database`.

2. Install ROBERT and run the full workflow
-------------------------------------------

Choose the route you prefer. Both run **CURATE → GENERATE → VERIFY → PREDICT → REPORT**.
Use a new working folder for each run to keep earlier results.

.. tab-set::

   .. tab-item:: Click through easyROB

      **No command lines needed for the workflow.** Use **easyROB**, ROBERT's
      graphical interface.

      1. Follow the :doc:`easyROB installation and launch guide <checkml_desktop>`.
         It provides standalone downloads and instructions for launching an
         installed copy. Use the full easyROB application to run ROBERT workflows.
      2. Open the **ROBERT** panel and use **Select Input CSV File** to choose
         your CSV.
      3. Set **Select Target Column (y)** and **Select name column**. With the
         example file, choose ``Target_values`` and ``Name``.
      4. Set **Prediction Type** to **Regression** for a numerical property or
         **Classification** for class labels. The example uses regression.
      5. Under **What do you want to run?**, keep **Full Workflow**. Leave the
         remaining settings at their defaults and click **Run ROBERT**.

      The :doc:`easyROB guide <checkml_desktop>` includes an interface screenshot
      and links to video tutorials.

   .. tab-item:: Run one command

      1. Follow the `ROBERT installation guide <https://robert.readthedocs.io/en/latest/Install/installation.html>`_.
         It explains how to install the program and PDF-report dependencies.
      2. Open an Anaconda Prompt (Windows) or terminal (macOS/Linux), activate
         ROBERT, and move to the folder containing your CSV:

         .. code-block:: shell

            conda activate robert
            cd "path/to/your/new-run-folder"

      3. Run the full workflow with just the CSV name and the two column names:

         .. code-block:: shell

            robert --csv_name "checkml_example.csv" --y "Target_values" --names "Name"

         Replace the filename and column names with yours. For classification,
         add ``--type clas`` to the same command.

3. Review the new CheckML reports
---------------------------------

When the workflow finishes, open the **CheckML PDF in the run folder**. ROBERT
places the selected model's report there; reports for the screened model families
and descriptor-selection variants are kept in ``REPORT_models``.

Compare the scores, predictive metrics, and warnings with your original report.
For a meaningful comparison, use the same samples and the standard evaluation
protocol. For regression, review interpolation and boundary robustness together,
according to how you intend to use the model; classification reports provide
the interpolation score.

ROBERT may find a better model, but higher scores are not guaranteed. Some
warnings require better or more representative data rather than another
algorithm. Follow the
`warning recommendations <score.html#list-of-warnings>`_ when deciding what to
change next, and avoid repeatedly tuning choices against the held-out test
results.
