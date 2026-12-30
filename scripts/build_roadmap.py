"""Render ROADMAP.md for the offline demo. Requires markdown-it-py only at build time."""
from html import escape
from pathlib import Path
import re
import shutil

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs"


def render(source):
    md = MarkdownIt("commonmark", {"html": False})
    tokens = md.parse(source)
    navigation = []
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and token.tag in ("h2", "h3"):
            title = tokens[index + 1].content
            section = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
            token.attrSet("id", section)
            navigation.append(f'<a href="#{section}" class="{token.tag}">{escape(title)}</a>')
        if token.type == "inline":
            for child in token.children:
                if child.type == "link_open":
                    href = child.attrGet("href")
                    if href and href.endswith(".md") and "://" not in href:
                        child.attrSet("href", "demos/" + href)
    article = md.renderer.render(tokens, md.options, {})
    contents = "\n".join(navigation)
    return f"""<!doctype html>
<!-- Generated from ROADMAP.md by scripts/build_roadmap.py -->
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Motiva · Roadmap to v1.0</title>
<meta name="theme-color" content="#0d1014">
<link rel="icon" href="mark.svg" type="image/svg+xml">
<link rel="stylesheet" href="site.css">
</head>
<body id="top">
<header>
<nav class="wrap" aria-label="Main">
<a class="logo" href="index.html"><img src="mark.svg" width="37" height="37" alt="">Motiva</a>
<a class="install" style="margin-left:auto" href="index.html">← Demo</a>
</nav>
</header>
<main class="wrap roadmap">
<aside aria-label="Roadmap contents">
<div class="eyebrow">On this page</div>
{contents}
</aside>
<article>
{article}</article>
</main>
<footer class="wrap">
<a href="index.html">Interactive demo</a>
<a href="demos/ROADMAP.md" download>Roadmap source ↓</a>
<a href="#top">Back to top ↑</a>
</footer>
</body>
</html>
"""


if __name__ == "__main__":
    source = ROOT / "ROADMAP.md"
    (SITE / "demos").mkdir(exist_ok=True)
    (SITE / "roadmap.html").write_text(render(source.read_text(encoding="utf-8")), encoding="utf-8")
    shutil.copyfile(source, SITE / "demos" / source.name)
