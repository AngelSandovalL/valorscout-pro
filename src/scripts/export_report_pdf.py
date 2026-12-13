"""Export Markdown scouting reports in `reports/` to a clean, mobile-friendly PDF.

Usage:
    python -m src.scripts.export_report_pdf
    python -m src.scripts.export_report_pdf --input reports/flex_team_scouting_report.md

PDF engine priority:
  1. `weasyprint` (install via: mamba install -c conda-forge weasyprint)
  2. Local headless Chromium / Google Chrome / Brave (`--headless --print-to-pdf`)
"""

from __future__ import annotations

import argparse
import html
import re
import shutil
import subprocess
from pathlib import Path

from src.config import PROJECT_ROOT

DEFAULT_INPUT = PROJECT_ROOT / "reports" / "flex_team_scouting_report.md"

QUADRANT_BADGES = {
    "Core": '<span class="badge badge-core">Core</span>',
    "Infravalorado": '<span class="badge badge-infra">Infravalorado</span>',
    "Inflado": '<span class="badge badge-inflado">Inflado</span>',
    "Cortar": '<span class="badge badge-cortar">Cortar</span>',
}


def _render_inline(text: str) -> str:
    """Convert inline markdown (bold, italic, code, math arrows) to safe HTML."""
    # Clean simple LaTeX arrows before escaping
    text = text.replace("$\\rightarrow$", "→").replace("$\\le$", "≤")
    escaped = html.escape(text)

    # Inline code (replace quadrant labels with colored pills)
    def _code_repl(match: re.Match[str]) -> str:
        inner = match.group(1)
        if inner in QUADRANT_BADGES:
            return QUADRANT_BADGES[inner]
        return f"<code>{inner}</code>"

    escaped = re.sub(r"`([^`]+)`", _code_repl, escaped)
    # Bold + italic
    escaped = re.sub(r"\*\*\*([^*]+)\*\*\*", r"<strong><em>\1</em></strong>", escaped)
    # Bold
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    # Italic
    escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", escaped)
    return escaped


def _render_mermaid_flowchart(block_lines: list[str]) -> str:
    """Convert a simple `flowchart LR` mermaid block into styled 3-step HTML cards."""
    raw = "\n".join(block_lines)
    nodes = re.findall(r'[A-Z]\["([^"]+)"\]', raw)
    if not nodes:
        return f"<pre class='code-block'>{html.escape(raw)}</pre>"

    cards_html: list[str] = []
    for idx, node in enumerate(nodes):
        parts = [p.strip() for p in node.split("\\n") if p.strip()]
        title = _render_inline(parts[0]) if parts else f"Fase {idx + 1}"
        bullets = "".join(
            f"<li>{_render_inline(p.lstrip('•-* ').strip())}</li>" for p in parts[1:]
        )
        cards_html.append(
            f'<div class="flow-card">'
            f'<div class="flow-step">Fase {idx + 1}</div>'
            f'<div class="flow-title">{title}</div>'
            f'<ul>{bullets}</ul>'
            f'</div>'
        )
        if idx < len(nodes) - 1:
            cards_html.append('<div class="flow-arrow">→</div>')

    return f'<div class="flow-grid">{"".join(cards_html)}</div>'


