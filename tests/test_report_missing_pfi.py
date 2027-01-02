"""Report discovery accepts algorithms for which strict PFI reduction is unavailable."""
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from checkml.report import report
from robert.generate import generate
from robert.verify import verify
from robert.predict import predict


@pytest.mark.parametrize('model_name', [None, 'MVL'])
def test_variant_discovery_requires_a_parameter_file(tmp_path, model_name):
    root = tmp_path / 'GENERATE/Best_model'
    obj = report.__new__(report)
    obj.args = SimpleNamespace(params_dir=str(root))
    folder = (root / 'PFI' if model_name is None else root.with_name('All_models') / 'PFI/MVL')
    folder.mkdir(parents=True)
    assert not obj._variant_available('PFI', model_name)
    (folder / 'MVL_PFI_db.csv').write_text('x,y\n1,2\n')
    assert not obj._variant_available('PFI', model_name)
    (folder / 'MVL_PFI.csv').write_text('model\nMVL\n')
    assert obj._variant_available('PFI', model_name)


@pytest.mark.parametrize('all_models', [True, False])
def test_full_report_without_pfi_publishes_only_no_pfi(tmp_path, monkeypatch, all_models):
    monkeypatch.chdir(tmp_path)
    rng = np.random.default_rng(815)
    x = rng.normal(size=24)
    pd.DataFrame(dict(x=x, target=2*x+rng.normal(0, .1, len(x)),
                      Name=[f'p{i:03}' for i in range(len(x))])).to_csv('input.csv', index=False)
    generate(csv_name='input.csv', y='target', names='Name', model=['MVL'], auto_type=False,
             # Exercise missing-variant report discovery on both older and newer
             # supported backends, independently of their automatic PFI policy.
             pfi_filter=False, all_models=all_models, kfold=3, repeat_kfolds=1,
             output_mode='scores', ml_workers=1)
    verify(all_models=all_models, output_mode='full')
    predict(all_models=all_models, output_mode='full')
    result = report(all_models=all_models)
    assert not any('PFI' in variants for variants in result.results.values())
    assert any('No PFI' in variants for variants in result.results.values())
    pdfs = [Path(row.pdf) for variants in result.results.values() for row in variants.values() if row.pdf]
    assert len(pdfs) == 1
    assert pdfs[0].is_file()
    assert pdfs[0].with_name(pdfs[0].stem + '_methods.docx').is_file()
