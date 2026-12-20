"""Running an import: copying each source's files, cleaning up, and checking the TOC."""

import json
import posixpath
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from .common import MYST_FILE, ConfigError, error, log, warn
from .config import options_block, parse_settings, read_myst
from .detect import find_data_files, find_images, find_local_code
from .notebook import (
    attribution_cell,
    dump_notebook,
    insert_attribution,
    placeholder_notebook,
    point_images_at,
    rewrite_links,
)
from .toc import check_toc
from .upstream import LFS_POINTER, Upstream, download, read_blob


# Files a notebook's code mentions are copied automatically only up to this size;
# list bigger ones under `include:` if you really want them in the book.
AUTO_MAX_BYTES = 10 * 1024 * 1024


@dataclass
class Result:
    """What an import run did. `ok` is False if anything needs attention."""

    imported: int = 0
    total: int = 0
    failed: list = field(default_factory=list)  # notebook paths that couldn't be refreshed
    unlisted: list = field(default_factory=list)  # imported but not in the TOC
    unknown: list = field(default_factory=list)  # in the TOC under dest, but missing
    on_error: str = 'warn'

    @property
    def ok(self):
        return not (self.failed or self.unknown)

    @property
    def stop_build(self):
        return self.on_error == 'fail' and not self.ok


def write_file(root, rel, data, written):
    if written.get(rel) is not None and written[rel] != data:
        raise RuntimeError(f'two sources want to write different content to {rel}')
    written[rel] = data
    path = root / rel
    if path.exists() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    log(f'  updated {rel}')


def copy_from_repo(upstream, path, to, copy, where):
    """Copy a file or folder from a repository; `to` renames or relocates it."""
    kind = upstream.kind(path)
    if kind is None:
        warn(f'{where}: not found in {upstream.slug}: {path}')
        return
    for f in [path] if kind == 'blob' else upstream.files_under(path):
        if to is None:
            dest = f
        elif kind == 'blob':
            dest = to
        else:
            dest = posixpath.join(to, posixpath.relpath(f, path))
        copy(dest, read_blob(upstream, f))


def sync_source(root, src, upstream, written, get_upstream):
    if upstream.kind(src.path) != 'blob':
        raise RuntimeError(f'{src.path} not found in {src.slug}@{src.ref}')
    commit, date = upstream.last_change(src.path)
    nb = json.loads(upstream.read(src.path))
    where = f'{src.slug}/{src.path}'

    # Paths of everything copied, relative to this notebook's repository copy.
    files = set()

    def copy(dest, data):
        write_file(root, src.dest_for(dest), data, written)
        files.add(dest)

    # 1. Files listed under `include:`, copied whatever their size.
    for inc in src.include:
        if inc.path:
            copy_from_repo(upstream, inc.path, inc.to, copy, where)
        elif inc.github:
            owner, repo, ref, path = inc.github
            other = upstream if (owner, repo, ref) == (src.owner, src.repo, src.ref) else get_upstream(owner, repo, ref)
            copy_from_repo(other, path, inc.to, copy, where)
        else:
            name = posixpath.basename(unquote(urlparse(inc.url).path)) or 'download'
            copy(inc.to or posixpath.join(posixpath.dirname(src.path), name), download(inc.url))

    # Steps 2-4 find files automatically; `exclude:` patterns override them,
    # but anything listed under `include:` (already copied above) is kept.

    # 2. Images used in Markdown cells. Excluded ones are shown from GitHub instead.
    remote_images = {}
    for target, resolved in sorted(find_images(nb, src.path)):
        if resolved in files:
            continue
        if upstream.kind(resolved) != 'blob':
            warn(f'{where}: image not found upstream: {target}')
        elif src.excluded(resolved):
            remote_images[target] = (
                f'https://raw.githubusercontent.com/{src.slug}/{quote(src.ref)}/{quote(resolved)}'
            )
        else:
            copy(resolved, read_blob(upstream, resolved))
    point_images_at(nb, remote_images)

    # 3. Local Python modules the notebook imports.
    code_files = find_local_code(nb, src.path, upstream, skip=src.excluded)
    for path in code_files:
        if path not in files:
            copy(path, read_blob(upstream, path))

    # 4. Files the notebook's (or its modules') code names by a literal path.
    for path in find_data_files(nb, src.path, code_files, upstream):
        if path in files or src.excluded(path):
            continue
        data = upstream.read(path)
        if data.startswith(LFS_POINTER) or len(data) > AUTO_MAX_BYTES:
            warn(
                f'{where}: not copying {path} automatically because it is over 10 MB or stored with Git LFS; '
                'list it under include: to copy it anyway'
            )
            continue
        copy(path, data)

    rewrite_links(nb, src, upstream, files | {src.path})
    insert_attribution(nb, attribution_cell(nb, src, upstream, commit, date))
    write_file(root, src.dest, dump_notebook(nb), written)

    return {
        'source': src.blob_url(),
        'commit': commit,
        'files': sorted([src.dest] + [src.dest_for(f) for f in files]),
    }


