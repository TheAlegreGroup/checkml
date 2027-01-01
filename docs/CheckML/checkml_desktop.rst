Offline executable (desktop interface)
======================================

Step 1. Download and open the application
-----------------------------------------

Download the installer for your operating system from the
`easyROB releases <easyrob-checkml-release_>`_. Follow the installation
instructions on that page, then open the installed application. The installer
prepares its runtime, so initial setup may require an internet connection and
take a few minutes. Once installed, evaluations run locally.

.. _easyrob-checkml-release: https://github.com/TheAlegreGroup/easyROB/releases/tag/v.2.2.0

.. list-table:: Choose the installer for your system
   :header-rows: 1
   :widths: 25 25 50

   * - System
     - Package
     - Open after installation
   * - Windows
     - ``.exe``
     - The application shortcut or Start menu entry
   * - macOS
     - ``.dmg``
     - The application in Applications
   * - Linux (Debian/Ubuntu)
     - ``.deb``
     - The application in the applications menu

In easyROB, select **CheckML** in the sidebar. If you opened the dedicated
CheckML application, it opens directly in the CheckML workspace.

Open the desktop interface from the terminal
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

You can also install and open the desktop interface from an Anaconda Prompt
(Windows) or terminal (macOS/Linux). First activate the Python environment
prepared in :doc:`../installation`. For the supplied conda environment, run:

.. code-block:: shell

   conda activate checkml

Install the optional desktop dependencies, then launch the interface:

.. code-block:: shell

   python -m pip install "checkml[desktop]"
   checkml

Run ``checkml`` **without arguments** to open the desktop interface. Install
the desktop dependencies only once; on subsequent launches, activate the same
environment and run ``checkml``. Starting from an activated environment can
also help if the installed executable has problems loading its libraries.

Step 2. Load the example and choose the model
---------------------------------------------

Under **Input CSV**, choose :download:`checkml_example.csv (complete dataset, 37 rows)<examples/checkml_example.csv>`.
Select ``Target_values`` as the target, ``Name`` as the name column, and regression as the prediction
type. Leave **External test CSV** empty for this example: the input already
contains the points to be split by CheckML.

.. csv-table:: Example dataset: checkml_example.csv (preview)
   :header: "Name", "Target_values", "x2", "x5"
   :widths: 15, 25, 30, 30

   "1", "1.854766065", "110.9270401", "89.87553406"
   "2", "2.034511341", "110.6553116", "78.65235138"
   "3", "0.860667495", "112.0635071", "88.85021973"

.. include:: _user_partition_example.rstinc

For this partition example, select ``checkml_example_user_partition.csv`` under
**Input CSV**, keep the same target, name, and prediction type, and leave
**External test CSV** empty.

.. include:: _smiles_example.rstinc

In **MODEL TO CHECKML**, select default MVL for linear regression. To evaluate
the random forest instead, select **From a hyperparameters CSV (param,value)**
and choose :download:`rf_params.csv <examples/rf_params.csv>`. You can also select a scikit-learn estimator and
fill in its hyperparameters directly.

Step 3. Run and view the PDF
----------------------------

Press **Run CheckML**, follow the process log, then open **Results** after the
run finishes. The PDF and matching DOCX methods document are generated in the
working directory used for the evaluation. Complete the highlighted methods
prompts and retain the evaluated input CSV and hyperparameter CSV when used.
Submit these files with the publication ESI as explained in :doc:`esi_files`.

.. code-block:: text

   CheckML
     Input CSV          checkml_example.csv
     Target             Target_values
     Name               Name
     Prediction type    Regression
     Model source       Default MVL / Hyperparameters CSV: rf_params.csv
                              |
                         Run CheckML
                              |
                        Downloads -> PDF report, DOCX methods
