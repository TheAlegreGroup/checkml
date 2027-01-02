"""
Parameters
----------

GENERAL
+++++++

    csv_name : str, default=''
        Name of the CSV file containing all the points used in the model (combining train + valid + test).
        A path can be provided (i.e. 'C:/Users/FOLDER/FILE.csv'). By default, CheckML splits the
        data with its standard protocol (EVEN split for regression, STRATIFIED for
        classification, 20% test set). Optionally, include a 'Set' column with the value 'Test'
        on the rows that should be held out as the test set (any other value, e.g. 'Training',
        is used for CV) to analyze your own split. Scores and warnings are retained with
        a yellow notice explaining that the scores may not be calibrated for that partition.
    y : str, default=''
        Name of the column containing the response variable in the input CSV file (i.e. 'solubility').
    names : str, default=''
        Column of the names for each datapoint. Names are used to print outliers.
        Name/ID and target columns are required even when optional SMILES or SMILES_SUFFIX
        columns (any capitalization) are present. These chemistry columns and Set are
        excluded from model descriptors automatically and retained for traceability.
    eval_model : str, default='MVL'
        Legacy option, only used as a fallback when none of model_obj/model_file/model_params
        are provided. 'MVL' (Multivariate linear model, LinearRegression() in sklearn) is the
        only value accepted here - use model_obj/model_file/model_params for any other model.
    model_obj : object, default=None
        An already-fitted scikit-learn estimator object (Python API only, e.g. from a Jupyter
        notebook) to evaluate. Only its class and hyperparameters (via get_params()) are used -
        VERIFY/PREDICT's repeated cross-validation always refits fresh copies per fold, so the
        object's already-fitted weights themselves aren't reused.
    model_file : str, default=''
        Path to a fitted scikit-learn estimator saved with joblib/pickle. Same idea as
        model_obj, loaded from disk instead of passed directly.
    model_params : str, default=''
        Path to a CSV with two columns, 'param' and 'value', listing the exact scikit-learn
        class to use (a row with param='model', e.g. value='RandomForestRegressor') and its
        hyperparameters (one row each, e.g. param='n_estimators', value=200). Only scikit-learn's
        own registered estimators are accepted (see sklearn.utils.all_estimators()) - this never
        imports or executes anything outside sklearn.
    type : str, default='reg'
        Type of the pedictions. Options:
        1. 'reg' (Regressor)
        2. 'clas' (Classifier)
    seed : int, default=0
        Random seed used in the ML predictor models and other protocols. A seed
        other than the standard value 0 retains scores with a yellow calibration notice.
    destination : str, default=None,
        Directory to create the output file(s).

Affect VERIFY and PREDICT
+++++++++++++++++++++++++

    kfold : int, default=5
        Number of random data splits for the cross-validation of the models.
    repeat_kfolds : int, default=10
        Number of repetitions for the k-fold cross-validation of the models.

"""
#####################################################.
#        This file stores the CHECKML class        #
#          used to evaluate existing models         #
#####################################################.

from robert._internal.reproducibility import reproducible
from robert._internal._output import protected_workflow

import os
import sys
from robert._internal._errors import RobertError
import json
import shutil
import time
import pandas as pd
from robert._internal._csv import read_csv
from pathlib import Path
from robert.utils import (load_variables, finish_print, load_database, prepare_sets,
    check_clas_problem, resolve_sklearn_estimator, model_adjust_params, _csv_row_numbers_txt,
    serialize_model_params, parse_param_value)
from robert.generate_utils import set_sets


def _accepts_count_and_fraction(model_cls, param):
    '''
    True when scikit-learn's own parameter constraints of the estimator accept both an integer
    count and a real-valued fraction for this hyperparameter (so 1 and 1.0 mean different things)
    '''

    import numbers
    try:
        from sklearn.utils._param_validation import Interval
    except ImportError:
        return False
    constraints = getattr(model_cls, '_parameter_constraints', {}).get(param, [])
    has_int, has_fraction = False, False
    for constraint in constraints:
        if not isinstance(constraint, Interval):
            continue
        if constraint.type is numbers.Integral:
            has_int = True
        elif (getattr(constraint.type, '__name__', '') == 'RealNotInt'
              or (constraint.right is not None and constraint.right <= 1)):
            # RealNotInt is how scikit-learn marks "a float, not an int" (the fraction form);
            # its upper bound varies across versions (i.e. max_samples has none in 1.9)
            has_fraction = True
    return has_int and has_fraction


