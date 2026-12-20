"""Checking that imported notebooks are listed in myst.yml's table of contents.

The plugin runs while MyST is reading myst.yml, so it can't add pages to the
table of contents itself: you list imported notebooks in project.toc, either one
by one (`- file: external/<owner>/<repo>/<path>`) or with a pattern
(`- pattern: external/<owner>/<repo>/**/*.ipynb`). This module checks the two
agree, so a forgotten entry or a typo is reported instead of silently missing.
"""

import posixpath
import re


def walk_toc(entries):
    """Yield ('file', path) and ('pattern', glob) for every entry in a MyST TOC."""
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        if entry.get('file'):
            yield 'file', posixpath.normpath(str(entry['file']).lstrip('./'))
        if entry.get('pattern'):
            yield 'pattern', str(entry['pattern']).lstrip('./')
        yield from walk_toc(entry.get('children'))


def glob_regex(pattern):
    """Translate a MyST TOC glob (*, ?, **) into a regex over '/'-separated paths."""
    out, i = '', 0
    while i < len(pattern):
        if pattern.startswith('**/', i):
            out += '(?:.*/)?'
            i += 3
        elif pattern.startswith('**', i):
            out += '.*'
            i += 2
        elif pattern[i] == '*':
            out += '[^/]*'
            i += 1
        elif pattern[i] == '?':
            out += '[^/]'
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + r'\Z')


def check_toc(myst_data, dest, imported):
    """Return (unlisted, unknown).

    unlisted: imported notebooks that no TOC file or pattern entry picks up.
    unknown:  TOC file entries inside `dest` that are not imported notebooks
              (or files copied with them), e.g. a typo or a removed import.
    """
    toc = (myst_data.get('project') or {}).get('toc')
    if toc is None:
        return [], []  # no explicit TOC: MyST lists every file it finds
    files, patterns = set(), []
    for kind, value in walk_toc(toc):
        if kind == 'file':
            files.add(value)
        else:
            patterns.append(glob_regex(value))

    def listed(path):
        stem = posixpath.splitext(path)[0]
        return path in files or stem in files or any(p.match(path) for p in patterns)

    unlisted = sorted(p for p in imported if not listed(p))
    unknown = sorted(
        f for f in files
        if f.startswith(dest.rstrip('/') + '/')
        and f not in imported
        and not any(posixpath.splitext(i)[0] == f for i in imported)
    )
    return unlisted, unknown
