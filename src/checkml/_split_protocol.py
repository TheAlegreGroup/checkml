"""Interpretation guidance for an explicitly supplied Set partition."""
from pathlib import Path
import re

USER_SET_TITLE = 'User-defined Set split'
USER_SET_WARNING = 'User-defined Set split: scores may not be calibrated'
CUSTOM_CV_WARNING = 'User-defined CV repetitions or folds: scores may not be calibrated'
CUSTOM_SEED_WARNING = 'User-defined evaluation seed: scores may not be calibrated'


def uses_user_set():
    """Only a Set partition actually used by CHECKML triggers the notice."""
    path = Path('CHECKML/CHECKML_data.dat')
    return path.is_file() and "Using the 'Set' column" in path.read_text(encoding='utf-8', errors='replace')


def user_set_notice(kind='reg'):
    standard = 'stratified' if kind == 'clas' else 'equidistant'
    return (
        f"Your Set column defines the test partition instead of CheckML's standard {standard} split, "
        'so scores may not be calibrated. You may wish to interpret them only with a clear chemical-ML '
        'rationale, suitable test-set coverage, checks for leakage, and independent assessment of any '
        'critical split dependence.'
    )


def evaluation_notice(data, suffix, kind='reg'):
    """One compact banner combines any custom Set, CV and seed settings."""
    get = lambda key: data.get(f'{key}_{suffix}')
    issues, titles, warnings = [], [], []
    if get('user_defined_set'):
        standard = 'stratified' if kind == 'clas' else 'equidistant'
        issues.append(f"Your Set column defines the test partition instead of CheckML's standard {standard} split.")
        titles.append(USER_SET_TITLE)
        warnings.append(USER_SET_WARNING)
    match = re.search(r'(\d+)x (\d+)-fold', str(get('cv_type') or ''))
    if match and (int(match[1]), int(match[2])) != (10, 5):
        issues.append(f'CV uses {match[1]} repetitions and {match[2]} folds (standard: 10 repetitions and 5 folds).')
        titles.append('User-defined cross-validation')
        warnings.append(CUSTOM_CV_WARNING)
    seed = get('seed')
    if seed is not None and int(seed) != 0:
        issues.append(f'The evaluation seed is {seed} (standard: 0).')
        titles.append('User-defined evaluation seed')
        warnings.append(CUSTOM_SEED_WARNING)
    if not issues:
        return None
    guidance = ('Scores may not be calibrated. You may wish to interpret them only with a clear '
                'chemical-ML rationale, suitable test-set coverage, checks for leakage, and independent '
                'assessment of any critical split dependence.')
    return dict(title=titles[0] if len(titles)==1 else 'User-defined evaluation settings',
                text=' '.join(issues+[guidance]), warnings=warnings)
