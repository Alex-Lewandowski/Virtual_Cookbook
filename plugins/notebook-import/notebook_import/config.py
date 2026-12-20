"""Reading the import list from myst.yml (project.options.notebook_imports)."""

import fnmatch
import posixpath
import re
from dataclasses import dataclass, field
from urllib.parse import quote, unquote

import yaml

from .common import DEFAULT_DEST, LOCK_NAME, OPTIONS_KEY, ConfigError


GITHUB_URL = re.compile(
    r'^https?://github\.com/([^/]+)/([^/]+)/(?:blob|tree|raw)/([^/]+)/(.+)$'
)


RAW_GITHUB_URL = re.compile(r'^https?://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.+)$')


SETTINGS_KEYS = {'dest', 'on_error', 'sources'}
SOURCE_KEYS = {'url', 'repo', 'path', 'ref', 'include', 'exclude'}
ON_ERROR = ('warn', 'fail')


@dataclass
class Extra:
    """An `include:` entry: a path in the notebook's repo, or a URL, plus where it goes."""

    path: str = None  # file or folder in the notebook's own repository
    url: str = None  # GitHub file/folder URL in any repository, or any http(s) URL
    to: str = None  # destination, relative to the notebook's repository copy

    @property
    def github(self):
        """(owner, repo, ref, path) for a GitHub URL, else None."""
        if not self.url:
            return None
        url = self.url.split('#')[0].split('?')[0]
        m = GITHUB_URL.match(url) or RAW_GITHUB_URL.match(url)
        if not m:
            return None
        owner, repo, ref, path = m.groups()
        return owner, repo.removesuffix('.git'), ref, unquote(path).strip('/')


def safe_relpath(value, what):
    path = posixpath.normpath(str(value).strip().strip('/'))
    if not value or str(value).startswith('/') or path == '.' or path.startswith('..'):
        raise ValueError(f'{what} must be a relative path inside the repository: {value!r}')
    return path


def parse_include(item):
    if isinstance(item, str):
        if re.match(r'^https?://', item):
            return Extra(url=item)
        return Extra(path=safe_relpath(item, 'include path'))
    if isinstance(item, dict) and (item.get('url') or item.get('path')):
        unknown = set(item) - {'url', 'path', 'to'}
        if unknown:
            raise ValueError(f'unknown key(s) in include entry: {sorted(unknown)}')
        if item.get('url') and item.get('path'):
            raise ValueError('an include entry takes either url or path, not both')
        to = safe_relpath(item['to'], 'include "to"') if item.get('to') else None
        if item.get('path'):
            return Extra(path=safe_relpath(item['path'], 'include path'), to=to)
        if not re.match(r'^https?://', str(item['url'])):
            raise ValueError(f'include url must start with http:// or https://: {item["url"]}')
        return Extra(url=str(item['url']), to=to)
    raise ValueError(f'include entries must be a path, a URL, or a mapping with url/path and to: {item!r}')


@dataclass
class Source:
    owner: str
    repo: str
    ref: str
    path: str
    include: list = field(default_factory=list)
    exclude: list = field(default_factory=list)
    dest_dir: str = DEFAULT_DEST

    def excluded(self, path):
        """True if a path in the notebook's repository matches an `exclude:` pattern."""
        for pattern in self.exclude:
            folder = pattern.rstrip('/')
            if fnmatch.fnmatchcase(path, pattern) or path == folder or path.startswith(folder + '/'):
                return True
        return False

    @property
    def slug(self):
        return f'{self.owner}/{self.repo}'

    @property
    def dest(self):
        """Where the notebook is written, relative to the project root."""
        return self.dest_for(self.path)

    def dest_for(self, upstream_path):
        return posixpath.join(self.dest_dir, self.owner, self.repo, upstream_path)

    def blob_url(self, path=None, ref=None):
        return f'https://github.com/{self.slug}/blob/{quote(ref or self.ref)}/{quote(path or self.path)}'

    def tree_url(self, path, ref=None):
        return f'https://github.com/{self.slug}/tree/{quote(ref or self.ref)}/{quote(path)}'


