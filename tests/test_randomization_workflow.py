"""Exercise the complete PDF and public-results warning path for both problem types."""
import json
from pathlib import Path

import fitz
import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import Ridge, LogisticRegression

from checkml._workflow import checkml


@pytest.mark.parametrize('problem', ['reg', 'clas'])
def test_xshuffle_failure_reaches_pdf_and_public_warning_json(tmp_path, monkeypatch, problem):
    monkeypatch.chdir(tmp_path)
    rng = np.random.default_rng(42)
    frame = pd.DataFrame(rng.normal(size=(80, 3)), columns=['a', 'b', 'c'])
    # Deliberately suppress descriptor effects so the X baseline must compete.
    frame['target'] = rng.normal(size=len(frame)) if problem == 'reg' else (np.arange(len(frame)) % 3 == 0).astype(int)
    frame['Name'] = [f'row-{i}' for i in range(len(frame))]
    frame.to_csv('input.csv', index=False)
    estimator = Ridge(alpha=1e8, random_state=0) if problem == 'reg' else LogisticRegression(C=1e-8, max_iter=1000, random_state=0)
    run = checkml(csv_name='input.csv', names='Name', y='target', type=problem,
                  model_obj=estimator)
    message = 'No meaningful improvement over the X-shuffle baseline (Section B.1)'
    result = run.results['No PFI']
    saved = json.loads(Path('CHECKML/checkml_results.json').read_text(encoding='utf-8'))['No PFI']
    assert message in result.warnings.severe
    assert message in saved['warnings']['severe']
    controls = saved['raw']['randomization_controls']
    assert controls['seeds'] == [0, 1, 2, 3, 4]
    assert controls['x_shuffle']['status'] == 'failed'
    assert controls['x_shuffle']['scored'] is False
    for kind in ('x_shuffle', 'y_shuffle'):
        assert len(controls[kind]['values']) == 5
        assert controls[kind]['sd'] == pytest.approx(np.std(controls[kind]['values'], ddof=1))
    with fitz.open(result.pdf) as pdf:
        text = ' '.join(' '.join(page.get_text().split()) for page in pdf)
    # Native PDF tables place the section reference in a separate column.
    assert message.removesuffix(' (Section B.1)') + ' Severe B.1' in text
