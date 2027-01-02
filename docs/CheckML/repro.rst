.. robert-repro-start

Reproducibility and Transparency
--------------------------------

Overview
++++++++

CheckML and ROBERT aim to improve the reproducibility and transparency of chemical
machine-learning protocols. Readers need both the evaluation results and enough
information about the data, model and development choices to understand and
repeat the work.

The **second page of the PDF report** records the evaluation setup, model and
hyperparameters. The report's reproducibility information records the programs,
versions and commands needed to repeat the evaluation. The matching **Word
methods document** records the selection and tuning history and asks authors
to complete relevant warning and split-diagnostic assessments. Automatically
recorded settings do not establish that earlier model development avoided
data leakage; authors must describe those decisions explicitly.

Submit the **complete PDF report, completed DOCX methods document, exact evaluated
dataset CSV and hyperparameter CSV when used** with the publication's Electronic
Supporting Information. Offline evaluations generate the PDF and DOCX in the
working directory; web users download them from the server and retain their
uploaded inputs. See :doc:`esi_files` for the submission checklist and
:doc:`checkml_data_leakage` for development-history guidance. Retain the software
environment, commands and runtime records as well when reproducing a run.

* `Best practices in ML for chemistry <https://www.nature.com/articles/s41557-021-00716-z>`__
* `Artificial intelligence faces reproducibility crisis <https://www.science.org/doi/10.1126/science.359.6377.725>`__

Numerical reproducibility
+++++++++++++++++++++++++

**Fixed random seeds help reproduce a model, but the numerical environment
also matters.** ROBERT and CheckML combine several safeguards to improve
repeatability. The optional reference-kernel setting adds more control when
comparing compatible OpenBLAS installations.

.. image:: images/reproducibility_controls.svg
   :alt: Both routes require the same input data, model settings, and software versions. Automatic safeguards improve repeatability within an environment. An optional common OpenBLAS kernel reduces differences from CPU kernel selection. Different builds and architectures can still change results.
   :width: 800
   :align: center

What happens automatically
~~~~~~~~~~~~~~~~~~~~~~~~~~

These safeguards apply to the scientific machine-learning workflows, including
command line, Python, and Jupyter use. Most users can start with these defaults.

.. list-table:: Safeguards built into ROBERT and CheckML
   :header-rows: 1
   :widths: 32 68
   :class: checkml-warning-table

   * - Measure
     - How it helps
   * - Fixed seeds and consistent data ordering
     - Data splitting, CV procedures, and supported estimators use predefined
       seeds. Rows and descriptors are ordered consistently to reduce dependence
       on the order of the input CSV. The default model seed is ``0``.
   * - One numerical thread
     - Supported BLAS/OpenMP libraries are limited to one thread during the
       workflow, including when numerical libraries were already loaded in a
       notebook. This complements the limit on joblib workers.
   * - Repeatable plotting
     - SHAP plot jitter uses a seeded random-number generator. Plot styles are
       isolated from earlier runs and notebook settings.
   * - Warnings for custom model settings
     - Explicit ``random_state=None``, random-number-generator objects, and
       parallel estimator settings are preserved. Warnings explain when those
       settings can weaken repeatability.
   * - A record of the actual runtime
     - Module output folders contain ``reproducibility.json``: the source and
       input fingerprints, software versions, seed, loaded numerical libraries,
       thread counts, and any requested reference kernel.

The numerical thread limits and plot styles are scoped to the workflow; the
caller's settings are restored afterward. Concurrent scientific workflows in
one Python process are serialized because these resources are shared. Separate
processes can still run independently.

What users should keep fixed
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

For a repeat evaluation, use the same input data, descriptors, estimator,
hyperparameters, ROBERT source version, and dependency versions. For custom
scikit-learn models, use an **integer** ``random_state`` and prefer ``n_jobs=1``
where supported. This also applies to model objects and saved models.

For example:

.. code-block:: python

   from checkml import checkml
   from sklearn.ensemble import RandomForestRegressor

   model = RandomForestRegressor(
       n_estimators=200,
       max_depth=5,
       random_state=0,
       n_jobs=1,
   )
   checkml(
       csv_name="checkml_example.csv",
       names="Name",
       y="Target_values",
       seed=0,
       model_obj=model,
   )

Download :download:`checkml_example.csv <examples/checkml_example.csv>` to run
this example. See the :doc:`Python guide <checkml_python>` for other model inputs.

.. important::

   ``seed=0`` does not override an explicit ``random_state=None`` inside a custom
   model. ``None`` leaves that estimator's randomness uncontrolled. Set the
   estimator's ``random_state`` to an integer as in the example above.

Optional: select a common OpenBLAS kernel
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

OpenBLAS can choose different optimized calculation routines for different CPU
families. Even with one thread and the same random seed, those routines can
produce slightly different floating-point results. Iterative fitting algorithms
can amplify these differences.

If compatible computers use OpenBLAS, you can request the **same CPU kernel**
with ``ROBERT_OPENBLAS_CORETYPE``. ROBERT applies the request before importing
its numerical dependencies and checks the kernels that actually loaded. This
aligns kernel selection between those installations.

