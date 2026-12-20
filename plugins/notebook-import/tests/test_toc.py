import pytest
from conftest import myst_config

from notebook_import.toc import check_toc, glob_regex, walk_toc

A = 'external/Org/Repo/nbs/a.ipynb'
B = 'external/Org/Repo/b.ipynb'
C = 'external/Other/Lib/c.ipynb'


def check(toc, imported=(A, B, C)):
    return check_toc(myst_config({}, toc), 'external', set(imported))


def test_walk_toc_finds_nested_files_and_patterns():
    toc = [{'file': './README.md'}, {'title': 'T', 'children': [{'file': A}, {'pattern': 'x/*.md'}]}]
    assert list(walk_toc(toc)) == [('file', 'README.md'), ('file', A), ('pattern', 'x/*.md')]


@pytest.mark.parametrize('pattern, path, hit', [
    ('external/**/*.ipynb', A, True),
    ('external/**/*.ipynb', B, True),
    ('external/Org/Repo/*.ipynb', A, False),
    ('external/Org/Repo/*.ipynb', B, True),
    ('external/Org/**', A, True),
    ('external/Org/Repo/?.ipynb', B, True),
    ('external/**/*.md', A, False),
])
def test_glob(pattern, path, hit):
    assert bool(glob_regex(pattern).match(path)) is hit


def test_everything_listed():
    toc = [{'title': 'Imported', 'children': [{'file': A}, {'file': B, 'title': 'Bee'}, {'pattern': 'external/Other/**/*.ipynb'}]}]
    assert check(toc) == ([], [])


def test_entry_without_extension_counts():
    assert check([{'file': A.removesuffix('.ipynb')}], [A]) == ([], [])


def test_unlisted_and_unknown():
    typo = 'external/Org/Repo/nbs/aa.ipynb'
    assert check([{'file': typo}, {'file': B}]) == ([A, C], [typo])


def test_files_outside_dest_are_not_checked():
    assert check([{'file': 'notebooks/mine.ipynb'}], []) == ([], [])


def test_no_toc_means_nothing_to_check():
    data = myst_config({})
    del data['project']['toc']
    assert check_toc(data, 'external', {A}) == ([], [])