def markdown_to_html(md_text: str, title: str = "Scouting Report") -> str:
    """Convert the scouting Markdown report into a print-ready HTML document."""
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code / mermaid block
        if stripped.startswith("```"):
            lang = stripped[3:].strip().lower()
            i += 1
            block: list[str] = []
            while i < n and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1  # consume closing ```
            if lang == "mermaid":
                out.append(_render_mermaid_flowchart(block))
            else:
                out.append(f"<pre class='code-block'>{html.escape(chr(10).join(block))}</pre>")
            continue

        # Horizontal rule
        if stripped in {"---", "***", "___"}:
            out.append("<hr />")
            i += 1
            continue

        # Headings
        m_head = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m_head:
            lvl = len(m_head.group(1))
            out.append(f"<h{lvl}>{_render_inline(m_head.group(2))}</h{lvl}>")
            i += 1
            continue

        # Blockquote
        if stripped.startswith(">"):
            q_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(_render_inline(lines[i].strip().lstrip(">").strip()))
                i += 1
            out.append(f'<div class="callout">{"<br />".join(q_lines)}</div>')
            continue

        # Markdown Table
        if "|" in stripped and i + 1 < n and re.match(r"^\|?[\s:|-]+\|[\s:|-]*$", lines[i + 1].strip()):
            header_cells = [c.strip() for c in stripped.strip("|").split("|")]
            align_cells = [c.strip() for c in lines[i + 1].strip().strip("|").split("|")]
            aligns: list[str] = []
            for ac in align_cells:
                if ac.startswith(":") and ac.endswith(":"):
                    aligns.append("center")
                elif ac.endswith(":"):
                    aligns.append("right")
                else:
                    aligns.append("left")
            i += 2
            body_rows: list[list[str]] = []
            while i < n and "|" in lines[i] and lines[i].strip():
                body_rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1

            thead = "".join(
                f'<th style="text-align:{aligns[idx] if idx < len(aligns) else "left"}">{_render_inline(c)}</th>'
                for idx, c in enumerate(header_cells)
            )
            tbody_parts: list[str] = []
            for row in body_rows:
                tds = "".join(
                    f'<td style="text-align:{aligns[idx] if idx < len(aligns) else "left"}">{_render_inline(c)}</td>'
                    for idx, c in enumerate(row)
                )
                tbody_parts.append(f"<tr>{tds}</tr>")
            out.append(
                f'<div class="table-wrap"><table><thead><tr>{thead}</tr></thead>'
                f'<tbody>{"".join(tbody_parts)}</tbody></table></div>'
            )
            continue

        # Bullet list (supports 1 level of nested bullets)
        if re.match(r"^[-*]\s+", stripped):
            items: list[str] = []
            while i < n and (
                re.match(r"^\s*[-*]\s+", lines[i]) or (lines[i].startswith("  ") and lines[i].strip())
            ):
                cur = lines[i]
                if re.match(r"^\s{2,}[-*]\s+", cur):
                    sub_txt = re.sub(r"^\s*[-*]\s+", "", cur).strip()
                    if items:
                        items[-1] += f'<div class="sub-li">• {_render_inline(sub_txt)}</div>'
                    else:
                        items.append(_render_inline(sub_txt))
                else:
                    txt = re.sub(r"^\s*[-*]\s+", "", cur).strip()
                    items.append(_render_inline(txt))
                i += 1
            out.append("<ul>" + "".join(f"<li>{it}</li>" for it in items) + "</ul>")
            continue

        # Numbered list (with optional indented sub-bullets)
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and (
                re.match(r"^\d+\.\s+", lines[i].strip())
                or re.match(r"^\s{2,}[-*]\s+", lines[i])
            ):
                cur = lines[i]
                if re.match(r"^\s{2,}[-*]\s+", cur):
                    sub_txt = re.sub(r"^\s*[-*]\s+", "", cur).strip()
                    if items:
                        items[-1] += f'<div class="sub-li">• {_render_inline(sub_txt)}</div>'
                else:
                    txt = re.sub(r"^\d+\.\s+", "", cur.strip())
                    items.append(_render_inline(txt))
                i += 1
            out.append("<ol>" + "".join(f"<li>{it}</li>" for it in items) + "</ol>")
            continue

        # Regular paragraph
        out.append(f"<p>{_render_inline(stripped)}</p>")
        i += 1

    body_html = "\n".join(out)
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <title>{html.escape(title)}</title>
  <style>
    @page {{
      size: A4 portrait;
      margin: 14mm 12mm 16mm 12mm;
      @bottom-right {{
        content: "Página " counter(page) " / " counter(pages);
        font-size: 8.5pt;
        color: #64748b;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans", sans-serif;
      font-size: 9.8pt;
      line-height: 1.48;
      color: #0f172a;
      background: #ffffff;
      margin: 0;
      padding: 0;
    }}
    h1 {{
      font-size: 18pt;
      font-weight: 800;
      color: #0f172a;
      margin: 0 0 8px 0;
      padding-bottom: 6px;
      border-bottom: 2.5px solid #f59e0b;
    }}
    h2 {{
      font-size: 13pt;
      font-weight: 800;
      color: #1e293b;
      margin: 18px 0 8px 0;
      padding-left: 8px;
      border-left: 4px solid #0284c7;
      page-break-after: avoid;
    }}
    h3 {{
      font-size: 11pt;
      font-weight: 700;
      color: #0f172a;
      margin: 14px 0 6px 0;
      page-break-after: avoid;
    }}
    p {{ margin: 6px 0; }}
    hr {{
      border: none;
      border-top: 1px solid #e2e8f0;
      margin: 14px 0;
    }}
    .callout {{
      background: #f8fafc;
      border: 1px solid #cbd5e1;
      border-left: 4px solid #f59e0b;
      border-radius: 6px;
      padding: 8px 12px;
      font-size: 9pt;
      color: #334155;
      margin: 8px 0 12px 0;
    }}
    code {{
      font-family: "JetBrains Mono", "Fira Code", Consolas, monospace;
      font-size: 8.6pt;
      background: #f1f5f9;
      color: #0f172a;
      padding: 1px 4px;
      border-radius: 4px;
    }}
    .badge {{
      display: inline-block;
      font-size: 7.8pt;
      font-weight: 700;
      padding: 1px 6px;
      border-radius: 999px;
      border: 1px solid transparent;
      white-space: nowrap;
    }}
    .badge-core {{ background: #dcfce7; color: #166534; border-color: #86efac; }}
    .badge-infra {{ background: #e0f2fe; color: #075985; border-color: #7dd3fc; }}
    .badge-inflado {{ background: #fef3c7; color: #92400e; border-color: #fcd34d; }}
    .badge-cortar {{ background: #ffe4e6; color: #9f1239; border-color: #fda4af; }}
    .table-wrap {{
      margin: 8px 0 12px 0;
      page-break-inside: avoid;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 8.4pt;
    }}
    th {{
      background: #0f172a;
      color: #f8fafc;
      font-weight: 700;
      padding: 6px 6px;
      border: 1px solid #1e293b;
      white-space: nowrap;
    }}
    td {{
      padding: 5px 6px;
      border: 1px solid #e2e8f0;
      vertical-align: middle;
    }}
    tbody tr:nth-child(even) {{ background: #f8fafc; }}
    ul, ol {{
      margin: 6px 0 10px 0;
      padding-left: 18px;
    }}
    li {{ margin: 3.5px 0; }}
    .sub-li {{
      margin-left: 10px;
      margin-top: 2px;
      color: #334155;
      font-size: 9.2pt;
    }}
    .flow-grid {{
      display: flex;
      align-items: stretch;
      justify-content: space-between;
      gap: 6px;
      margin: 10px 0 14px 0;
      page-break-inside: avoid;
    }}
    .flow-card {{
      flex: 1;
      background: #f8fafc;
      border: 1px solid #cbd5e1;
      border-top: 3px solid #0284c7;
      border-radius: 8px;
      padding: 8px 10px;
    }}
    .flow-step {{
      font-size: 7.5pt;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: #0284c7;
    }}
    .flow-title {{
      font-size: 9.4pt;
      font-weight: 800;
      color: #0f172a;
      margin: 2px 0 5px 0;
    }}
    .flow-card ul {{
      margin: 0;
      padding-left: 14px;
      font-size: 8.3pt;
    }}
    .flow-arrow {{
      display: flex;
      align-items: center;
      font-size: 16pt;
      font-weight: 800;
      color: #94a3b8;
    }}
    .code-block {{
      background: #f1f5f9;
      border: 1px solid #cbd5e1;
      border-radius: 6px;
      padding: 8px;
      font-size: 8.2pt;
      overflow-x: auto;
    }}
  </style>
</head>
<body>
  {body_html}
</body>
</html>
"""


def _try_weasyprint(html_str: str, output_pdf: Path) -> bool:
    try:
        from weasyprint import HTML  # type: ignore
    except ImportError:
        return False
    HTML(string=html_str).write_pdf(str(output_pdf))
    return True


def _try_headless_browser(html_path: Path, output_pdf: Path) -> str | None:
    for binary in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser"):
        found = shutil.which(binary)
        if not found:
            continue
        cmd = [
            found,
            "--headless",
            "--disable-gpu",
            "--no-sandbox",
            f"--print-to-pdf={output_pdf}",
            html_path.resolve().as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0 and output_pdf.exists() and output_pdf.stat().st_size > 0:
            return binary
    return None


def export_report(input_md: Path, output_pdf: Path) -> None:
    if not input_md.exists():
        raise FileNotFoundError(f"Markdown report not found: {input_md}")

    md_text = input_md.read_text(encoding="utf-8")
    html_str = markdown_to_html(md_text, title=input_md.stem.replace("_", " ").title())

    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    html_path = output_pdf.with_suffix(".html")
    html_path.write_text(html_str, encoding="utf-8")

    if _try_weasyprint(html_str, output_pdf):
        print(f"PDF generado con WeasyPrint -> {output_pdf}")
        return

    browser = _try_headless_browser(html_path, output_pdf)
    if browser:
        print(f"PDF generado con {browser} (headless) -> {output_pdf}")
        return

    print(f"Se generó el HTML listo para imprimir -> {html_path}")
    print("No se encontró WeasyPrint ni Chrome/Chromium en PATH para generar el PDF automáticamente.")
    print("Instala WeasyPrint con Mamba y vuelve a ejecutar:")
    print("  mamba install -c conda-forge weasyprint")
    print("  python -m src.scripts.export_report_pdf")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export a Markdown scouting report to a styled PDF.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Source Markdown report path.")
    parser.add_argument("--output", type=Path, default=None, help="Target PDF path (defaults to same stem .pdf).")
    args = parser.parse_args()

    out_pdf = args.output if args.output is not None else args.input.with_suffix(".pdf")
    export_report(args.input, out_pdf)


if __name__ == "__main__":
    main()
