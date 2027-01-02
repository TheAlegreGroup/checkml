Files for ESI
=============

After a CheckML evaluation, we suggest researchers to include the evaluation files
in the **Electronic Supporting Information (ESI)**
of their publications. Readers and reviewers will have easy access to the methods, the diagnostic
results and the inputs together to understand and repeat the evaluation.

.. figure:: images/esi_files.svg
   :alt: Run a CheckML evaluation to generate a PDF report and a Word methods document. Keep the evaluated dataset CSV and, when used, the hyperparameters CSV. Complete the methods document and upload these files together to the publication ESI.
   :width: 800
   :align: center

Files to upload to the ESI
--------------------------

* **Word methods document (DOCX):** complete all applicable yellow-highlighted
  prompts, including descriptor generation, feature selection, tuning, warnings
  and split diagnostics. These parts are typically included within ESI material and
  should not require much extra time to complete.
* **PDF report:** submit the complete CheckML report, including the underlying
  metrics, plots, warnings and evaluation settings.
* **Dataset (CSV):** submit the exact dataset evaluated by CheckML, with names,
  target values and the final descriptors. Retain partition information when
  evaluating a user-defined split.
* **Hyperparameters (CSV), when used:** submit the configuration file supplied
  for the evaluation. If you did not use this file, it is not an additional
  required input; the PDF records the evaluated model and its settings.

Where to find the files
-----------------------

**Offline execution (desktop, Python or command line):** the PDF and DOCX are
generated in the working directory used for the evaluation. Standalone CheckML
creates ``CheckML_report.pdf`` and ``CheckML_report_methods.docx``. Reports
produced within ROBERT keep the corresponding model-specific filenames, with
one matching ``*_methods.docx`` for each PDF. Keep the evaluated input CSV and
the hyperparameter CSV (if any), if used, alongside the reports.

**Web interface:** download the PDF and DOCX from the results on the web server.
Also retain the dataset CSV and any hyperparameter CSV (if any) that you uploaded; these
are inputs to submit with the downloaded reports. Download the files promptly,
as explained in :doc:`checkml_privacy`.
