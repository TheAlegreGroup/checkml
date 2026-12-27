"""One CLI dispatch for the installed command and python -m checkml."""
import sys


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            try:
                stream.reconfigure(encoding='utf-8', errors='replace')
            except (OSError, ValueError):
                pass
    options = list(sys.argv[1:] if argv is None else argv)
    if options == ["--version"]:
        from ._version import __version__
        print(f"CheckML {__version__}")
        return 0
    if '--help' in options or '-h' in options:
        from ._version import __version__
        print(f"""CheckML {__version__} — evaluate an existing machine-learning model

Usage: checkml --csv_name final.csv --names Name --y Target_values [options]

  --csv_name PATH       CSV containing all evaluated rows and final descriptors
  --names COLUMN       Name/ID column
  --y COLUMN           Target column
  --type reg|clas      Regression (default) or classification
  --model MODEL        One model: NN, RF, GB, GP, ADAB, RIDGE, LOGISTIC or MVL;
                       an exact scikit-learn class name is also accepted
  --model_params PATH  CSV defining a scikit-learn class and hyperparameters
  --model_file PATH    Trusted joblib/pickle estimator (may execute code)
  --seed INT           Evaluation seed (default 0)
  --kfold INT          CV folds (default 5)
  --repeat_kfolds INT   CV repetitions (default 10)
  --ml_workers INT     Numerical worker limit
  -h, --help           Show command-line help
  --version            Print the independent CheckML version

Default estimator: MVL. Output: PDF and editable Word methods reports.
Standard scores require seed 0, 10x 5-fold CV, and the standard automatic split.
Custom evaluation settings retain analyses and warnings; scores are N/A.
Python API: from checkml import checkml; checkml(csv_name=..., names=..., y=...)
Documentation: https://checkml.readthedocs.io/
No arguments: desktop interface (install 'checkml[desktop]').""")
        return 0
    if not options:
        try:
            from robert.gui_easyrob.easyrob_launcher import main as launch_gui
        except ImportError:
            print("Desktop support is optional. Install 'checkml[desktop]', or use checkml -h.", file=sys.stderr)
            return 1
        return launch_gui(mode="checkml")
    from robert._internal._errors import RobertError
    original = sys.argv
    try:
        sys.argv = ["checkml", "--checkml", *options]
        from robert.utils import command_line_args
        args = command_line_args('command', None)
        args.command_line = True
        from ._workflow import checkml
        checkml(**vars(args))
    except (RobertError, ValueError, OSError, EOFError) as error:
        print(f"CheckML failed: {error}", file=sys.stderr)
        return 1
    finally:
        sys.argv = original
    return 0
