import csv, hashlib, io, json, os, re, sqlite3, sys, threading, webbrowser
from contextlib import contextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from engine import BASE, FIELDS, process

home = Path(os.getenv('DOCUFLOW_DATA', BASE/'data'))
home.mkdir(parents=True,exist_ok=True)
app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['localhost','127.0.0.1'])


@contextmanager
def db():
    c=sqlite3.connect(home/'history.db')
    try:
        with c:
            yield c
    finally:
        c.close()


with db() as con:
    con.executescript("""
    CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY AUTOINCREMENT, digest TEXT UNIQUE, filename TEXT, body TEXT, verified INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS scans(doc INTEGER, page INTEGER, image BLOB, PRIMARY KEY(doc,page));
    """)


@app.middleware('http')
async def local(request: Request, call_next):
    if request.method!='GET' and request.headers.get('x-docuflow')!='1':
        return Response(status_code=403)
    response=await call_next(request)
    response.headers['Cache-Control']='no-store'
    response.headers['X-Frame-Options']='DENY'
    return response


def records():
    with db() as c:
        rows=c.execute("SELECT id, filename, body, verified FROM docs ORDER BY id").fetchall()
    seen={}
    items=[]
    for ident,name,raw,checked in rows:
        item=json.loads(raw)
        fields=item['fields']
        k=tuple(re.sub(r'\s+','',fields[f]).casefold() for f in ('vendor','number'))
        item.update(id=ident,name=name,verified=bool(checked),duplicate=seen.get(k))
        if all(k):
            seen.setdefault(k,ident)
        items.append(item)
    return items[::-1]


@app.get('/api/docs')
def history():
    return records()


@app.get('/api/scan/{ident}/{page}')
def preview(ident:int,page:int):
    with db() as c:
        row=c.execute("SELECT image FROM scans WHERE doc=? AND page=?",(ident,page)).fetchone()
    if not row:
        raise HTTPException(404,'Page missing')
    return Response(row[0],media_type='image/jpeg')


@app.post('/api/upload')
async def upload(request:Request,lang:Literal['eng','tam+eng','tam']='eng'):
    name=unquote(request.headers.get('x-file','invoice'))[:180]
    data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>20000000:
            raise HTTPException(413,'File exceeds 20 MB')
    digest=hashlib.sha256(data).hexdigest()
    with db() as c:
        old=c.execute('SELECT id FROM docs WHERE digest=?',(digest,)).fetchone()
    if old:
        return dict(id=old[0],exists=True)
    try:
        result,pages=await run_in_threadpool(process,bytes(data),lang)
    except ValueError as e:
        raise HTTPException(422,str(e))
    except Exception:
        raise HTTPException(422,'Cannot read file. Try an unlocked PDF or a valid PNG, JPG or WebP.')
    with db() as c:
        cur=c.execute('INSERT OR IGNORE INTO docs(digest,filename,body) VALUES(?,?,?)',(digest,name,json.dumps(result)))
        if not cur.rowcount:
            return dict(id=c.execute('SELECT id FROM docs WHERE digest=?',(digest,)).fetchone()[0],exists=True)
        ident=cur.lastrowid
        c.executemany('INSERT INTO scans VALUES(?,?,?)',[(ident,n+1,blob) for n,blob in enumerate(pages)])
    return dict(id=ident,exists=False)


class Update(BaseModel):
    fields:dict[str,str]
    verified:bool


@app.put('/api/docs/{ident}')
def update(ident:int,change:Update):
    f={k:change.fields.get(k,'').strip()[:250] for k in FIELDS}
    for k in FIELDS[-3:]:
        if f[k] and not re.fullmatch(r'\d{1,14}(?:\.\d{1,2})?',f[k]):
            raise HTTPException(422,'Use positive amounts with up to two decimal places, without commas.')
    if change.verified and not all(f[k] for k in ('vendor','number','date','total')):
        raise HTTPException(422,'Fill vendor, invoice number, date and total before verifying.')
    with db() as c:
        row=c.execute('SELECT body FROM docs WHERE id=?',(ident,)).fetchone()
        if not row:
            raise HTTPException(404,'Document missing')
        body=json.loads(row[0])
        body.setdefault('original',body['fields'])
        body['fields']=f
        c.execute('UPDATE docs SET body=?,verified=? WHERE id=?',(json.dumps(body),change.verified,ident))
    return {'saved':True}


@app.delete('/api/docs/{ident}')
def remove(ident:int):
    with db() as c:
        c.execute('DELETE FROM docs WHERE id=?',(ident,))
        c.execute('DELETE FROM scans WHERE doc=?',(ident,))
    return {'removed':True}


def safe(v):
    if isinstance(v,str):
        v=re.sub(r'[\x00-\x1f]',' ',v)
        if v.lstrip().startswith(('=','+','-','@')):
            return "'"+v
    return v


@app.get('/api/export/{fmt}')
def export(fmt:Literal['csv','xlsx','json'],ids:str):
    wanted=set(ids.split(','))
    docs=[d for d in records() if str(d['id']) in wanted]
    if not docs:
        raise HTTPException(404,'Empty selection')
    headers={'Content-Disposition':f'attachment; filename="DocuFlow.{fmt}"'}
    if fmt=='json':
        return Response(json.dumps(docs,ensure_ascii=False,indent=2),media_type='application/json',headers=headers)
    rows=[['ID','Source','Vendor','Invoice No','Date','Buyer','GSTIN','Subtotal','GST','Total','OCR %','Verified','Duplicate of']]
    for d in docs:
        f=d['fields']
        values=[float(f[k]) if k in FIELDS[-3:] and f[k] else safe(f[k]) for k in FIELDS]
        rows.append([d['id'],safe(d['name']),*values,d['score'],d['verified'],d['duplicate']])
    if fmt=='csv':
        out=io.StringIO()
        csv.writer(out).writerows(rows)
        return Response(out.getvalue().encode('utf-8-sig'),media_type='text/csv',headers=headers)
    book=Workbook()
    sheet=book.active
    sheet.title='Invoices'
    for row in rows:
        sheet.append(row)
    for cell in sheet[1]:
        cell.font=Font(bold=True,color='FFFFFF')
        cell.fill=PatternFill('solid',fgColor='14354A')
        sheet.column_dimensions[cell.column_letter].width=29 if cell.column in (2,3,6) else 20
    for row in list(sheet.rows)[1:]:
        for cell in row[7:10]:
            cell.number_format='#,##0.00'
    sheet.freeze_panes='C2'
    sheet.auto_filter.ref=sheet.dimensions
    buf=io.BytesIO()
    book.save(buf)
    return Response(buf.getvalue(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers=headers)


app.mount('/samples',StaticFiles(directory=BASE/'samples'))
app.mount('/',StaticFiles(directory=BASE/'web',html=True))
if __name__=='__main__':
    if '--open' in sys.argv:
        threading.Timer(1.8,webbrowser.open,args=['http://127.0.0.1:8766/']).start()
    uvicorn.run(app,host='127.0.0.1',port=8766,access_log=False)