@dataclass
class Settings:
    sources: list
    dest: str = DEFAULT_DEST
    on_error: str = 'warn'

    @property
    def lock_file(self):
        return posixpath.join(self.dest, LOCK_NAME)


def read_myst(path):
    try:
        return yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f'{path.name} is not valid YAML: {exc}') from None


def options_block(data):
    """The raw notebook_imports mapping from parsed myst.yml, or None if absent."""
    project = data.get('project') or {}
    options = project.get('options') or {}
    if OPTIONS_KEY in project and OPTIONS_KEY not in options:
        raise ConfigError(
            f'put {OPTIONS_KEY} under project.options in myst.yml, not directly under project'
        )
    return options.get(OPTIONS_KEY)


def parse_source(entry, dest):
    if isinstance(entry, str):
        entry = {'url': entry}
    if not isinstance(entry, dict):
        raise ValueError(f'expected a GitHub URL or a mapping, got {entry!r}')
    moved = {'title', 'group'} & set(entry)
    if moved:
        raise ValueError(
            f'{" and ".join(sorted(moved))} no longer go here; set the page title and its '
            'place in the table of contents in project.toc instead'
        )
    unknown = set(entry) - SOURCE_KEYS
    if unknown:
        raise ValueError(f'unknown key(s): {sorted(unknown)} (allowed: {sorted(SOURCE_KEYS)})')
    if entry.get('url'):
        url = str(entry['url']).split('#')[0].split('?')[0]
        m = GITHUB_URL.match(url)
        if not m:
            raise ValueError(f'not a GitHub file URL: {entry["url"]}')
        owner, repo, ref, path = m.groups()
    elif entry.get('repo') and entry.get('path'):
        try:
            owner, repo = str(entry['repo']).split('/')
        except ValueError:
            raise ValueError(f'repo must look like <owner>/<repo>: {entry["repo"]!r}') from None
        ref, path = 'main', str(entry['path'])
    else:
        raise ValueError('needs either url, or repo and path')
    src = Source(
        owner=owner,
        repo=repo.removesuffix('.git'),
        ref=str(entry.get('ref') or ref),
        path=unquote(path).strip('/'),
        include=[parse_include(item) for item in entry.get('include') or []],
        exclude=[safe_relpath(p, 'exclude pattern') for p in entry.get('exclude') or []],
        dest_dir=dest,
    )
    if not src.path.endswith('.ipynb'):
        raise ValueError(f'is not a notebook: {src.path}')
    return src


def parse_settings(block):
    """Build Settings from the raw notebook_imports mapping."""
    if block is None:
        return None
    if isinstance(block, list):
        block = {'sources': block}  # shorthand: notebook_imports: [url, url, ...]
    if not isinstance(block, dict):
        raise ConfigError(f'{OPTIONS_KEY} must be a mapping with a sources list')
    unknown = set(block) - SETTINGS_KEYS
    if unknown:
        raise ConfigError(f'{OPTIONS_KEY} has unknown key(s): {sorted(unknown)} (allowed: {sorted(SETTINGS_KEYS)})')

    try:
        dest = safe_relpath(block.get('dest') or DEFAULT_DEST, f'{OPTIONS_KEY}.dest')
    except ValueError as exc:
        raise ConfigError(str(exc)) from None
    on_error = block.get('on_error') or 'warn'
    if on_error not in ON_ERROR:
        raise ConfigError(f'{OPTIONS_KEY}.on_error must be one of {", ".join(ON_ERROR)}, not {on_error!r}')

    sources = []
    for i, entry in enumerate(block.get('sources') or [], start=1):
        try:
            sources.append(parse_source(entry, dest))
        except (KeyError, ValueError) as exc:
            raise ConfigError(f'{OPTIONS_KEY}.sources entry {i} is invalid: {exc}') from None
    dests = [s.dest for s in sources]
    dupes = {d for d in dests if dests.count(d) > 1}
    if dupes:
        raise ConfigError(f'{OPTIONS_KEY} lists the same notebook twice: {sorted(dupes)}')
    return Settings(sources=sources, dest=dest, on_error=on_error)


def load_settings(myst_path):
    """Settings from myst.yml at `myst_path`, or None if it has no notebook_imports block."""
    return parse_settings(options_block(read_myst(myst_path)))
