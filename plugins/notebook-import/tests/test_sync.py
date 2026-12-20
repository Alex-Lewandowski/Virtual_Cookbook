"""End-to-end runs of the whole import against fake upstream repositories."""

import json

import pytest
import yaml
from conftest import notebook, read_notebook, text_of

from notebook_import import sync
from notebook_import.common import ConfigError
from notebook_import.notebook import ATTRIBUTION_KEY

NB_URL = 'https://github.com/Org/Repo/blob/main/nbs/demo.ipynb'
DEST = 'external/Org/Repo'
LOCK = 'external/.notebook-import.lock.json'

DEMO = notebook(
    ('markdown', '# Demo\n\nIntro.\n\n![logo](img/logo.png) ![anim](img/anim.gif)\n'),
    ('code', (
        'import sys\nsys.path.insert(0, "..")\nfrom util.io import load\n'
        'df = load("data/table.csv")\nbig = "data/big.tif"\nmask = "data/mask.npy"\n'
    )),
)

REPO = {
    'LICENSE': 'MIT',
    'nbs/demo.ipynb': json.dumps(DEMO),
    'nbs/img/logo.png': 'PNG',
    'nbs/img/anim.gif': 'GIF',
    'nbs/data/table.csv': 'a,b',
    'nbs/data/mask.npy': 'NPY',
    'nbs/data/big.tif': b'0' * (sync.AUTO_MAX_BYTES + 1),
    'util/__init__.py': '',
    'util/io.py': 'from .plot import show\n',
    'util/plot.py': '',
    'util/unused.py': '',
    'docs/extra/one.txt': '1',
}


def snapshot(root):
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted(root.rglob('*'))
        if p.is_file()
    }


def test_full_import(cookbook, configure, upstreams, capsys):
    upstreams.add('Org/Repo', REPO)
    configure([NB_URL])
    myst_before = (cookbook / 'myst.yml').read_text()
    result = sync.run(cookbook, upstreams)
    assert result.ok and (result.imported, result.total) == (1, 1)

    files = sorted(p for p in snapshot(cookbook) if p.startswith('external/Org'))
    assert files == [
        f'{DEST}/nbs/data/mask.npy',
        f'{DEST}/nbs/data/table.csv',
        f'{DEST}/nbs/demo.ipynb',
        f'{DEST}/nbs/img/anim.gif',
        f'{DEST}/nbs/img/logo.png',
        f'{DEST}/util/__init__.py',
        f'{DEST}/util/io.py',
        f'{DEST}/util/plot.py',
    ]
    assert 'not copying nbs/data/big.tif automatically' in capsys.readouterr().out

    nb = read_notebook(cookbook / DEST / 'nbs/demo.ipynb')
    assert ATTRIBUTION_KEY in nb['cells'][1]['metadata']
    assert 'every time this book is built' in text_of(nb['cells'][1])
    lock = json.loads((cookbook / LOCK).read_text())
    assert sorted(lock['notebooks'][f'{DEST}/nbs/demo.ipynb']['files']) == files
    # The plugin never edits myst.yml.
    assert (cookbook / 'myst.yml').read_text() == myst_before


def test_second_run_changes_nothing(cookbook, configure, upstreams):
    upstreams.add('Org/Repo', REPO)
    configure([NB_URL])
    sync.run(cookbook, upstreams)
    before = snapshot(cookbook)
    sync.run(cookbook, upstreams)
    assert snapshot(cookbook) == before


def test_removing_a_source_removes_its_files(cookbook, configure, upstreams):
    upstreams.add('Org/Repo', REPO)
    configure([NB_URL])
    sync.run(cookbook, upstreams)
    configure([])
    assert sync.run(cookbook, upstreams).ok
    assert not (cookbook / 'external/Org').exists()


def test_custom_dest(cookbook, configure, upstreams):
    upstreams.add('Org/Repo', REPO)
    configure([NB_URL], toc=[{'file': 'imported/Org/Repo/nbs/demo.ipynb'}], dest='imported')
    assert sync.run(cookbook, upstreams).ok
    assert (cookbook / 'imported/Org/Repo/nbs/demo.ipynb').exists()
    assert (cookbook / 'imported/.notebook-import.lock.json').exists()
    assert not (cookbook / 'external').exists()


