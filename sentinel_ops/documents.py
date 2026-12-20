"""Strict, bounded transaction-table extraction and explicit field mapping."""
import csv
import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from .engine import canonical

MAX_BYTES=1_000_000
MAX_ROWS=1000
MAX_COLUMNS=50
FORMATS={"csv","xlsx","pdf"}
REQUIRED=("event_id","reference","timestamp","amount_minor")
OPTIONAL=("source","provider","status","currency","actor_id","approval_reference")
DEFAULTABLE={"source","provider","status","currency"}
DATE_FORMATS={"iso":None,"dmy_datetime":"%d/%m/%Y %H:%M:%S","dmy_minute":"%d/%m/%Y %H:%M","dmy_date":"%d/%m/%Y","ymd_date":"%Y-%m-%d"}

class DocumentError(ValueError):pass

def clean(value):
    if value is None:return ""
    if isinstance(value,datetime):return value.isoformat(sep=" ")
    return str(value).strip()

def as_table(raw, fmt):
    if not isinstance(raw,bytes) or not raw or len(raw)>MAX_BYTES:raise DocumentError("File must be 1 byte–1 MB")
    def trim(rows):
        rows=[[clean(v) for v in row] for row in rows]
        return [r for r in rows if any(r)]
    try:
        if fmt=="csv":
            rows=trim(csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True))
        elif fmt=="xlsx":
            import openpyxl
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                files=z.infolist()
                if len(files)>500 or sum(i.file_size for i in files)>15_000_000:
                    raise DocumentError("Workbook exceeds expanded-size limit")
            wb=openpyxl.load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
            try:
                if len(wb.worksheets)!=1:raise DocumentError("Export one worksheet at a time")
                sheet=wb.worksheets[0]
                if (sheet.max_row or 0)>MAX_ROWS+1 or (sheet.max_column or 0)>MAX_COLUMNS:
                    raise DocumentError("Worksheet exceeds 1,000 data rows or 50 columns")
                rows=[]
                for row in sheet.iter_rows():
                    if any(c.data_type=="f" for c in row):raise DocumentError("Replace Excel formulas with values before uploading")
                    if len(row)>MAX_COLUMNS or len(rows)>MAX_ROWS:raise DocumentError("Workbook exceeds table limits")
                    rows.append([c.value for c in row])
                rows=trim(rows)
            finally:wb.close()
        elif fmt=="pdf":
            import pdfplumber
            if not raw.startswith(b"%PDF-"):raise DocumentError("Invalid PDF header")
            with pdfplumber.open(io.BytesIO(raw)) as doc:
                if len(doc.pages)>20:raise DocumentError("PDF exceeds 20 pages")
                tables=[]
                for page in doc.pages:
                    for table in page.extract_tables():
                        table=trim(table)
                        if table:tables.append(table)
                if not tables:raise DocumentError("No bordered transaction table found; scanned or unsupported statement. Export CSV/Excel instead.")
                header=tables[0][0]
                if any(table[0]!=header for table in tables):
                    raise DocumentError("PDF contains different table headers; select/export the transaction table as CSV or Excel")
                rows=[header]+[r for table in tables for r in table[1:]]
        else:raise DocumentError("Choose CSV, XLSX or PDF")
    except DocumentError:raise
    except Exception as exc:raise DocumentError("File could not be decoded as the selected format") from exc
    if len(rows)<2:raise DocumentError("Expected a header row and at least one transaction")
    if len(rows)>MAX_ROWS+1:raise DocumentError("Split file into batches of at most 1,000 rows")
    headers=rows[0]
    if not 1<=len(headers)<=MAX_COLUMNS or any(not h or len(h)>80 for h in headers) or len(set(headers))!=len(headers):
        raise DocumentError("Header must contain unique, non-empty column names (max 80 characters)")
    if any(len(row)!=len(headers) for row in rows[1:]):
        raise DocumentError("Rows have inconsistent width; do not guess missing cells")
    if any(len(v)>500 for row in rows[1:] for v in row):
        raise DocumentError("A cell exceeds the supported length; export only transaction fields")
    return headers,[dict(zip(headers,row)) for row in rows[1:]]

def inspect(raw,fmt):
    headers,rows=as_table(raw,fmt)
    return {"headers":headers,"row_count":len(rows),"format":fmt}

def amount(value,units):
    # Only plain numeric data; explicitly reject negative/sign/direction ambiguity.
    if not re.fullmatch(r"\d+(?:\.\d{1,2})?",value):raise DocumentError("Amount requires a positive plain number; remove separators and currency symbols")
    try:
        n=Decimal(value)*(100 if units=="kes" else 1)
        if n!=n.to_integral_value():raise DocumentError("Minor amount must be an integer")
        return int(n)
    except InvalidOperation as exc:raise DocumentError("Invalid amount") from exc

def date(value,fmt,tz):
    try:
        if fmt=="iso":dt=datetime.fromisoformat(value.replace("Z","+00:00"))
        else:dt=datetime.strptime(value,DATE_FORMATS[fmt])
        if dt.tzinfo is None:
            if tz not in {"UTC","Africa/Nairobi"}:raise DocumentError("Choose timezone explicitly for local timestamps")
            dt=dt.replace(tzinfo=ZoneInfo(tz))
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except DocumentError:raise
    except (ValueError,TypeError,KeyError) as exc:raise DocumentError("Timestamp does not match selected date format") from exc

def normalize(raw,fmt,config):
    headers,rows=as_table(raw,fmt)
    if not isinstance(config,dict):raise DocumentError("Mapping required")
    mapping=config.get("mapping",{}); defaults=config.get("defaults",{})
    if not isinstance(mapping,dict) or not isinstance(defaults,dict):raise DocumentError("Invalid mapping")
    if set(mapping)-set(REQUIRED+OPTIONAL) or set(defaults)-DEFAULTABLE:raise DocumentError("Unknown mapping fields")
    if any(not isinstance(v,str) or v not in headers for v in mapping.values()):raise DocumentError("Mapping references a missing column")
    if any(k not in mapping for k in REQUIRED):raise DocumentError("Map event ID, transaction reference, timestamp and amount")
    if any(k not in mapping and k not in defaults for k in DEFAULTABLE):raise DocumentError("Map or explicitly choose source, provider, status and currency")
    units=config.get("amount_units");fmt_date=config.get("date_format");tz=config.get("timezone")
    if units not in {"kes","minor"} or fmt_date not in DATE_FORMATS or tz not in {"require_offset","UTC","Africa/Nairobi"}:
        raise DocumentError("Select amount units, date format and timezone")
    out=[]
    for i,row in enumerate(rows,2):
        try:
            result={k:row[column] for k,column in mapping.items()}
            for k,v in defaults.items():
                if k not in result:result[k]=v
            result["amount_minor"]=amount(result["amount_minor"],units)
            result["timestamp"]=date(result["timestamp"],fmt_date,tz)
            for k in ("actor_id","approval_reference"):
                if result.get(k)=="":result.pop(k,None)
            out.append(canonical(result))
        except (ValueError,TypeError) as exc:
            raise DocumentError(f"Data row {i}: {exc}") from exc
    digest=hashlib.sha256(json.dumps(out,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return out,digest
