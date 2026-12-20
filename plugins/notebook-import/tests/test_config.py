import pytest
import yaml
from conftest import myst_config

from notebook_import.common import ConfigError
from notebook_import.config import Extra, load_settings, parse_include, parse_settings


def write(tmp_path, imports, raw=None):
    path = tmp_path / 'myst.yml'
    path.write_text(yaml.safe_dump(raw if raw is not None else myst_config(imports)))
    return path


def test_reads_url_entries_with_options(tmp_path):
    settings = load_settings(write(tmp_path, {
        'sources': [
            'https://github.com/Org/Repo/blob/main/nbs/a.ipynb',
            {'url': 'https://github.com/Org/Other.git/blob/dev/b%20c.ipynb#top', 'ref': 'v1.0'},
            {'repo': 'Org/Third', 'path': 'x/c.ipynb'},
        ],
    }))
    a, b, c = settings.sources
    assert (a.owner, a.repo, a.ref, a.path) == ('Org', 'Repo', 'main', 'nbs/a.ipynb')
    assert a.dest == 'external/Org/Repo/nbs/a.ipynb'
    assert (b.repo, b.ref, b.path) == ('Other', 'v1.0', 'b c.ipynb')
    assert (c.slug, c.ref, c.path) == ('Org/Third', 'main', 'x/c.ipynb')
    assert (settings.dest, settings.on_error) == ('external', 'warn')
    assert settings.lock_file == 'external/.notebook-import.lock.json'


def test_dest_and_on_error(tmp_path):
    settings = load_settings(write(tmp_path, {
        'dest': 'imported/', 'on_error': 'fail',
        'sources': ['https://github.com/Org/Repo/blob/main/a.ipynb'],
    }))
    assert settings.on_error == 'fail'
    assert settings.sources[0].dest == 'imported/Org/Repo/a.ipynb'


def test_list_shorthand():
    settings = parse_settings(['https://github.com/Org/Repo/blob/main/a.ipynb'])
    assert [s.path for s in settings.sources] == ['a.ipynb']


def test_no_block_means_no_settings(tmp_path):
    assert load_settings(write(tmp_path, None)) is None


def test_block_directly_under_project_is_reported(tmp_path):
    raw = myst_config()
    raw['project']['notebook_imports'] = {'sources': []}
    with pytest.raises(ConfigError, match='under project.options'):
        load_settings(write(tmp_path, None, raw))


@pytest.mark.parametrize('entry, message', [
    ({'url': 'https://example.org/a.ipynb'}, 'not a GitHub file URL'),
    ({'url': 'https://github.com/Org/Repo/blob/main/script.py'}, 'is not a notebook'),
    ({'url': 'https://github.com/Org/Repo/blob/main/a.ipynb', 'include': ['../x']}, 'relative path'),
    ({'url': 'https://github.com/Org/Repo/blob/main/a.ipynb', 'exclude': ['/etc']}, 'relative path'),
    ({'url': 'https://github.com/Org/Repo/blob/main/a.ipynb', 'title': 'A'}, 'project.toc'),
    ({'url': 'https://github.com/Org/Repo/blob/main/a.ipynb', 'colour': 'red'}, 'unknown key'),
    ({'repo': 'just-a-name', 'path': 'a.ipynb'}, '<owner>/<repo>'),
    ({'ref': 'main'}, 'needs either url'),
])
def test_rejects_invalid_entries(entry, message):
    with pytest.raises(ConfigError, match=message):
        parse_settings({'sources': [entry]})


@pytest.mark.parametrize('block, message', [
    ({'sources': [], 'toc_section': 'X'}, 'unknown key'),
    ({'sources': [], 'on_error': 'explode'}, 'on_error'),
    ({'sources': [], 'dest': '../outside'}, 'relative path'),
    ('nope', 'must be a mapping'),
])
def test_rejects_invalid_settings(block, message):
    with pytest.raises(ConfigError, match=message):
        parse_settings(block)


def test_rejects_duplicate_notebooks():
    url = 'https://github.com/Org/Repo/blob/main/a.ipynb'
    with pytest.raises(ConfigError, match='same notebook twice'):
        parse_settings({'sources': [url, {'url': url}]})


@pytest.mark.parametrize('item, expected', [
    ('data/sample.csv', Extra(path='data/sample.csv')),
    ('data/aoi/', Extra(path='data/aoi')),
    ('https://example.org/x.csv', Extra(url='https://example.org/x.csv')),
    ({'path': 'a.csv', 'to': 'b/a.csv'}, Extra(path='a.csv', to='b/a.csv')),
    ({'url': 'https://example.org/x.csv', 'to': 'data/x.csv'}, Extra(url='https://example.org/x.csv', to='data/x.csv')),
])
def test_include_forms(item, expected):
    assert parse_include(item) == expected


@pytest.mark.parametrize('item, message', [
    ('../outside', 'relative path'),
    ('/etc/passwd', 'relative path'),
    ({'url': 'ftp://example.org/x'}, 'http'),
    ({'url': 'https://a', 'path': 'b'}, 'not both'),
    ({'path': 'a', 'extra': 1}, 'unknown key'),
    ({'to': 'x'}, 'must be a path'),
    ({'path': 'a', 'to': '../b'}, 'relative path'),
])
def test_include_rejects(item, message):
    with pytest.raises(ValueError, match=message):
        parse_include(item)


@pytest.mark.parametrize('url, expected', [
    ('https://github.com/Org/Lib/blob/main/data/x.csv', ('Org', 'Lib', 'main', 'data/x.csv')),
    ('https://github.com/Org/Lib/tree/v2/data/', ('Org', 'Lib', 'v2', 'data')),
    ('https://raw.githubusercontent.com/Org/Lib/main/x%20y.csv', ('Org', 'Lib', 'main', 'x y.csv')),
    ('https://example.org/x.csv', None),
])
def test_include_github_urls(url, expected):
    assert Extra(url=url).github == expected


def test_exclude_matching():
    (src,) = parse_settings({'sources': [{
        'url': 'https://github.com/Org/Repo/blob/main/a.ipynb',
        'exclude': ['data/big.h5', 'assets/', 'img/*.gif'],
    }]}).sources
    assert src.excluded('data/big.h5')
    assert src.excluded('assets/logo.png')
    assert src.excluded('assets/deep/logo.png')
    assert src.excluded('img/anim.gif')
    assert not src.excluded('data/small.csv')
    assert not src.excluded('assets_old/logo.png')
    assert not src.excluded('img/still.png')
