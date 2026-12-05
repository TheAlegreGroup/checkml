"""Read and validate CheckML input without repairing or changing its contents."""

from __future__ import annotations

from collections import Counter
import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

import numpy as np
import pandas as pd
# Initialize before UI callbacks can race validation against estimator discovery.
from sklearn.model_selection import StratifiedShuffleSplit

from input_security import MB, check_csv_bytes, check_text

# Preflight contract for the currently published CheckML protocols. A runtime
# test compares these values with ROBERT's defaults; no fitting runs here.
CV_FOLDS = 5
TEST_FRACTION = .2
MIN_AUTOMATIC_TEST_ROWS = 4
SEED = 0


def _examples(values, limit: int = 6) -> str:
    values = list(dict.fromkeys(str(value) for value in values))
    shown = ", ".join(repr(value[:70]) for value in values[:limit])
    return shown + (f" and {len(values) - limit} more" if len(values) > limit else "")


def header_issues(columns: list[str]) -> list[str]:
    """Check original headers before pandas can rename duplicates or blanks."""
    issues = []
    stripped = [str(column).strip() for column in columns]
    if any(not column for column in stripped):
        issues.append("The CSV contains a blank column header. Give every column a non-empty, unique name.")
    duplicates = [column for column, count in Counter(stripped).items() if count > 1 and column]
    if duplicates:
        issues.append(f"Duplicate column headers: {_examples(duplicates)}. Give each column a unique name in the CSV; CheckML does not rename duplicate columns.")
    padded = [column for column in columns if str(column) != str(column).strip()]
    if padded:
        issues.append(f"Column headers contain leading or trailing whitespace: {_examples(padded)}. Remove that whitespace in the CSV.")
    partitions = [column for column in stripped if column.casefold() == "set"]
    if len(partitions) > 1 and not any(column.casefold() == "set" for column in duplicates):
        issues.append("The CSV contains more than one Set partition column (case-insensitive). Keep only one unambiguous Set column.")
    return issues


MAX_CELL_CHARS = 32_768
MAX_HEADER_CHARS = 256
MAX_RECORD_CHARS = 131_072


class _BoundedLines:
    """Cap a logical CSV record, including quoted multiline fields."""

    def __init__(self, handle):
        self.handle = handle
        self.reset()

    def reset(self):
        self.characters = 0
        self.blank = True

    def __iter__(self):
        return self

    def __next__(self):
        line = self.handle.readline(MAX_RECORD_CHARS + 1)
        if not line:
            raise StopIteration
        self.characters += len(line)
        if self.characters > MAX_RECORD_CHARS:
            raise ValueError(f"A CSV record exceeds {MAX_RECORD_CHARS:,} characters. Shorten unusually long text fields or use CheckML offline.")
        self.blank = self.blank and not line.strip()
        return line


def read_csv_checked(
    path: str | Path, *, max_upload_mb: int, preview_only: bool = False,
    max_rows: int = 10_000, max_columns: int = 304, min_columns: int = 3,
    text_values: bool = False,
) -> pd.DataFrame:
    source = Path(path)
    if not source.is_file():
        raise ValueError("The uploaded file is no longer available.")
    size_mb = source.stat().st_size / MB
    if size_mb > max_upload_mb:
        raise ValueError(f"The file is {size_mb:.1f} MB. The current limit is {max_upload_mb} MB.")
    check_csv_bytes(source)
    options = dict(preview_only=preview_only, max_rows=max_rows,
                   max_columns=max_columns, min_columns=min_columns, text_values=text_values)
    try:
        return _read_csv_encoding(source, "utf-8-sig", **options)
    except UnicodeDecodeError:
        # A non-UTF8 character can occur anywhere, beyond the header sample.
        return _read_csv_encoding(source, "latin-1", **options)


