import runpy
from pathlib import Path
project = 'CheckML'
author = 'The Alegre Group'
copyright = '2026, The Alegre Group'
release = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'src/checkml/_version.py'))['__version__']
extensions = ['sphinx.ext.autosectionlabel', 'sphinx_design', 'sphinx_rtd_theme', 'myst_parser']
autosectionlabel_prefix_document = True
html_theme = 'sphinx_rtd_theme'
exclude_patterns = ['_build']
smartquotes = False

source_suffix = {'.rst': 'restructuredtext', '.md': 'markdown'}
html_static_path = ['_static']
html_js_files = ['score_redirects.js']
html_css_files = ['checkml_figures.css', 'checkml_home.css']
