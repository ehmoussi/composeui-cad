"""Sphinx configuration of the ComposeUI CAD documentation (`make docs`)."""

from __future__ import annotations

import posixpath
import re
from importlib.metadata import version as package_version
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sphinx.application import Sphinx

project = "ComposeUI CAD"
author = "El Hadi Moussi"
project_copyright = f"2026, {author}"
release = package_version("composeui-cad")
version = release

extensions = [
    "myst_parser",
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.viewcode",
]

source_suffix = {".md": "markdown"}
exclude_patterns = ["_build"]

# the guides link to their sections as `#run-the-tests`, as GitHub does
myst_heading_anchors = 3

autodoc_default_options = {
    "members": True,
    "undoc-members": True,
    "show-inheritance": True,
    "member-order": "bysource",
}
autodoc_typehints = "description"
# the tables at the top of the reference only link to the entries below them
autosummary_generate = False
autodoc_class_signature = "separated"

html_theme = "furo"
html_title = "ComposeUI CAD: open, show, measure, and change CAD models in Python"
html_static_path = ["_static"]
templates_path = ["_templates"]
# images.js opens each image in a popup that changes its size, on a click
# (images.js and its style are those of ComposeUI's docs: change them there first)
html_js_files = ["images.js"]
html_css_files = ["images.css", "github.css"]
html_favicon = "_static/composeui-icon.svg"
html_sidebars = {
    "**": [
        "sidebar/brand.html",
        "sidebar/github.html",
        "sidebar/search.html",
        "sidebar/scroll-start.html",
        "sidebar/navigation.html",
        "sidebar/ethical-ads.html",
        "sidebar/scroll-end.html",
        "sidebar/variant-selector.html",
    ],
}
# the logo holds the name, so the sidebar does not repeat it; the colors are those of ComposeUI
html_theme_options = {
    "light_logo": "composeui-cad-logo-light.svg",
    "dark_logo": "composeui-cad-logo-dark.svg",
    "sidebar_hide_name": True,
    "light_css_variables": {"color-brand-primary": "#141615", "color-brand-content": "#2f5f8a"},
    "dark_css_variables": {"color-brand-primary": "#f1f3f0", "color-brand-content": "#86aad6"},
}

# The guides link to the repository's files (`../ROADMAP.md`), which the site does not hold: those
# links go to the files on GitHub.
REPOSITORY_URL = "https://github.com/ehmoussi/composeui-cad/blob/main"
_RELATIVE_LINK = re.compile(r"\]\((\.\./[^)\s]*)\)")


def _link_repository_files(_app: Sphinx, docname: str, source: list[str]) -> None:
    def replace(match: re.Match[str]) -> str:
        path = posixpath.normpath(posixpath.join("docs", posixpath.dirname(docname), match[1]))
        if path.startswith("docs/"):
            return match[0]
        return f"]({REPOSITORY_URL}/{path})"

    source[0] = _RELATIVE_LINK.sub(replace, source[0])


def setup(app: Sphinx) -> None:
    """Connect the rewrite of the links to the repository's files."""
    app.connect("source-read", _link_repository_files)