def _read_csv_encoding(source: Path, encoding: str, *, preview_only: bool,
                       max_rows: int, max_columns: int, min_columns: int,
                       text_values: bool) -> pd.DataFrame:
    with source.open(encoding=encoding, newline="") as handle:
        sample = handle.read(65_536)
    if not sample.strip():
        raise ValueError("The CSV is empty.")
    try:
        # Match pandas' delimiter detection using the first non-blank line.
        first_line = next(line for line in sample.splitlines() if line.strip())
        dialect = csv.Sniffer().sniff(first_line, delimiters=",;\t|")
    except (csv.Error, StopIteration) as exc:
        raise ValueError("The CSV header could not be read. Use a comma, semicolon, tab, or pipe delimiter with correctly quoted fields.") from exc
    # Validate the entire stream before pandas allocates a dataframe. Reading
    # only a preview must never hide an invalid or oversized tail of the file.
    columns = None
    rows = blanks = 0
    try:
        with source.open(encoding=encoding, newline="") as handle:
            lines = _BoundedLines(handle)
            reader = csv.reader(lines, delimiter=dialect.delimiter, strict=True)
            while True:
                lines.reset()
                try:
                    cells = next(reader)
                except StopIteration:
                    break
                if lines.blank:
                    blanks += 1
                    if blanks > 128:
                        raise ValueError("The CSV exceeds the limit of 128 blank records. Remove extra blank lines.")
                    continue
                if len(cells) > max_columns:
                    raise ValueError(f"The CSV exceeds the online limit of {max_columns:,} total columns (including metadata).")
                for cell in cells:
                    if len(cell) > (MAX_HEADER_CHARS if columns is None else MAX_CELL_CHARS):
                        raise ValueError("A CSV header or cell exceeds the supported character limit. Shorten unusually long text or use CheckML offline.")
                    check_text(cell)
                if columns is None:
                    columns = cells
                    issues = header_issues(columns)
                    if issues:
                        raise ValueError(" ".join(issues))
                    if len(columns) < min_columns:
                        raise ValueError(f"The CSV must contain at least {min_columns} columns" + (": a name/ID column, a target column and one descriptor column." if min_columns == 3 else "."))
                else:
                    rows += 1
                    if rows > max_rows:
                        raise ValueError(f"The CSV exceeds the online limit of {max_rows:,} entries.")
                    if len(cells) != len(columns):
                        raise ValueError("CSV rows contain fewer or more fields than the header. Check delimiters and quoting; every row must match the column headers.")
    except csv.Error as exc:
        raise ValueError(f"The CSV could not be read. Check quoting and field lengths: {exc}") from exc
    if columns is None or rows == 0:
        raise ValueError("The CSV is empty.")
    try:
        read_options = {"dtype": str, "keep_default_na": False} if text_values else {}
        dataframe = pd.read_csv(
            source, sep=dialect.delimiter, engine="python", encoding=encoding,
            nrows=min(100, max_rows + 1) if preview_only else max_rows + 1,
            **read_options,
        )
    except UnicodeDecodeError:
        raise
    except Exception as exc:
        raise ValueError(f"The CSV could not be read: {exc}") from exc
    if dataframe.empty:
        raise ValueError("The CSV is empty.")
    if not isinstance(dataframe.index, pd.RangeIndex):
        raise ValueError("CSV rows contain more fields than the header. Check delimiters and quoting; every row must match the column headers.")
    return dataframe


def _identifier_key(value: str):
    """Numeric spellings must not collapse to the same ID in backend CSV files."""
    try:
        numeric = Decimal(value)
        if numeric.is_finite():
            return ("number", numeric)
    except InvalidOperation:
        pass
    return ("text", value)


def identifier_issues(values: pd.Series) -> list[str]:
    present = values[values.notna()].astype(str)
    text = present.str.strip()
    text = text[text.ne("")]
    issues = []
    if (present != present.str.strip()).any():
        issues.append("The Name/ID column contains leading or trailing whitespace. Remove it in the CSV so each datapoint has an unambiguous identifier.")
    keys = text.map(_identifier_key)
    duplicated = keys.duplicated(keep=False)
    if duplicated.any():
        issues.append(
            f"Duplicate or ambiguous Name/ID values: {_examples(text[duplicated])}. "
            "Every datapoint must have a unique ID, including replicate measurements "
            "(for example, sample_1 and sample_2). Numeric equivalents such as 1, 01, "
            "and 1.0 count as the same ID. Correct the CSV; CheckML does not rename, remove, or merge rows."
        )
    return issues


def _class_codes(values: pd.Series) -> pd.Series:
    # ROBERT preserves integer class codes and maps other labels in this order.
    numeric = pd.to_numeric(values, errors="coerce")
    if numeric.notna().all() and np.isfinite(numeric.to_numpy(dtype=float)).all() and numeric.mod(1).eq(0).all():
        return numeric
    labels = sorted(pd.unique(values), key=lambda value: (str(type(value)), str(value)))
    mapping = {label: index for index, label in enumerate(labels)}
    return values.map(mapping)


