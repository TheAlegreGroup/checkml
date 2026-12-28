Installation
============

Use Python 3.14 in a fresh environment:

.. code-block:: shell

   conda create -n checkml -y python=3.14
   conda activate checkml
   python -m pip install checkml

The environment provides terminal and Python API evaluation. To add the optional
desktop interface after activating it, run:

.. code-block:: shell

   python -m pip install "checkml[desktop]"
   checkml

If you are new to Python environments, follow :doc:`users_no_python`.

Conda environment file (optional)
----------------------------------

Download :download:`env_checkml.yaml <../environment/env_checkml.yaml>` from the
CheckML repository. Open an Anaconda Prompt (Windows) or terminal (macOS/Linux)
in the folder containing the downloaded file, then run:

.. code-block:: shell

   conda env create -f env_checkml.yaml
   conda activate checkml

The environment provides terminal and Python API evaluation. To add the optional
desktop interface after activating it, run:

.. code-block:: shell

   python -m pip install "checkml[desktop]"
   checkml

Update the program
------------------

With your CheckML environment active, run:

.. code-block:: shell

   python -m pip install --upgrade checkml

For the optional desktop interface, use
``python -m pip install --upgrade "checkml[desktop]"`` instead.
