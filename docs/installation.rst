Installation
============

Use Python 3.14 in a fresh environment compatible with the ROBERT backend::

   pip install checkml
   checkml --version
   checkml -h

CheckML 0.1 requires ROBERT 2.4.0. Only its minimal scientific/reporting
dependencies are installed; training, chemistry and desktop packages are optional.
To open the desktop interface, install ``pip install 'checkml[desktop]'``.

Conda environment file (optional)
----------------------------------

Download :download:`env_checkml.yaml <../environment/env_checkml.yaml>` from the
CheckML repository. Open an Anaconda Prompt (Windows) or terminal (macOS/Linux)
in the folder containing the downloaded file, then run:

.. code-block:: shell

   conda env create -f env_checkml.yaml
   conda activate checkml
   checkml --version
   checkml -h

From a CheckML source checkout, use
``conda env create -f environment/env_checkml.yaml`` instead.
The file installs Python 3.14 and CheckML. PDF rendering libraries and report
fonts are supplied through pip. The pip section installs only ``checkml``;
ROBERT and its shared scientific dependencies are resolved automatically.

The environment provides terminal and Python API evaluation. To add the optional
desktop interface after activating it, run:

.. code-block:: shell

   pip install "checkml[desktop]"
   checkml

PDF rendering on Windows, macOS and Linux
-----------------------------------------

The standard pip installation includes ReportLab, PyMuPDF and the fonts used by
the report. Current CheckML and ROBERT workflows use the same PDF renderer;
no separate ``conda install -c conda-forge pango glib`` command or GTK installation
is needed. The optional desktop interface and AQME chemistry integrations have
their own installation requirements.

Historical releases that render HTML with WeasyPrint still need their original
Pango/GLib libraries. Install those releases in separate environments when
reproducing older evaluations.

Python and terminal use
-----------------------

.. code-block:: python

   from checkml import checkml
   evaluation = checkml(csv_name="final.csv", names="Name", y="Target_values")

.. code-block:: shell

   checkml --csv_name final.csv --names Name --y Target_values

``python -m checkml`` remains available. Import the Python API with
``from checkml import checkml``. The ROBERT CLI command ``robert --checkml``
also delegates to this installed package.