def protocol_issues(dataframe: pd.DataFrame, target: str, names: str, problem_type: str | None) -> list[str]:
    """Reject partitions that cannot support the published five-fold protocol."""
    issues = []
    values = dataframe[target]
    if values.isna().any() or values.astype(str).str.strip().eq("").any():
        return issues  # Missing targets are reported by the normal input checks.
    classification = problem_type == "Classification"
    if classification:
        text = values.astype(str)
        if text.ne(text.str.strip()).any():
            issues.append("Target class labels contain leading or trailing whitespace. Remove it in the CSV and use consistent, unambiguous class labels.")
        numeric = pd.to_numeric(values, errors="coerce")
        if numeric.notna().all() and not np.isfinite(numeric.to_numpy(dtype=float)).all():
            return issues + ["The target column contains infinite class values. Correct them in the CSV."]
        labels = _class_codes(values)
        if labels.nunique() < 2:
            return issues + ["Classification requires at least two distinct target classes. Correct the target column in the CSV."]
        display_labels = dict(zip(labels, values.astype(str)))
        too_small = labels.value_counts().loc[lambda counts: counts < CV_FOLDS]
        if not too_small.empty:
            details = [f"{display_labels[code]} ({int(count)} entries)" for code, count in too_small.items()]
            return issues + [f"Each target class needs at least {CV_FOLDS} training/CV entries, plus test entries. Classes with insufficient data in the CSV: {_examples(details)}. Add the missing class data before evaluating."]
    else:
        labels = pd.to_numeric(values, errors="coerce")
        if labels.isna().any() or not np.isfinite(labels.to_numpy(dtype=float)).all():
            return issues
        if labels.nunique() < 2:
            return ["The regression target is constant. The CSV must contain at least two distinct target values for model evaluation."]

    partition_columns = [column for column in dataframe.columns if str(column).casefold() == "set"]
    test = dataframe[partition_columns[0]].astype(str).str.strip().str.casefold().eq("test") if partition_columns else pd.Series(False, index=dataframe.index)
    manual = bool(test.any())
    if manual:
        training_values = labels.loc[~test]
        test_values = labels.loc[test]
        if len(test_values) < 2:
            issues.append("The Set column selects fewer than two test rows. Mark at least two rows as Test so test-set metrics can be evaluated.")
        if len(training_values) < CV_FOLDS:
            issues.append(f"The Set column leaves only {len(training_values)} training/CV row(s). At least {CV_FOLDS} non-Test rows are required for {CV_FOLDS}-fold cross-validation. Correct the partition in the CSV.")
    else:
        n_test = max(MIN_AUTOMATIC_TEST_ROWS, round(TEST_FRACTION * len(labels)))
        n_train = len(labels) - n_test
        if n_train < CV_FOLDS:
            return [f"The CSV has too few entries for the standard split: {n_test} test rows leave {max(0, n_train)} training/CV row(s). At least {CV_FOLDS} training/CV rows are required for {CV_FOLDS}-fold cross-validation. Supply a complete dataset with enough entries."]
        if not classification:
            capped = labels.drop([labels.idxmin(), labels.idxmax()])
            if capped.nunique() < 2:
                return issues + ["The regression target cannot support the automatic even split: removing its minimum and maximum entries leaves no target variation. Add representative target data or specify a usable Set partition in the corrected CSV."]
            return issues
        try:
            split = StratifiedShuffleSplit(n_splits=1, test_size=n_test, random_state=SEED)
            train_index, test_index = next(split.split(np.zeros((len(labels), 1)), labels))
            training_values, test_values = labels.iloc[train_index], labels.iloc[test_index]
        except ValueError:
            return ["The class counts cannot support CheckML's stratified training/test split. Each class must have enough entries for both the test set and five-fold cross-validation. Add the missing class data to the CSV."]

    if classification:
        counts = training_values.value_counts()
        missing_train = set(labels.unique()) - set(counts.index)
        insufficient = counts[counts < CV_FOLDS]
        display_labels = dict(zip(labels, values.astype(str)))
        if missing_train or not insufficient.empty:
            short_classes = [f"{display_labels[code]} ({int(counts.get(code, 0))} training entries)" for code in sorted(missing_train | set(insufficient.index), key=str)]
            issues.append(f"The training/CV partition must contain at least {CV_FOLDS} entries from every target class for stratified {CV_FOLDS}-fold cross-validation. Insufficient classes: {_examples(short_classes)}. Add class data or correct the Set partition; CheckML does not reduce the number of folds.")
        missing_test = set(labels.unique()) - set(test_values.unique())
        if missing_test:
            issues.append(f"The test partition does not contain every target class. Missing: {_examples(display_labels[code] for code in sorted(missing_test, key=str))}. Add representative test entries or correct the Set column in the CSV.")
    return issues
