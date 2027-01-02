Users with no Python experience
===============================

The easiest way to evaluate a model without installing Python is the
:doc:`CheckML web interface <CheckML/checkml_web>`. To keep the evaluation on
your own computer, install CheckML in a separate environment using the steps
below. Once installed, the optional desktop interface can be used without
writing Python code.

Install an environment manager
------------------------------

Install `Anaconda <https://www.anaconda.com/download>`_ or
`Miniconda <https://docs.anaconda.com/miniconda/>`_ for your operating system.
Open **Anaconda Prompt** on Windows, or a terminal on macOS/Linux where the
``conda`` command is available.

Download the environment file
-----------------------------

Save :download:`env_checkml.yaml <../environment/env_checkml.yaml>` to a folder
on your computer. In the prompt or terminal, move to that folder with ``cd``.
For example, if it is in your Downloads folder:

.. code-block:: shell

   cd "path/to/Downloads"

Replace the example path with the actual folder. Quotation marks allow paths
that contain spaces.

Create and activate the environment
-----------------------------------

Run the following commands one at a time:

.. code-block:: shell

   conda env create -f env_checkml.yaml
   conda activate checkml

The environment file installs Python and CheckML together. Installation can
take a few minutes. In a new prompt or terminal, run ``conda activate checkml``
again before using the program; you do not need to recreate the environment.

Open the desktop interface
--------------------------

With the environment active, install the optional interface and launch it:

.. code-block:: shell

   python -m pip install "checkml[desktop]"
   checkml

Follow the :doc:`desktop guide <CheckML/checkml_desktop>` to choose the dataset,
target, names and model. The :doc:`database guide <CheckML/checkml_database>`
explains how to prepare the CSV file. You can also use the
:doc:`command line <CheckML/checkml_command_line>` in the same environment.

Update CheckML
--------------

Activate the environment and run:

.. code-block:: shell

   python -m pip install --upgrade "checkml[desktop]"

See :doc:`installation` for the shorter pip installation instructions and
details about PDF rendering.
