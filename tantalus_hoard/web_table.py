"""Read bounded public tables and compute statistics from the complete pinned TSV."""

import csv
from decimal import Decimal, localcontext
import hashlib
from io import StringIO
import re
from typing import Literal

from pydantic import ConfigDict, Field

from .errors import TantalusError
from .hoard_link import family
from .source_rules import SourceRules
from .space_sources import public_link


class TableArgs(SourceRules):
    model_config = ConfigDict(extra="forbid", strict=True)
    url: str = Field(min_length=1, max_length=1500)
    separator: Literal["csv", "semicolon", "tsv", "json"] | None = None
    json_pointer: str | None = Field(None, max_length=512, description="For a new JSON read, path to an array of objects. Omit for root.")
    snapshot: str | None = Field(None, pattern=r"^[a-f0-9]{64}$")
    header: bool = Field(False, description="Exclude the first record as a header")
    measure_column: int | None = Field(None, ge=1, le=100000, description="One-based numeric column")
    filter_column: int | None = Field(None, ge=1, le=100000, description="One-based exact text match")
    equals: str | None = Field(None, max_length=300)
    offset: int = Field(0, ge=0, le=100000, description="Skip this many matching records")
    column: int = Field(1, ge=1, le=100000, description="First preview column, one-based")


def unavailable():
    return TantalusError("unavailable", "No se pudo comprobar la tabla completa. Revisa el archivo o vuelve a leerlo.", status=502)


def fetch(tool, **kw):
    try:
        reply = family.call("magellan", tool, kw, timeout=32)
    except Exception as exc:
        raise unavailable() from exc
    if not isinstance(reply, dict) or not reply.get("ok") or not isinstance(reply.get("result"), dict):
        raise unavailable()
    return reply["result"]


def read_table(svc, args):
    if bool(args.separator) == bool(args.snapshot) or (args.filter_column is None) != (args.equals is None):
        raise TantalusError("invalid", "Usa separador o captura. Indica juntos la columna y su filtro.")
    url = public_link(args.url)
    args.verify_sources([url])
    options = dict(url=url, **args.filters())
    initial = dict(revision=args.snapshot) if args.snapshot else dict(value=args.separator)
    if args.json_pointer is not None:
        path = args.json_pointer
        if (args.separator != "json" or path and not path.startswith("/") or path.count("/")>20
                or len(path.encode("utf-8"))>512 or re.search(r"~(?![01])",path)):
            raise TantalusError("invalid", "Revisa la ruta JSON Pointer y úsala solo al abrir el archivo JSON.")
        initial["target"] = path
    p = fetch("magellan_table", **options, **initial).get("capture")
    if not isinstance(p, dict):
        raise unavailable()
    snapshot = p.get("snapshot")
    meta = p.get("table")
    if (p.get("url") != url or p.get("final_url") != url or p.get("state") != "readable"
            or p.get("source_truncated") or not isinstance(meta, dict) or meta.get("partial")
            or p.get("document_format") not in ("csv","tsv","semicolon","json")
            or args.separator and args.separator != p["document_format"]
            or args.snapshot and snapshot != args.snapshot
            or any(not isinstance(p.get(k),str) or not re.fullmatch("[a-f0-9]{64}",p[k])
                   for k in ("snapshot","file_sha256","text_sha256"))
            or type(meta.get("count")) is not int or meta["count"]<2
            or type(meta.get("columns")) is not int or meta["columns"]<(1 if p["document_format"]=="json" else 2)
            or meta["count"]*meta["columns"]>100000
            or type(p.get("text_length")) is not int or not 1<=p["text_length"]<=600000):
        raise unavailable()
    if p["document_format"] == "json":
        pointer = meta.get("json_pointer","")
        if (not isinstance(pointer,str) or type(meta.get("header_rows")) is not int or meta["header_rows"]!=1
                or args.separator and pointer != (args.json_pointer or "")):
            raise unavailable()
        args = args.model_copy(update={"header": True})
    if max(args.column, args.filter_column or 1, args.measure_column or 1)>meta["columns"]:
        raise TantalusError("invalid", "La columna no existe en la tabla.")
    blocks, offset = [], 0
    while offset < p["text_length"]:
        page = fetch("magellan_read", **options, revision=snapshot, text_offset=offset)
        piece = page.get("text")
        if (len(blocks)>=13 or page.get("state")!="readable" or page.get("source_truncated")
                or type(page.get("text_offset",0)) is not int or page.get("text_offset",0)!=offset
                or any(page.get(k)!=p[k] for k in ("url","final_url","snapshot","file_sha256","text_sha256","text_length"))
                or not isinstance(piece,str) or len(piece)!=min(48000,p["text_length"]-offset)):
            raise unavailable()
        blocks.append(piece)
        offset += len(piece)
    text = "".join(blocks)
    if hashlib.sha256(text.encode()).hexdigest()!=p["text_sha256"]:
        raise unavailable()
    result = summarize(args, text, meta["count"], meta["columns"])
    if p["document_format"] == "json":
        result["json_pointer"] = pointer
    result.update({k:p[k] for k in ("url","snapshot","file_sha256","text_sha256","document_format")})
    return result


def summarize(args, text, count, columns):
    file = StringIO(text, newline="")
    reader = csv.reader(file, delimiter="\t", strict=True)
    first, last = args.column-1, min(columns,args.column+11)
    rows, header, matched = [], [], 0
    total, lo, hi = Decimal(0), None, None
    with localcontext() as ctx:
        ctx.prec = 60
        for number in range(1,count+1):
            start = file.tell()
            try:
                line = next(reader)
            except (csv.Error, StopIteration) as exc:
                raise unavailable() from exc
            end = file.tell()-1
            if len(line)!=columns or text[end]!="\n":
                raise unavailable()
            if number==1 and args.header:
                header = [s[:100] for s in line[first:last]]
                continue
            if args.filter_column and line[args.filter_column-1]!=args.equals:
                continue
            if args.measure_column:
                value = line[args.measure_column-1]
                if not re.fullmatch(r"[+-]?(?:[0-9]{1,24}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})",value):
                    raise TantalusError("invalid", f"Fila {number} sin decimal válido. Usa punto decimal, sin unidades ni separadores de miles.")
                n = Decimal(value)
                total += n
                if lo is None or n<lo[0]:
                    lo = (n,number,matched)
                if hi is None or n>hi[0]:
                    hi = (n,number,matched)
            if args.offset<=matched<args.offset+8:
                row = dict(number=number, start=start, end=end, cells=[s[:140] for s in line[first:last]],
                           truncated_columns=[i+1 for i in range(first,last) if len(line[i])>140])
                if end-start<=1500:
                    row["text"] = text[start:end]
                rows.append(row)
            matched += 1
        if file.tell()!=len(text):
            raise unavailable()
        report = dict(count=count, columns=columns, header=header, first_column=args.column, matched=matched,
                      offset=args.offset, rows=rows, excluded_header=args.header)
        if args.filter_column:
            report.update(filter_column=args.filter_column, equals=args.equals)
        if last<columns:
            report["next_column"] = last+1
        if matched>args.offset+8:
            report["next_offset"] = args.offset+8
        if args.measure_column and matched:
            def extremum(v):
                return dict(value=format(v[0],"f"), number=v[1], offset=v[2])
            report["statistics"] = dict(column=args.measure_column, sum=format(total,"f"),
                mean=format(total/matched,".12f"), minimum=extremum(lo), maximum=extremum(hi))
        return report
