"""Word (.docx, right-to-left aware) and plain text documents. Standard library only."""
import re
import zipfile
from xml.sax.saxutils import escape
from ..core.registry import tool

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
ARABIC = re.compile(r"[\u0600-\u06FF]")


def _para(text, style=None, bullet=False, rtl=True):
    ppr = ""
    if rtl:
        ppr += "<w:bidi/>"
    if style:
        ppr = f'<w:pStyle w:val="{style}"/>' + ppr
    if bullet:
        text = "\u2022 " + text
    rpr = '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>' + ("<w:rtl/>" if rtl else "")
    if style:
        rpr += "<w:b/><w:bCs/><w:sz w:val=\"32\"/><w:szCs w:val=\"32\"/>"
    return f"<w:p><w:pPr>{ppr}</w:pPr><w:r><w:rPr>{rpr}</w:rPr><w:t xml:space=\"preserve\">{escape(text)}</w:t></w:r></w:p>"


def markdown_to_docx(md: str, out_path, rtl=None):
    if rtl is None:
        rtl = bool(ARABIC.search(md))
    body = []
    for line in md.splitlines():
        s = line.rstrip()
        if not s:
            continue
        if s.startswith("#"):
            body.append(_para(s.lstrip("# ").strip(), style="Heading1", rtl=rtl))
        elif s.lstrip().startswith(("- ", "* ")):
            body.append(_para(s.lstrip()[2:], bullet=True, rtl=rtl))
        else:
            body.append(_para(s, rtl=rtl))
    doc = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NS}><w:body>{"".join(body)}</w:body></w:document>'
    ct = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)


def docx_text(path) -> str:
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    paras = re.findall(r"<w:p[ >].*?</w:p>", xml, re.S)
    out = []
    for p in paras:
        out.append("".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", p, re.S)))
    return "\n".join(re.sub(r"&amp;", "&", re.sub(r"&lt;", "<", re.sub(r"&gt;", ">", t))) for t in out)


@tool("word_write", "Create a Word .docx from Markdown (#, -, paragraphs). Right-to-left for Arabic text.", "write",
      {"path": {"type": "string", "description": "file name ending .docx"}, "markdown": {"type": "string"}}, ["path", "markdown"])
def word_write(ctx, path, markdown):
    p = ctx.path(path if path.endswith(".docx") else path + ".docx")
    p.parent.mkdir(parents=True, exist_ok=True)
    markdown_to_docx(markdown, p)
    return f"created {p.name}"


@tool("word_read", "Read the text of a .docx file", "read", {"path": {"type": "string"}}, ["path"])
def word_read(ctx, path):
    return docx_text(ctx.path(path))[:8000]
