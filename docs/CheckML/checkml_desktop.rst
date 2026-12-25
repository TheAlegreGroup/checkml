2. Offline executable (desktop interface)
=========================================

.. include:: _checkml_example.rstinc

Step 1. Download and open the application
-----------------------------------------

Download the installer for your operating system from the
`easyROB releases <easyrob-checkml-release_>`_. Follow the installation
instructions on that page, then open the installed application. The installer
prepares its runtime, so initial setup may require an internet connection and
take a few minutes. Once installed, evaluations run locally.

.. _easyrob-checkml-release: https://github.com/MiguelMartzFdez/easyROB/releases/tag/v.2.2.0

.. Maintainer note: replace easyrob-checkml-release after the easyROB repository
   migrates from MiguelMartzFdez to the TheAlegreGroup organization.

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

.. note::

   **Optional launch for better compatibility:** if you have problems opening
   the installed executable, you can also start the interface from a terminal
   using a Python/conda installation of ``checkml[desktop]``. Activating that environment
   first helps load the expected libraries and can improve compatibility.
   See :ref:`Open the desktop interface from the terminal <checkml-open-interface>`
   for the setup and command.

Step 2. Load the example and choose the model
---------------------------------------------

Under **Input CSV**, choose ``checkml_example.csv``. Select ``Target_values``
as the target, ``Name`` as the name column, and regression as the prediction
type. Leave **External test CSV** empty for this example: the input already
contains the points to be split by CheckML.

In **MODEL TO CHECKML**, select default MVL for linear regression. To evaluate
the random forest instead, select **From a hyperparameters CSV (param,value)**
and choose ``rf_params.csv``. You can also select a scikit-learn estimator and
fill in its hyperparameters directly.

Step 3. Run and view the PDF
----------------------------

Press **Run CheckML**, follow the process log, then open **Results** after the
run finishes. Open the generated PDF and save a copy with the input CSV.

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
                      Results -> PDF report