def _is_smiles_column(column):
    name = str(column).strip().casefold()
    return name == 'smiles' or (name.startswith('smiles_') and len(name) > 7)


def smiles_columns(csv_name):
    '''
    Columns named SMILES or SMILES_SUFFIX (any capitalization) in the input CSV.
    They retain chemical information for molecule traceability, never as descriptors.
    '''

    try:
        columns = read_csv(csv_name, nrows=0).columns
    except (OSError, ValueError):
        return []
    return [col for col in columns if _is_smiles_column(col)]


class checkml:
    """
    Evaluate a model and generate its analyses and PDF report in one call.

    Parameters
    ----------
    kwargs : argument class
        Specify any arguments from the CHECKML module (for a complete list of variables, visit the ROBERT documentation)

    Results (after the run, see checkml_results.py)
    -------
    score_interpolation, score_boundary : float or None
        The CheckML scores (0-10, one decimal; None when required metrics are unavailable)
    subscores : Subscores
        Each sub-score of the PDF's radar plots (i.e. subscores.flawed, subscores.cv)
    cv_test : list of dict
        The CV-Test Split Diagnostic
    warnings : Warnings
        warnings.severe and warnings.moderate, as on the PDF's page 2
    results : dict
        {'No PFI': CheckMLResults, 'PFI': CheckMLResults}; the attributes above are No PFI's.
        Also saved as CHECKML/checkml_results.json
    """

    @reproducible
    @protected_workflow
    def __init__(self, **kwargs):
        # Use the same evaluation path for notebooks, scripts, and the CLI.
        kwargs['checkml'] = True
        for option in ('ignore', 'discard'):
            if option in kwargs:
                kwargs[option] = list(kwargs[option])
        self._prepare(**kwargs)
        self._run_workflow(kwargs)

    def _prepare(self, **kwargs):
        """Validate the input and save the model and evaluation data."""

        start_time = time.time()

        # load default and user-specified variables
        self.args = load_variables(kwargs, "checkml")

        # Capture matching selection history before clean_eval removes CURATE.
        from checkml.methods_report import find_curation
        try:
            columns = list(read_csv(self.args.csv_name, nrows=0).columns)
            columns = [column for column in columns if str(column).strip().lower() != 'set']
            curation = find_curation(self.args.csv_name, columns, [Path.cwd() / 'CURATE'])
        except (OSError, ValueError):
            # Preserve the normal input-validation error and diagnostic below.
            curation = None

        # clean folders from previous runs
        _ = self.clean_eval()
        selection_record = Path('CHECKML/curation_methods.json')
        selection_record.unlink(missing_ok=True)
        if curation:
            selection_record.parent.mkdir(parents=True, exist_ok=True)
            selection_record.write_text(json.dumps(curation, indent=2), encoding='utf-8')

        # no --ignore/--discard in CHECKML (see the CheckML publication and
        # docs/CheckML/checkml_database.rst): the CSV must contain ONLY the names, target and
        # descriptors used by the model, so the evaluation (and the CSV shared in the Supporting
        # Information) always matches the model. Only the names column (added by
        # load_variables()), 'Set' and SMILES are excluded, and ROBERT handles them itself
        user_excluded = [
            col for col in self.args.ignore + self.args.discard
            if col != self.args.names and str(col).strip().lower() != 'set'
            and not _is_smiles_column(col)
            and col not in (self.args.group_column, self.args.smiles_column, self.args.time_column)
        ]
        if user_excluded:
            self.args.log.write(f"\nx  The --ignore and --discard options are not available in CHECKML (columns requested: {user_excluded}). Remove these columns from the CSV: CheckML accepts ONLY the names, target and descriptors used by the model (plus optional Set and SMILES/SMILES_SUFFIX columns, which are excluded from descriptors automatically).")
            self.args.log.finalize()
            raise RobertError()
        for col in smiles_columns(self.args.csv_name):
            if col not in (self.args.y, self.args.names) and col not in self.args.ignore:
                self.args.ignore.append(col)

        # Keep a supplied partition as metadata in every downstream stage.
        if 'Set' in read_csv(self.args.csv_name, nrows=0).columns and 'Set' not in self.args.ignore:
            self.args.ignore.append('Set')

        # load database, discard user-defined descriptors and perform data checks
        csv_df, csv_X, csv_y = load_database(self,self.args.csv_name,"checkml",print_info=False)

        # unlike the normal ROBERT pipeline (where CURATE explicitly fills in or removes
        # missing data before GENERATE ever sees it), CHECKML calls load_database() directly,
        # and a descriptor with missing values would otherwise be silently dropped or imputed
        # with zero warning - quietly changing which descriptors the model is evaluated on.
        # Checked on the raw CSV (not csv_X, which load_database() may have already cleaned up
        # by this point) so this always catches it, regardless of --auto_fill
        raw_df = read_csv(self.args.csv_name)
        expected_descriptors = [
            col for col in raw_df.columns
            if col not in self.args.ignore + self.args.discard + [self.args.y, self.args.names, 'Set']
        ]
        for column in expected_descriptors:
            rows_missing_x = raw_df[column].isna()
            if rows_missing_x.any():
                self.args.log.write(f"\nx  The descriptor column ({column}) has empty values in row(s) {_csv_row_numbers_txt(rows_missing_x)} of {os.path.basename(self.args.csv_name)}! CHECKML does not fill in missing descriptors automatically (unlike CURATE in the full ROBERT workflow), please fill them in (or remove those rows, or remove that column from the CSV if the model doesn't use it) and run ROBERT again.")
                self.args.log.finalize()
                raise RobertError()

        # CHECKML scores the model on the descriptors exactly as they are in the CSV (unlike
        # CURATE, there is no one-hot encoding of categorical variables), so text columns can't
        # be used as descriptors (SMILES was already excluded above)
        text_columns = [col for col in csv_X.columns if not pd.api.types.is_numeric_dtype(csv_X[col])]
        if text_columns:
            self.args.log.write(f"\nx  The columns {text_columns} contain text, and CHECKML does not convert categorical variables (no one-hot encoding), so they can't be used as descriptors! Remove them from the CSV (CheckML accepts ONLY the names, target and descriptors used by the model, plus optional Set and SMILES/SMILES_SUFFIX columns) or convert them to numbers.")
            self.args.log.finalize()
            raise RobertError()

        # adjust options of classification problems and detects whether the right type of problem was used
        self = check_clas_problem(self,csv_df)
        # check_clas_problem() converts csv_df's y column to integer class codes in place;
        # csv_y was captured before that conversion, so it needs refreshing to stay in sync
        csv_y = csv_df[self.args.y]
        # class codes the model is trained on (used to translate/check class_weight keys)
        self.class_values = sorted(csv_y.unique().tolist()) if self.args.type.lower() == 'clas' else []

        # resolve which model to evaluate (an already-fitted object/file, a CSV of
        # hyperparameters, or the legacy 'MVL' default) and validate it against --type
        self.model_params_dict = self.resolve_eval_model()

        # a user-provided 'Set' column picks the test set directly instead of the usual
        # automatic split (see get_user_defined_test_points()); BO_opt=True re-enables the
        # normal test_select()-based split when no such column/values are present
        test_points = self.get_user_defined_test_points(csv_df)
        Xy_data = prepare_sets(self,csv_df,csv_X,csv_y,test_points,self.args.names,None,None,None,BO_opt=(test_points is None))

        n_training, n_descriptors = len(Xy_data['y_train']), len(csv_X.columns)
        if n_descriptors > n_training:
            self.args.log.write(
                '\nx WARNING! More descriptors than training points.'
                f'\n   {n_descriptors} descriptors are supplied for {n_training} training/CV points.'
            )

        # saves database and model params in the /GENERATE/Best_model/No_PFI folder
        _ = self.save_generate(csv_df,Xy_data)

        # finish the printing of the CHECKML info file
        _ = finish_print(self,start_time,'CHECKML')

    def _run_workflow(self, kwargs):
        """Run the analyses and PDF generation after successful preparation."""
        from robert.curate import curate
        from robert.verify import verify
        from robert.predict import predict
        from checkml.report import report

        # Keep user options (including model objects) without forwarding internal
        # attributes such as the closed CHECKML logger or its output directory.
        options = dict(kwargs)
        # An explicit model_file is already a trusted pickle import. Preserve
        # that decision for this run's freshly written parameter artifacts,
        # including custom Python-valued hyperparameters from that model.
        if getattr(self, '_trusted_model_file', False):
            options['trust_artifacts'] = True
        for option in ('csv_name', 'names', 'y', 'type'):
            options[option] = getattr(self.args, option)
        # Preparation already excludes names and optional SMILES columns.
        options['ignore'] = list(self.args.ignore)

        # In CheckML mode CURATE only creates the descriptor correlation matrix.
        curate(**options)

        # The saved evaluation database also contains the generated Set column.
        options['ignore'] = list(options['ignore'])
        if 'Set' not in options['ignore']:
            options['ignore'].append('Set')
        verify(**options)
        predict(**options)
        print('o  Starting CheckML module', flush=True)
        done = report(**options)
        self._keep_results(getattr(done, 'results', {}))

    def _keep_results(self, by_model):
        '''
        The scores, sub-scores, CV-Test diagnostic and warnings REPORT put in the PDF, as
        attributes of this object and in CHECKML/checkml_results.json (see checkml_results.py)
        '''

        from robert._internal.checkml_results import write
        from robert._version import ROBERT_VERSION
        from checkml._version import __version__
        self.workdir_ = Path.cwd().resolve()
        self._assign_results(by_model)
        if self.results:
            write(self.results)
            Path('CHECKML/software_versions.json').write_text(
                json.dumps({'checkml': __version__, 'robert': ROBERT_VERSION}, indent=2), encoding='utf-8')

    @classmethod
    def from_results(cls, by_model, *, model_name=None, variant='No PFI', workdir=None):
        """Expose an existing ROBERT evaluation without fitting or writing again."""
        instance = cls.__new__(cls)
        instance.workdir_ = Path(workdir).resolve() if workdir is not None else None
        instance._assign_results(by_model, model_name=model_name, variant=variant)
        return instance

    def _assign_results(self, by_model, *, model_name=None, variant='No PFI'):
        from checkml._version import __version__
        self.checkml_version = __version__
        self.model_results = by_model
        selected = by_model.get(model_name) if model_name is not None else None
        if selected is None and model_name is not None:
            selected = next((variants for variants in by_model.values()
                if any(getattr(result, 'model', None) == model_name for result in variants.values())), None)
        if selected is None:
            if model_name is not None and by_model:
                raise ValueError(f'No CheckML results match model {model_name!r}.')
            selected = next(iter(by_model.values()), {})
        self.results = selected
        self.variant = variant if variant in self.results else next(iter(self.results), variant)
        main = self.results.get(self.variant)
        for attribute in ('score_interpolation', 'score_boundary', 'score_available',
                          'score_interpolation_available', 'score_boundary_available',
                          'subscores', 'cv_test', 'warnings', 'pdf'):
            setattr(self, attribute, getattr(main, attribute, None))

    def clean_eval(self):
        '''
        Cleans folders from previous runs
        '''

        for folder in ['CURATE','GENERATE','VERIFY','PREDICT']:
            eval_folder = f'{Path(os.getcwd()).joinpath(folder)}'
            if os.path.exists(eval_folder):
                shutil.rmtree(eval_folder)

    def resolve_eval_model(self):
        '''
        Resolve the model and hyperparameters from at most one explicit source:
        model_obj (Python API), model_file (joblib/pickle), or model_params (CSV).
        Multiple explicit sources stop the run with a corrective warning. If none
        is supplied, use the legacy eval_model option (default 'MVL').

        A fitted model's own get_params() is read directly, so the user never has to retype
        hyperparameters by hand - only its class and hyperparameters are kept, since
        repeated_kfold_cv() always refits fresh copies of the model per fold (the object's
        already-fitted weights aren't reused as-is).

        Sets self.args.eval_model to the resolved class name (used everywhere downstream -
        VERIFY/PREDICT load models the same way regardless of where the name came from) and
        returns the resolved hyperparameters dict.
        '''

        sources = [name for name, supplied in (
            ('model_obj', self.args.model_obj is not None),
            ('model_file', bool(self.args.model_file)),
            ('model_params', bool(self.args.model_params)),
        ) if supplied]
        if len(sources) > 1:
            message = (
                'Please provide only one of model_obj, model_file, or model_params. '
                f'Conflicting options: {", ".join(sources)}. '
                'Remove the extra options and try again.'
            )
            self.args.log.write('\nx  WARNING! ' + message)
            raise RobertError(message)

        # deep=False: only the estimator's own constructor arguments - the default deep=True
        # also returns nested keys (i.e. 'kernel__k1' of a GP kernel or 'estimator__max_depth'
        # of a Bagging/AdaBoost base estimator), which the constructor doesn't accept
        if self.args.model_obj is not None:
            model_obj = self.args.model_obj
            model_name = type(model_obj).__name__
            params = model_obj.get_params(deep=False)
            self.args.log.write(f"\no  Using the model object passed directly (model_obj): {model_name}")

        elif self.args.model_file:
            import joblib
            if not os.path.exists(self.args.model_file):
                self.args.log.write(f"\nx  WARNING! The model_file specified ({self.args.model_file}) does not exist!")
                raise RobertError()
            self.args.log.write('\nx  WARNING! model_file is a trusted executable artifact: loading joblib/pickle '
                                'can execute code. Continue only with files whose creator and contents you trust.')
            model_obj = joblib.load(self.args.model_file)
            self._trusted_model_file = True
            model_name = type(model_obj).__name__
            params = model_obj.get_params(deep=False)
            self.args.log.write(f"\no  Loaded a pre-fitted model from {self.args.model_file}: {model_name}")

        elif self.args.model_params:
            if not os.path.exists(self.args.model_params):
                self.args.log.write(f"\nx  WARNING! The model_params CSV specified ({self.args.model_params}) does not exist!")
                raise RobertError()
            params_df = pd.read_csv(self.args.model_params, encoding='utf-8')
            if not {'param','value'}.issubset(params_df.columns):
                self.args.log.write(f"\nx  WARNING! The model_params CSV must have 'param' and 'value' columns!")
                raise RobertError()
            # stray spaces around names (i.e. " max_depth") would otherwise make the
            # constructor reject the hyperparameter
            rows = {str(param).strip(): value for param, value in zip(params_df['param'], params_df['value'])
                    if not pd.isna(param) and str(param).strip() != ''}
            if 'model' not in rows:
                self.args.log.write(f"\nx  WARNING! The model_params CSV must include a row with param='model' naming the scikit-learn class to use (e.g. value='RandomForestRegressor')!")
                raise RobertError()
            model_name = str(rows.pop('model')).strip()
            # values come from a CSV as plain text - recover their real type (int/float/bool/
            # None/list/dict) where possible, otherwise keep the literal string (e.g. solver
            # names). Empty cells/none/null -> None and TRUE/FALSE (Excel) -> bool
            params = {param: parse_param_value(value) for param, value in rows.items()}
            self.args.log.write(f"\no  Using the model and hyperparameters from {self.args.model_params}: {model_name}")

        else:
            # legacy default - MVL/LinearRegression, unchanged behavior
            model_name = self.args.eval_model
            params = {}

        # validate the resolved model against --type before committing to it - a dynamic
        # scikit-learn model (anything other than the legacy 'MVL') must exist as a real
        # sklearn estimator of the requested type (see resolve_sklearn_estimator())
        if model_name != 'MVL':
            if resolve_sklearn_estimator(model_name, self.args.type) is None:
                other_type = 'clas' if self.args.type.lower() == 'reg' else 'reg'
                if resolve_sklearn_estimator(model_name, other_type) is not None:
                    self.args.log.write(f"\nx  WARNING! '{model_name}' is a {other_type} estimator, but type='{self.args.type}' was used. Set type='{other_type}' instead.")
                else:
                    self.args.log.write(f"\nx  WARNING! '{model_name}' is not a valid scikit-learn {self.args.type} estimator name (or isn't available in this scikit-learn version). Check the exact class name (e.g., 'RandomForestRegressor').")
                raise RobertError()

        self.args.eval_model = model_name

        # fills in random_state from --seed only if the class accepts one AND the user didn't
        # already set their own - an explicit value is respected as-is (see model_adjust_params())
        params = model_adjust_params(self, model_name, params)

        if model_name != 'MVL':
            params = self.adjust_class_weight(params)
            self.validate_params(model_name, params)

        return params

    def adjust_class_weight(self,params):
        '''
        ROBERT trains classifiers on integer class codes. A class_weight dict typed with the
        original labels (i.e. {'active': 3, 'inactive': 1}, when the y column has text labels
        that check_clas_problem() converted to 0/1) is translated to those codes, and keys that
        match no class stop the run with a clear message instead of scikit-learn's
        "The classes, [0, 1], are not in class_weight" in the middle of VERIFY.
        '''

        class_weight = params.get('class_weight')
        if self.args.type.lower() != 'clas' or not isinstance(class_weight, dict):
            return params

        mapping = getattr(self.args, 'class_mapping', None) or {}
        mapping_txt = {str(label): code for label, code in mapping.items()}
        codes_txt = {str(code): code for code in self.class_values}
        translated = {}
        for key, weight in class_weight.items():
            if key in self.class_values:
                translated[key] = weight
            elif key in mapping:
                translated[mapping[key]] = weight
            elif str(key) in mapping_txt:
                translated[mapping_txt[str(key)]] = weight
            elif str(key) in codes_txt:
                translated[codes_txt[str(key)]] = weight
            else:
                valid = list(mapping) if mapping else self.class_values
                self.args.log.write(f"\nx  WARNING! The class_weight key {key!r} doesn't match any class of the y column (classes: {valid})! Use the class values of the y column as keys (i.e. class_weight={{{valid[0]!r}: 1, {valid[-1]!r}: 2}}) or class_weight='balanced'.")
                self.args.log.finalize()
                raise RobertError()
        if mapping and translated != class_weight:
            self.args.log.write(f"\no  class_weight keys converted to the class codes used by ROBERT: {class_weight} -> {translated}")
        params['class_weight'] = translated
        return params

    def validate_params(self,model_name,params):
        '''
        Check the hyperparameters with scikit-learn's own validation before running anything, so
        a typo (i.e. criterion='ginni' or an unknown parameter name) gives a clear message here
        instead of a traceback in the middle of VERIFY.
        '''

        model_cls = resolve_sklearn_estimator(model_name, self.args.type)
        try:
            estimator = model_cls(**params)
            # sklearn >= 1.2 (constraint-based validation, otherwise only checked during fit())
            if hasattr(estimator, '_validate_params'):
                estimator._validate_params()
        except (TypeError, ValueError) as error:
            self.args.log.write(f"\nx  WARNING! Invalid hyperparameters for {model_name}: {error}")
            self.args.log.finalize()
            raise RobertError()

        # parameters that accept BOTH a count (int) and a fraction (float in (0, 1]) - i.e.
        # max_samples, max_features, min_samples_split - mean very different things for 1 and
        # 1.0: the integer 1 is ONE sample/feature, 1.0 is ALL of them. A CSV edited in Excel
        # saves 1.0 as 1, which silently turns "all" into "one" and makes near-constant
        # predictions. The value is valid, so it's kept as given, but flagged (REPORT reads
        # this line, see get_warning_lines())
        for param, value in params.items():
            if type(value) is int and value == 1 and _accepts_count_and_fraction(model_cls, param):
                self.args.log.write(f"\nx  WARNING! Ambiguous hyperparameter: {param} = 1 is an integer, so scikit-learn reads it as ONE (sample/feature), not all of them. If all of them were intended, use the fraction 1.0 (spreadsheet programs like Excel may save 1.0 as 1 in CSV files).")

    def get_user_defined_test_points(self,csv_df):
        '''
        Detects a user-provided 'Set' column marking which points to hold out as the test set
        (rows with value 'Test', case-insensitive), instead of auto-splitting with
        test_select(). Returns None if no such column/values are present, so the caller falls
        back to the normal automatic split.
        '''

        if 'Set' not in csv_df.columns:
            return None

        set_col = csv_df['Set'].astype(str).str.strip().str.lower()
        test_mask = set_col == 'test'
        if not test_mask.any():
            self.args.log.write("\nx  WARNING! The input CSV has a 'Set' column but no rows marked 'Test', so the column was ignored and CheckML's standard automatic split was used.")
            return None

        test_points = csv_df.index[test_mask].tolist()
        # REPORT uses this recorded sentence to add the custom-partition notice.
        self.args.log.write(f"\no  Using the 'Set' column from the input CSV to select the test set ({len(test_points)} points) instead of an automatic split.")
        from checkml._split_protocol import user_set_notice
        self.args.log.write('\nx  WARNING! ' + user_set_notice(self.args.type))
        return test_points

    def save_generate(self,csv_df,Xy_data):
        '''
        Saves database and model params in the /GENERATE/Best_model/No_PFI folder
        '''

        # copy database with Set column
        generate_folder = Path('GENERATE/Best_model/No_PFI')
        if os.path.exists(generate_folder):
            shutil.rmtree(generate_folder)
        Path(generate_folder).mkdir(exist_ok=True, parents=True)

        # include the Set column to differentiate between train and test sets (and external test, if any)
        csv_df = set_sets(csv_df,Xy_data)

        _ = csv_df.to_csv(f'{generate_folder}/{self.args.eval_model}_db.csv', index = None, header=True)

        # save all the parameters of the model
        df_params = pd.DataFrame()
        df_params['kfold'] = [self.args.kfold]
        df_params['repeat_kfolds'] = [self.args.repeat_kfolds]
        df_params['model'] = [self.args.eval_model]
        df_params['type'] = [self.args.type]
        df_params['seed'] = [self.args.seed]
        df_params['y'] = [self.args.y]
        df_params['names'] = [self.args.names]
        df_params['split'] = [self.args.split]
        for key in ('group_column', 'smiles_column', 'time_column'):
            df_params[key] = [getattr(self.args, key)]
        df_params['error_type'] = [self.args.error_type]
        # serialize_model_params() keeps objects (i.e. GP kernels, base estimators), tuples and
        # dicts with numeric keys (i.e. class_weight) exactly as they are - plain JSON would turn
        # them into text that VERIFY/PREDICT can't use to rebuild the model
        df_params['params'] = serialize_model_params(
            self.model_params_dict,
            allow_unsafe_pickle=self.args.trust_artifacts or getattr(self, '_trusted_model_file', False))
        df_params['X_descriptors'] = [list(Xy_data['X_descriptors'])]

        # class label mapping for text targets (i.e. "active"/"inactive"), saved the same way
        # as in GENERATE so VERIFY/PREDICT restore the original labels in confusion matrices
        # and prediction CSVs instead of showing the 0/1/2... codes
        if hasattr(self.args, 'class_mapping_reverse'):
            df_params['class_mapping_reverse'] = [json.dumps(
                {int(code): str(label) for code, label in self.args.class_mapping_reverse.items()}
            )]
        if hasattr(self.args, 'class_0_label'):
            df_params['class_0_label'] = [self.args.class_0_label]
            df_params['class_1_label'] = [self.args.class_1_label]

        _ = df_params.to_csv(f'{generate_folder}/{self.args.eval_model}.csv', index = None, header=True)
