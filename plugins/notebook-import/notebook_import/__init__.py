"""Import notebooks from other GitHub repositories into a MyST / Jupyter Book 2 project.

Driven by the MyST plugin in ../notebook-import.mjs, which runs this package every
time the book is built (`myst build`, `myst start`, `jupyter book build`, ...).
It reads project.options.notebook_imports in myst.yml and, for every listed notebook:

* copies the latest upstream version to <dest>/<owner>/<repo>/<original path>
  (dest defaults to external/), mirroring the upstream layout so relative paths
  inside the notebook keep working;
* copies the images the notebook's Markdown cells reference (Markdown images, HTML
  <img> tags and MyST {figure}/{image} directives);
* copies the local Python modules the notebook imports (or %runs), and the modules
  those import in turn, at the same relative paths so the imports keep working;
* copies files in the notebook's repository that its code (or those modules) names
  by a literal path, such as "data/aoi.geojson", up to 10 MB each;
* copies anything listed under the notebook's `include:` key: paths in its own
  repository, files or folders from other GitHub repositories, or any URL;
* skips automatically found files that match its `exclude:` patterns;
* rewrites links to other upstream files that were not copied so they point at
  GitHub instead of breaking;
* inserts a note that credits the original notebook, its repository, license and
  the upstream commit it was copied from.

It then checks that every imported notebook is listed in project.toc, and that
the TOC doesn't point at imports that don't exist.

The run is deterministic: if nothing changed upstream, nothing changes on disk.
Files that a removed import used to bring in are deleted. If a notebook can't be
fetched, its last good copy is kept; with no earlier copy, a placeholder page
linking to the original is written so the book still builds.

Modules:
  config    reading the notebook_imports block in myst.yml
  upstream  fetching files from GitHub repositories and the web
  detect    finding the images, modules and data files a notebook needs
  notebook  editing notebook content (links, images, the Source note, placeholders)
  toc       checking myst.yml's table of contents
  sync      running it all

Requires Python 3.9+, git and PyYAML.
"""
