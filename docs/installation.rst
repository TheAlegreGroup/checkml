Installation
============

Use Python 3.12 or 3.13 in a fresh environment::

   pip install checkml
   checkml --version
   checkml --help

CheckML 0.1 requires ROBERT 2.4.0. Only its minimal scientific/reporting
dependencies are installed; training, chemistry and desktop packages are optional.
To open the desktop interface, install ``pip install 'checkml[desktop]'``.

PDF system libraries
--------------------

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
