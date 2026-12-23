"""Bounded spreadsheet extraction and portfolio previews."""
import secrets
import re
from contextlib import closing
from flask import abort, jsonify, request


def valid_spreadsheet(d):
    if not isinstance(d,dict) or set(d)!={'sheets'} or not isinstance(d['sheets'],list) or len(d['sheets'])>5:return False
    total=0
    for s in d['sheets']:
        if not isinstance(s,dict) or set(s)!={'name','rows'} or not isinstance(s['name'],str) or not 1<=len(s['name'])<=100 or not isinstance(s['rows'],list) or len(s['rows'])>100:return False
        for row in s['rows']:
            if not isinstance(row,list) or len(row)>20 or any(not isinstance(v,str) or len(v)>500 for v in row):return False
            total+=sum(len(v) for v in row)
    return total<=200000

def valid_revision_module(module,template):
    kind=module.get('revisionKind')
    if (kind not in ('dataset','drawing') or template!= {'dataset':'researcher','drawing':'architect'}[kind]
        or any(k in module for k in ('spreadsheet','saleListingId','engineering','format')) or module.get('items')!=[]):
        return False
    versions=module.get('versions')
    if not isinstance(versions,list) or len(versions)>5:return False
    names=set()
    for version in versions:
        field='book' if kind=='dataset' else 'image'
        if not isinstance(version,dict) or set(version)!={'label','note',field}:return False
        label,note=version['label'],version['note']
        if not isinstance(label,str) or not label.strip() or len(label)>60 or label.casefold() in names:return False
        names.add(label.casefold())
        if not isinstance(note,str) or len(note)>300:return False
        if kind=='dataset':
            if not valid_spreadsheet(version['book']) or not version['book']['sheets']:return False
        elif not isinstance(version['image'],str) or not re.fullmatch(r'/media/image/[a-f0-9]{40}\.(?:jpg|jpeg|png|gif|webp)',version['image']):return False
    return True


def extract_spreadsheet(raw):
    import io,zipfile,openpyxl
    if len(raw)>2000000:raise ValueError('Maximum 2 MB')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entries=z.infolist()
        if len(entries)>200 or sum(x.file_size for x in entries)>12000000 or any(x.flag_bits&1 for x in entries):raise ValueError('Workbook exceeds extraction limits')
        if any('vbaproject' in x.filename.lower() for x in entries):raise ValueError('Macro workbooks are not supported')
    book=openpyxl.load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
    try:
        if len(book.worksheets)>5:raise ValueError('Maximum 5 worksheets')
        sheets=[]
        for ws in book.worksheets:
            if (ws.max_row or 0)>100 or (ws.max_column or 0)>20:raise ValueError('Maximum 100 rows and 20 columns per worksheet')
            rows=[[str(v) if v is not None else '' for v in row] for row in ws.iter_rows(max_row=min(ws.max_row or 100,100),max_col=min(ws.max_column or 20,20),values_only=True)]
            sheets.append({'name':ws.title,'rows':rows})
        d={'sheets':sheets}
        if not valid_spreadsheet(d):raise ValueError('Workbook contains too much text')
        return d
    finally:book.close()

def register_spreadsheet_routes(
    app, *, db, csrf, access_tables, workspace_tables, profile_actor, get, portfolio_roles,
):
    @app.post('/api/spreadsheet-preview')
    def spreadsheet_preview():
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
        with closing(db()) as c,c:
            access_tables(c);workspace_tables(c);actor,r=profile_actor(c)
            pid=request.form.get('pid','')
            if not actor or not any(p['id']==pid for p in (get('draft') or {}).get('portfolios',[])) or (actor!='owner' and portfolio_roles(c,r).get(pid)!='Admin'):abort(403)
            from portfolio_hub.features.storage_capacity import pause_writes
            pause_writes(c)
        f=request.files.get('file')
        if not f or not (f.filename or '').lower().endswith('.xlsx'):return jsonify(error='Select an XLSX workbook'),400
        from portfolio_hub.upload_scan import scan_upload
        scan_upload(f, 2000000)
        try:return jsonify(extract_spreadsheet(f.stream.read(2000001)))
        except Exception:return jsonify(error='Invalid workbook or preview limits exceeded (2 MB, 5 sheets, 100 rows, 20 columns)'),400
