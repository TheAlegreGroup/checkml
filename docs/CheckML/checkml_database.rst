Prepare a dataset for CheckML
=============================

Columns included
++++++++++++++++

Before using CheckML to evaluate a model, prepare a tabular dataset with one
row per compound or data point. Include the following required columns:

* **Names or IDs**: one column with a unique name or identifier for each row.
* **Target (y values)**: one column with the target values.
* **Descriptors (X values)**: one column for each descriptor used by the model.

Optional **SMILES** or **SMILES_SUFFIX** columns (any capitalization) retain
chemical information for molecule traceability. One or more are allowed, and
they are automatically ignored as model inputs and do not count as descriptors.
Keep the required name/ID and target columns as well.

An optional **Set** column defines your own train/test partition. CheckML
recognizes it automatically and excludes it from the descriptors, as shown
in the downloadable example below.

CheckML stops with a corrective message when names/IDs are duplicated, or when
the name/ID, target, or descriptor columns contain missing, empty, or whitespace-only
values. Each row needs its own ID, including replicate experiments. Numeric IDs
such as ``1``, ``01``, and ``1.0`` count as the same identifier.

Repeated descriptor rows are allowed, with either equal or different target
values, provided their IDs are unique. Optional Set and SMILES metadata may
contain missing or blank cells. In the Set column, mark held-out rows as
``Test`` and leave other cells blank if desired; those other rows are used for CV.
In the online interface, checks that depend on the selected name/ID and target
columns appear in Step 2, after the column roles have been selected.

.. |br| raw:: html

   <br />

.. warning::
  During testing, we found that some users wanted to include additional columns
  that were not used by the model, such as unused descriptors or extra metadata.
  However, these columns were sometimes inadvertently included by the user in the evaluation
  rather than excluded using the initially available "Ignore" option, leading to
  misleading CheckML scores. Similarly, requiring other researchers to manually
  exclude unused descriptors also increases the potential for reproducibility errors.
  |br|
  For these reasons, we decided to **accept only the minimum data required to evaluate
  a model, plus the optional Set and SMILES metadata described here.** This standardized format allows users to include the input CSV directly
  in the Supporting Information alongside the CheckML PDF report.

Download :download:`checkml_example.csv (complete dataset, 37 rows)
<examples/checkml_example.csv>` for an example using CheckML's standard automatic
partition:

.. csv-table:: Example dataset: checkml_example.csv (preview)
   :header: "Name", "Target_values", "x2", "x5"
   :widths: 15, 25, 30, 30

   "1", "1.854766065", "110.9270401", "89.87553406"
   "2", "2.034511341", "110.6553116", "78.65235138"
   "3", "0.860667495", "112.0635071", "88.85021973"

.. include:: _user_partition_example.rstinc

The name, target, and descriptor column names above are illustrative, and their
order does not affect the results. Use the column names expected by the model
you are evaluating. Keep the optional partition column named ``Set``.

.. include:: _smiles_example.rstinc

|br|

Data points included and user-defined data splits
+++++++++++++++++++++++++++++++++++++++++++++++++

CheckML provides scores for both its standard automatic partition and user-defined
test partitions. Omit the ``Set`` column to use the standard partition, or include
it as shown above to evaluate your own test set.

By default, CheckML uses a standardized and systematic data-splitting strategy to
evaluate models. This avoids potential inconsistencies caused by small differences
in data partitioning, which can have a substantial impact on model evaluation,
particularly for small datasets.

CSV files produced by ROBERT (e.g. ``*_db.csv``) already contain a ``Set`` column;
you can remove it if you prefer CheckML's standard automatic partition.

The input dataset provided to CheckML should therefore contain all data points
used to train, validate, and test the original model. For example:

.. csv-table::
   :header-rows: 1

   "Original model split","Data points to include in CheckML"
   "80 training + 20 test","All 100 data points"
   "80 training + 20 validation + 20 test","All 120 data points"

For more information, see :doc:`overview` and :doc:`protocols`.
