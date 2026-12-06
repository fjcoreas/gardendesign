"""
build_plan_doc.py
Purpose:  Convert a Markdown plan into a styled, self-contained HTML document (images embedded) and optionally a PDF.
Used by:  workflows/armar_plan_final.md (step 3); also proyectos/rooftop_bar/onepager (one-page client handout)
Inputs:   Markdown file (tables, raw HTML and <div markdown="1"> blocks allowed), relative image links
Outputs:  HTML file (and a .pdf next to it with --pdf)
Env vars: none
Cost:     free
Status:   Implemented.
"""
import argparse, base64, json, mimetypes, re, sys
from pathlib import Path

import markdown

DEFAULT_CSS = """
@page { size: A4; margin: 14mm; }
body { font-family: "DejaVu Sans", Arial, sans-serif; color: #2b2b2b; line-height: 1.45; max-width: 900px; margin: 0 auto; }
h1 { color: #2f5d3a; } h2 { color: #2f5d3a; border-bottom: 2px solid #d9c7a3; padding-bottom: 2px; }
img { max-width: 100%; height: auto; border-radius: 6px; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; }
th, td { border: 1px solid #d9c7a3; padding: 5px 7px; text-align: left; vertical-align: top; }
th { background: #f3ead8; }
"""


def parse_args():
    p = argparse.ArgumentParser(description="Convert a Markdown plan into a styled HTML (and optional PDF) document with images.")
    p.add_argument("--input", default="outputs/plan_jardin.md")
    p.add_argument("--output", default="outputs/plan_jardin.html")
    p.add_argument("--css", default=None, help="Optional CSS file that replaces the default style")
    p.add_argument("--title", default=None, help="HTML <title>; default: first '# ' heading")
    p.add_argument("--lang", default="es")
    p.add_argument("--pdf", action="store_true", help="Also print to PDF via the pre-installed Chromium/Playwright")
    p.add_argument("--page", default="A4", help="PDF page format when the CSS sets no @page size (A4, Letter)")
    p.add_argument("--link-images", action="store_true", help="Keep image paths instead of embedding them")
    p.add_argument("--dry-run", action="store_true", help="No writes")
    return p.parse_args()


def embed_images(html: str, base: Path) -> tuple[str, list[str]]:
    missing = []

    def repl(m):
        src = m.group(2)
        if re.match(r"^(https?:|data:)", src):
            return m.group(0)
        f = (base / src).resolve()
        if not f.exists():
            missing.append(src)
            return m.group(0)
        mime = mimetypes.guess_type(f.name)[0] or "image/jpeg"
        return f'{m.group(1)}data:{mime};base64,{base64.b64encode(f.read_bytes()).decode()}{m.group(3)}'

    return re.sub(r'(<img[^>]*?src=")([^"]+)(")', repl, html), missing


def run(input_path, output_path, css=None, title=None, lang="es", pdf=False, page="A4",
        link_images=False, dry_run=False) -> dict:
    src = Path(input_path)
    text = src.read_text(encoding="utf-8")
    body = markdown.markdown(text, extensions=["tables", "md_in_html", "attr_list", "sane_lists"])
    if not title:
        m = re.search(r"^#\s+(.+)$", text, re.M)
        title = m.group(1).strip() if m else src.stem
    style = Path(css).read_text(encoding="utf-8") if css else DEFAULT_CSS
    missing = []
    if not link_images:
        body, missing = embed_images(body, src.parent)
    page_html = (f'<!DOCTYPE html>\n<html lang="{lang}"><head><meta charset="utf-8">'
                 f'<meta name="viewport" content="width=device-width, initial-scale=1">'
                 f'<title>{title}</title><style>{style}</style></head>\n<body>\n{body}\n</body></html>\n')
    out = Path(output_path)
    result = {"output": str(out), "title": title, "embedded_images": not link_images, "missing_images": missing,
              "dry_run": dry_run}
    if dry_run:
        return result
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page_html, encoding="utf-8")
    if pdf:
        pdf_path = out.with_suffix(".pdf")
        print_pdf(out.resolve().as_uri(), pdf_path, page)
        result["pdf"] = str(pdf_path)
        result["pdf_pages"] = count_pdf_pages(pdf_path)
    return result


NODE_PDF = """
const { chromium } = require('playwright');
(async () => {
  const [url, out, fmt] = process.argv.slice(1);
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto(url, { waitUntil: 'load' });
  await p.pdf({ path: out, format: fmt, printBackground: true, preferCSSPageSize: true });
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


def print_pdf(url: str, pdf_path: Path, page: str):
    """Print with Python Playwright if installed, else with the Node Playwright that ships in the cloud image."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        import subprocess
        r = subprocess.run(["node", "-e", NODE_PDF, url, str(pdf_path.resolve()), page], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PDF print failed (node playwright): {r.stderr[-500:]}")
        return
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page()
        pg.goto(url, wait_until="load")
        pg.pdf(path=str(pdf_path), format=page, print_background=True, prefer_css_page_size=True)
        browser.close()


def count_pdf_pages(pdf_path: Path) -> int:
    data = pdf_path.read_bytes()
    return len(re.findall(rb"/Type\s*/Page[^s]", data))


def main():
    a = parse_args()
    try:
        print(json.dumps({"status": "ok", **run(a.input, a.output, a.css, a.title, a.lang, a.pdf, a.page,
                                                 a.link_images, a.dry_run)}, indent=2, ensure_ascii=False))
        return 0
    except Exception as e:
        print(json.dumps({"status": "error", "error": type(e).__name__, "message": str(e)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