def short(exc, limit=300):
    text = ' '.join(str(exc).split())
    return text if len(text) <= limit else text[: limit - 1] + '…'


def remove_stale(root, dest, old, new):
    """Delete files that only removed or changed sources brought in."""
    keep = {f for entry in new.values() for f in entry['files']}
    stale = {f for entry in old.values() for f in entry['files']} - keep
    for rel in sorted(stale):
        path = root / rel
        if path.exists():
            path.unlink()
            log(f'  removed {rel}')
        parent = path.parent
        while parent != root / dest and parent.exists() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent


def run(root, make_upstream=Upstream):
    """Import every notebook listed in the myst.yml at `root`; return a Result.

    `make_upstream(owner, repo, ref, workdir)` opens an upstream repository; tests
    pass a stand-in so no network access is needed.
    Raises ConfigError if the notebook_imports block in myst.yml is invalid.
    """
    root = Path(root)
    myst_path = root / MYST_FILE
    if not myst_path.exists():
        raise ConfigError(f'no {MYST_FILE} in {root}')
    myst_data = read_myst(myst_path)
    settings = parse_settings(options_block(myst_data))
    if settings is None:
        log(f'no project.options.notebook_imports in {MYST_FILE}; nothing to import')
        return Result()

    sources = settings.sources
    lock = root / settings.lock_file
    old_lock = json.loads(lock.read_text()) if lock.exists() else {'notebooks': {}}
    old = old_lock.get('notebooks', {})
    result = Result(total=len(sources), on_error=settings.on_error)

    new, written = {}, {}
    upstreams = {}
    with tempfile.TemporaryDirectory() as tmp:

        def get_upstream(owner, repo, ref):
            key = (owner.lower(), repo.lower(), ref)
            if key not in upstreams:
                upstreams[key] = make_upstream(owner, repo, ref, tmp)
            return upstreams[key]

        for src in sources:
            log(f'{src.slug}: {src.path} ({src.ref})')
            try:
                upstream = get_upstream(src.owner, src.repo, src.ref)
                new[src.dest] = sync_source(root, src, upstream, written, get_upstream)
                result.imported += 1
            except Exception as exc:
                result.failed.append(src.dest)
                if old.get(src.dest, {}).get('commit') and (root / src.dest).exists():
                    # Keep the last good copy, and everything that came with it.
                    error(f'{src.slug}/{src.path}: {short(exc)}; keeping the copy from the last successful import')
                    new[src.dest] = old[src.dest]
                    written.update({f: None for f in old[src.dest]['files']})
                else:
                    # Nothing to fall back on: write a page that links to the original,
                    # so the table of contents entry still works.
                    error(f'{src.slug}/{src.path}: {short(exc)}; showing a placeholder page instead')
                    write_file(root, src.dest, dump_notebook(placeholder_notebook(src, short(exc))), written)
                    new[src.dest] = {'source': src.blob_url(), 'commit': None, 'files': [src.dest]}

    remove_stale(root, settings.dest, old, new)

    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({'notebooks': new}, indent=2, sort_keys=True) + '\n')

    unlisted, unknown = check_toc(myst_data, settings.dest, {s.dest for s in sources})
    result.unlisted = unlisted
    result.unknown = [f for f in unknown if not (root / f).exists()]
    for f in result.unlisted:
        warn(
            f'{f} was imported but is not in project.toc, so it will not appear in the book. '
            f'Add "- file: {f}" (or a pattern that matches it) to the toc in {MYST_FILE}.'
        )
    for f in result.unknown:
        error(
            f'project.toc lists {f}, but no import in project.options.notebook_imports provides it. '
            'Check the path for typos, or remove the entry if you removed its import.'
        )

    log(f'imported {result.imported} of {result.total} notebooks')
    return result
