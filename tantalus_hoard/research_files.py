"""Portable copies of a checked synthesis, built in memory without another read."""

import base64
import hashlib
from io import BytesIO
import re
from urllib.parse import quote, urlsplit
from xml.sax.saxutils import escape, quoteattr
from zipfile import ZIP_DEFLATED, ZipFile

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def clean(text):
    return re.sub(r"[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]", " ", str(text))


def blocks(question, report, language):
    """Only final URLs validated in citation() become hyperlinks."""
    def t(es, en):
        return es if language == "es" else en

    rows = [("Title", question, None)]
    docs = {}
    kinds = {"observation": t("Observación", "Observation"), "agreement": t("Coincidencia", "Agreement"),
             "conflict": t("Posible contradicción", "Possible conflict"),
             "different_context": t("Contextos distintos", "Different contexts")}

    def register(doc):
        return docs.setdefault(doc["snapshot"], (len(docs)+1, doc))[0]

    def cite(q):
        label = f'[{register(q)}] ' + urlsplit(q["final_url"]).hostname
        if q.get("quote_id"):
            label += " · " + t("Cita ", "Quote ") + str(q["quote_id"])
        if q.get("page"):
            label += " · " + t("pág. ", "p. ") + str(q["page"])
        label += f' · [{q["start"]}, {q["end"]})'
        rows.append(("Citation", label, q.get("jump_url")))
        rows.append(("Quote", q["text"], None))

    for entry in report.get("documents", []):
        register(entry)
    for i, item in enumerate(report.get("findings", []), 1):
        heading = item.get("part") or kinds[item["kind"]]
        rows.append(("Heading1", f'{item.get("part_index", i)}. {heading}', None))
        if "value" in item:
            rows.append(("Normal", t("Dato citado", "Quoted value") + " · " + item["value"], None))
        rows.append(("Claim", item["claim"], None))
        for q in item["citations"]:
            cite(q)
    if report.get("pending_parts"):
        rows.append(("Heading1", t("Apartados pendientes", "Open questions"), None))
        for label in report["pending_parts"]:
            rows.append(("Normal", label, None))
    for item in report.get("comparisons", []):
        rows.append(("Heading1", item["criterion"], None))
        for j, cell in enumerate(item["cells"], 1):
            if cell:
                cite(cell)
            else:
                rows.append(("Normal", f"[{j}] " + t("Sin cita verificada", "No verified quotation"), None))
    if not docs:
        rows.append(("Normal", t("Sin conclusiones con citas suficientes.", "No findings with sufficient citations."), None))
    rows.append(("Heading1", t("Fuentes y alcance", "Sources and scope"), None))
    rows.append(("Normal", t("Se verificó el texto citado. Revisa la interpretación y la independencia de las fuentes.",
                             "The quoted text was checked. Review the interpretation and source independence."), None))
    rows.append(("Normal", t("Pasajes cotejados", "Checked passages") + f' · {report["checked"]}    ' +
                 t("Propuestas descartadas", "Discarded suggestions") + f' · {report["discarded"]}', None))
    for number, doc in docs.values():
        url = doc["final_url"]
        host = urlsplit(url).hostname
        title = f"[{number}] {host}"
        if doc.get("source_truncated"):
            title += t(" · Lectura parcial", " · Partial reading")
        rows.append(("Source", title, url))
        rows.append(("Note", t("Captura ", "Snapshot ") + doc["snapshot"] + "\n" +
                     t("Texto SHA-256 ", "Text SHA-256 ") + doc["text_sha256"], None))
    return [(kind, clean(text), url) for kind, text, url in rows]


def markdown(rows):
    lines = []
    for kind, text, url in rows:
        # Keep markup, images, HTML and link destinations outside page/model text.
        plain = re.sub(r"([\\\x60*_[\]()#{}|.!<>~&$:+=>-])", r"\\\1", " ".join(text.split()))
        if url:
            target = quote(url, safe=":/?&=.%_~-+#,")
            plain = f"[{plain}]({target})"
        lines.append({"Title":"# ", "Heading1":"## ", "Quote":"> "}.get(kind, "") + plain)
    return ("\n\n".join(lines)+"\n").encode()


def style(name, size, before=0, keep=False, bold=False, italic=False):
    heading = name == "Heading1"
    parts = ['<w:style w:type="paragraph" w:styleId="'+name+'">',
             '<w:name w:val="'+("heading 1" if heading else name)+'"/>',
             '<w:pPr>', '<w:keepNext/>' if keep else '', '<w:widowControl/>',
             f'<w:spacing w:before="{before}" w:after="120" w:line="264" w:lineRule="auto"/>',
             '<w:ind w:left="320"/>' if name == "Quote" else '',
             '<w:outlineLvl w:val="0"/>' if heading else '', '</w:pPr>',
             '<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>',
             '<w:b/>' if bold else '', '<w:i/>' if italic else '', f'<w:sz w:val="{size}"/></w:rPr></w:style>']
    return "".join(parts)


def relationships(entries):
    return ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
            "".join(f'<Relationship Id="rId{i}" Type="{REL}/{kind}" Target={quoteattr(target)}' +
                    (' TargetMode="External"' if kind=="hyperlink" else '') + '/>'
                    for i,(kind,target) in enumerate(entries,1)) + '</Relationships>')


def word(rows):
    links = [("styles", "styles.xml")]
    body = []
    for kind, text, url in rows:
        value = '<w:br/>'.join('<w:t xml:space="preserve">'+escape(line)+'</w:t>' for line in text.split("\n"))
        if url:
            links.append(("hyperlink", url))
            run = (f'<w:hyperlink r:id="rId{len(links)}"><w:r><w:rPr><w:color w:val="12495C"/>'
                   '<w:u w:val="single"/></w:rPr>'+value+'</w:r></w:hyperlink>')
        else:
            run = "<w:r>"+value+"</w:r>"
        body.append(f'<w:p><w:pPr><w:pStyle w:val="{kind}"/></w:pPr>{run}</w:p>')
    section = ('<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
               '<w:pgMar w:top="1440" w:bottom="1440" w:left="1440" w:right="1440" '
               'w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>')
    styles = [style("Normal",24),style("Title",36,keep=True,bold=True),style("Heading1",30,240,True,True),
              style("Claim",24,keep=True),style("Citation",21,80,True,True),style("Quote",24,italic=True),
              style("Source",24,120,True),style("Note",19)]
    buf = BytesIO()
    with ZipFile(buf,"w",compression=ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="'+DOCX+'.main+xml"/>'
                   '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
                   '</Types>')
        z.writestr("_rels/.rels", relationships([("officeDocument","word/document.xml")]))
        z.writestr("word/_rels/document.xml.rels",relationships(links))
        z.writestr("word/styles.xml",f'<w:styles xmlns:w="{W}">'+"".join(styles)+'</w:styles>')
        z.writestr("word/document.xml",f'<w:document xmlns:w="{W}" xmlns:r="{REL}"><w:body>'+
                   "".join(body)+section+'</w:body></w:document>')
    return buf.getvalue()


def attach(question, report, language):
    if language:
        rows = blocks(question, report, language)
        report["report_files"] = [
            dict(name="hermes."+ext, mime=mime, sha256=hashlib.sha256(data).hexdigest(),
                 data=base64.b64encode(data).decode("ascii"))
            for ext, mime, data in [("docx",DOCX,word(rows)),("md","text/markdown",markdown(rows))]
        ]
    return report
