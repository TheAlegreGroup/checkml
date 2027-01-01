Development and releases
========================

The `contributor guide <https://github.com/TheAlegreGroup/checkml/blob/main/CONTRIBUTING.md>`_
describes the independent CircleCI suite, dependency ownership, Read the Docs
setup, and automatic PyPI publishing. The GitHub repository contains the tests
and all PDF/Word rendering implementations.

Release order for the initial split: ROBERT 2.4.0, CheckML 0.1, then the server.

Build the documentation locally
-------------------------------

Activate your Python environment and open a terminal in the ``docs`` folder.
Install the documentation dependencies once:

.. code-block:: shell

   python -m pip install -r requirements.txt

On Windows, ``.\make.bat setup`` runs this installation command for you using
the active Python environment. Run it again if the documentation requirements
change or an extension is missing. Read the Docs installs these requirements
automatically for hosted builds.

On Windows, build the HTML using the supplied ``make.bat``. In PowerShell, run:

.. code-block:: powershell

   .\make.bat html
   Start-Process .\_build\html\index.html

Run ``.\make.bat html`` again after editing the sources. To remove the generated
output and build from scratch, run ``.\make.bat clean`` first. The command
``.\make.bat clear`` is also accepted as an alias for ``clean``. In an Anaconda
Prompt or Command Prompt, the equivalent commands are ``make html`` and
``make clean`` (or ``make clear``).

On other systems, invoke Sphinx directly from the ``docs`` folder:

.. code-block:: shell

   python -m sphinx -M html . _build

To update the hosted documentation, commit and push the source files to the
branch configured in Read the Docs. Its build uses ``.readthedocs.yaml``;
the locally generated ``_build`` folder does not need to be committed.
