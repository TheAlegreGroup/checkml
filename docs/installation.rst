Installation
============

Use Python 3.12 or 3.13 in a fresh environment::

   pip install checkml
   checkml --version
   checkml --help

CheckML 0.1 requires ROBERT 2.4.0. Only its minimal scientific/reporting
dependencies are installed; training, chemistry and desktop packages are optional.
To open the desktop interface, install ``pip install 'checkml[desktop]'``.

Conda environment file (recommended)
-------------------------------------

Download :download:`env_checkml.yaml <../environment/env_checkml.yaml>` from the
CheckML repository. Open an Anaconda Prompt (Windows) or terminal (macOS/Linux)
in the folder containing the downloaded file, then run:

.. code-block:: shell

   conda env create -f env_checkml.yaml
   conda activate checkml
   checkml --version
   checkml --help

From a CheckML source checkout, use
``conda env create -f environment/env_checkml.yaml`` instead.
The file installs Python 3.12, CheckML and the native GLib/Pango libraries and
fonts required for PDF reports. The pip section installs only ``checkml``;
ROBERT and its shared scientific dependencies are resolved automatically.

The environment provides terminal and Python API evaluation. To add the optional
desktop interface after activating it, run:

.. code-block:: shell

   pip install "checkml[desktop]"
   checkml

Manual installation and PDF system libraries
--------------------------------------------

WeasyPrint needs Pango and related native libraries. With conda, a portable
installation path is::

   conda create -n checkml python=3.12
   conda activate checkml
   conda install -c conda-forge pango glib
   pip install checkml

On Ubuntu, install ``libpango-1.0-0``, ``libpangoft2-1.0-0``,
``libharfbuzz-subset0`` and ``fonts-dejavu-core``. Follow the
`WeasyPrint installation guide <https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#installation>`_
for operating-system-specific setup. These are native rendering libraries,
not extra Python package dependencies.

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