.. list-table:: Compatibility of the Nehalem example below
   :header-rows: 1
   :widths: 45 55
   :class: checkml-warning-table

   * - Numerical environment
     - Can it use this example?
   * - Windows or Linux on compatible x86-64 hardware, with OpenBLAS
     - Yes, if the OpenBLAS build supports the Nehalem target.
   * - macOS on compatible Intel hardware, with OpenBLAS
     - Yes, if the OpenBLAS build supports the Nehalem target.
   * - Native Apple Silicon or another ARM system
     - Nehalem is an x86 target. Use the default safeguards or a target supported
       by that system's OpenBLAS build and hardware.
   * - MKL or Apple's Accelerate
     - This option configures OpenBLAS specifically. It does not select a kernel
       in these other numerical libraries.

**Example: activate your ROBERT environment, then use one of these commands.**
Choose a CPU target supported by both your hardware and OpenBLAS build.

.. tab-set::

   .. tab-item:: Windows / PowerShell

      .. code-block:: powershell

         $env:ROBERT_OPENBLAS_CORETYPE = "Nehalem"
         checkml --csv_name "checkml_example.csv" --names "Name" --y "Target_values"

   .. tab-item:: Linux / macOS terminal

      .. code-block:: shell

         ROBERT_OPENBLAS_CORETYPE=Nehalem checkml --csv_name "checkml_example.csv" --names "Name" --y "Target_values"

The same environment variable applies to ROBERT workflows run with
``robert``.

**For Jupyter:** set the variable in the terminal used to launch Jupyter. Start
a fresh kernel and import ``robert`` before NumPy, SciPy, or scikit-learn.
An already-initialized numerical library cannot switch kernels just because
an environment variable changes.

If the requested kernel is unavailable, differs between loaded OpenBLAS
libraries, or was selected too late, the workflow stops with a message showing
the loaded kernels and how to restart correctly. Check
``CHECKML/reproducibility.json`` to confirm the actual runtime of an evaluation.

**Return to automatic selection:** in PowerShell, clear the variables with
``Remove-Item Env:ROBERT_OPENBLAS_CORETYPE, Env:OPENBLAS_CORETYPE -ErrorAction SilentlyContinue``.
In a Linux/macOS terminal, use ``unset ROBERT_OPENBLAS_CORETYPE OPENBLAS_CORETYPE``.
Then start a fresh Python process or Jupyter kernel.

See the `OpenBLAS runtime variables
<https://www.openmathlib.org/OpenBLAS/docs/runtime_variables/>`_ for the
underlying configuration mechanisms.

What these measures can and cannot guarantee
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table:: How to interpret a comparison
   :header-rows: 1
   :widths: 40 60
   :class: checkml-warning-table

   * - Comparison
     - Expected interpretation
   * - Same data, settings, and unchanged execution environment
     - The safeguards aim for repeatable scientific results. Keep custom model
       randomness controlled and verify the recorded runtime.
   * - Different computers using the same reference OpenBLAS kernel
     - Kernel selection is aligned, but differences in library builds, versions,
       operating systems, or CPU architectures can still affect the results.
   * - Identical numerical results but different PDF files
     - Fonts, timestamps, and rendering can change the files. Compare the
       numerical outputs and scores rather than PDF checksums alone.

Small numerical changes can grow during neural-network fitting or adaptive
hyperparameter optimization. They can also change a score or warning when a
result lies near a decision threshold. Compare model settings, data partitions,
predictions, and diagnostic metrics when investigating a difference; matching
rounded report values alone does not establish full numerical agreement.

.. note::

   **Validation scope:** the new controls and reference-kernel comparisons were
   tested on Windows. Native Linux and macOS validation is still pending.
   Bitwise equality across all computers is not guaranteed.

**Performance trade-off.** One numerical thread can slow larger calculations,
while small datasets may benefit from reduced threading overhead. A reference
kernel can be slower than the CPU's automatically selected optimized kernel.
The impact depends on the dataset and model; no universal slowdown percentage
has been established.

What to archive with published results
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Keep the input CSV, complete model settings or hyperparameters CSV, numerical
outputs, PDF report, and module ``reproducibility.json`` files together. The
input hash is recorded when an input CSV is available to that module. Runtime
records describe the environment; recreating it also requires preserving the
software versions and builds.

For exact reference results, preserve a pinned execution environment, for
example a container image with a fixed architecture and numerical backend.
Strict bitwise requirements may also require fixed reference hardware. For
native Windows, Linux, and macOS installations, validate agreement using
tolerances appropriate to the model and target scale, and investigate changes
in scores or warnings explicitly.



Reproducibility section
+++++++++++++++++++++++

This is a screenshot of the reproducibility section shown in the PDF report.

.. |repro_fig| image:: images/repro.jpg
   :width: 600

|repro_fig|

Transparency section
++++++++++++++++++++

This is a screenshot of the transparency section shown in the PDF report.

.. |trans_fig| image:: images/trans.jpg
   :width: 600

|trans_fig|

.. robert-repro-end