def test_include_and_exclude(cookbook, configure, upstreams, monkeypatch):
    upstreams.add('Org/Repo', REPO)
    upstreams.add('Other/Lib', {'lookup/a.csv': 'A', 'lookup/more/b.csv': 'B'})
    monkeypatch.setattr(sync, 'download', lambda url: f'downloaded {url}'.encode())
    configure([{
        'url': NB_URL,
        'exclude': ['nbs/img/*.gif', 'util/plot.py', 'nbs/data/table.csv', 'nbs/data/mask.npy'],
        'include': [
            'docs/extra',
            'nbs/data/table.csv',  # include wins over exclude
            'nbs/data/big.tif',  # include ignores the automatic size limit
            {'url': 'https://github.com/Other/Lib/tree/main/lookup', 'to': 'nbs/lookup'},
            {'url': 'https://example.org/files/remote.csv'},
            {'url': 'https://example.org/files/remote.csv', 'to': 'nbs/data/renamed.csv'},
        ],
    }])
    assert sync.run(cookbook, upstreams).ok
    files = snapshot(cookbook)

    assert f'{DEST}/docs/extra/one.txt' in files
    assert f'{DEST}/nbs/data/table.csv' in files
    assert f'{DEST}/nbs/data/big.tif' in files
    assert files[f'{DEST}/nbs/lookup/a.csv'] == b'A'
    assert files[f'{DEST}/nbs/lookup/more/b.csv'] == b'B'
    assert files[f'{DEST}/nbs/remote.csv'] == b'downloaded https://example.org/files/remote.csv'
    assert f'{DEST}/nbs/data/renamed.csv' in files

    assert f'{DEST}/util/plot.py' not in files
    assert f'{DEST}/nbs/data/mask.npy' not in files
    assert f'{DEST}/nbs/img/anim.gif' not in files
    nb = read_notebook(cookbook / DEST / 'nbs/demo.ipynb')
    intro = text_of(nb['cells'][2])
    assert '![anim](https://raw.githubusercontent.com/Org/Repo/main/nbs/img/anim.gif)' in intro
    assert '![logo](img/logo.png)' in intro


def test_failed_source_keeps_last_good_copy(cookbook, configure, upstreams):
    repo = upstreams.add('Org/Repo', REPO)
    configure([NB_URL])
    sync.run(cookbook, upstreams)
    before = snapshot(cookbook)

    del repo.files['nbs/demo.ipynb']  # the notebook disappears upstream
    result = sync.run(cookbook, upstreams)
    assert not result.ok and result.failed == [f'{DEST}/nbs/demo.ipynb']
    assert snapshot(cookbook) == before


def test_failure_without_earlier_copy_writes_placeholder(cookbook, configure, upstreams, capsys):
    missing = 'https://github.com/Missing/Repo/blob/main/x.ipynb'
    configure([missing])
    result = sync.run(cookbook, upstreams)
    assert result.failed == ['external/Missing/Repo/x.ipynb']
    nb = read_notebook(cookbook / 'external/Missing/Repo/x.ipynb')
    assert nb['metadata'][ATTRIBUTION_KEY]['placeholder'] is True
    text = text_of(nb['cells'][0])
    assert text.startswith('# x\n') and missing in text and 'not found' in text

    # Still failing: the placeholder is not mistaken for a good copy to keep.
    assert sync.run(cookbook, upstreams).failed == ['external/Missing/Repo/x.ipynb']
    assert 'keeping the copy' not in capsys.readouterr().out

    # Once the repository exists, the real notebook replaces the placeholder.
    upstreams.add('Missing/Repo', {'x.ipynb': json.dumps(notebook(('markdown', '# Real')))})
    assert sync.run(cookbook, upstreams).ok
    nb = read_notebook(cookbook / 'external/Missing/Repo/x.ipynb')
    assert ATTRIBUTION_KEY not in nb['metadata']
    assert text_of(nb['cells'][0]) == '# Real'


def test_one_failure_does_not_stop_the_others(cookbook, configure, upstreams):
    upstreams.add('Org/Repo', REPO)
    configure(['https://github.com/Missing/Repo/blob/main/x.ipynb', NB_URL])
    result = sync.run(cookbook, upstreams)
    assert not result.ok and result.imported == 1
    assert (cookbook / DEST / 'nbs/demo.ipynb').exists()


def test_on_error_fail_asks_to_stop_the_build(cookbook, configure, upstreams):
    configure(['https://github.com/Missing/Repo/blob/main/x.ipynb'], on_error='fail')
    assert sync.run(cookbook, upstreams).stop_build
    configure(['https://github.com/Missing/Repo/blob/main/x.ipynb'])
    assert not sync.run(cookbook, upstreams).stop_build


def test_toc_problems_are_reported(cookbook, configure, upstreams, capsys):
    upstreams.add('Org/Repo', REPO)
    typo = f'{DEST}/nbs/dem0.ipynb'
    configure([NB_URL], toc=[{'file': typo}])
    result = sync.run(cookbook, upstreams)
    assert result.unlisted == [f'{DEST}/nbs/demo.ipynb']
    assert result.unknown == [typo] and not result.ok
    out = capsys.readouterr().out
    assert 'not in project.toc' in out and 'no import' in out


def test_toc_may_list_other_files_copied_with_a_notebook(cookbook, configure, upstreams):
    upstreams.add('Org/Repo', REPO)
    configure([NB_URL], toc=[{'file': f'{DEST}/nbs/demo.ipynb'}, {'file': f'{DEST}/nbs/data/table.csv'}])
    result = sync.run(cookbook, upstreams)
    assert result.ok and result.unknown == []


def test_no_imports_block(cookbook, upstreams):
    result = sync.run(cookbook, upstreams)
    assert result.ok and result.total == 0
    assert not (cookbook / 'external').exists()


def test_invalid_config_raises(cookbook):
    data = yaml.safe_load((cookbook / 'myst.yml').read_text())
    data['project']['options'] = {'notebook_imports': {'sources': ['https://example.org/x.ipynb']}}
    (cookbook / 'myst.yml').write_text(yaml.safe_dump(data))
    with pytest.raises(ConfigError, match='not a GitHub file URL'):
        sync.run(cookbook)
