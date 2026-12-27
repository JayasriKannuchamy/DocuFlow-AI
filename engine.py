"""OCR each page, retaining original text and source-line confidence."""
import io
import re
import threading
from pathlib import Path

import pypdfium2 as pdf
from PIL import Image, ImageOps
from tesserocr import PyTessBaseAPI

BASE = Path(__file__).resolve().parent
LOCK = threading.Lock()
FIELDS = ['vendor', 'number', 'date', 'buyer', 'gstin', 'subtotal', 'gst', 'total']
MONEY = re.compile(r'(?<![\d.])(?:\d[\d,]*)(?:\.\d{1,2})?(?![\d.%])')


def pages(data):
    if data.startswith(b'%PDF'):
        doc = pdf.PdfDocument(data)
        try:
            if not 1 <= len(doc) <= 10:
                raise ValueError('Use 1–10 pages per PDF.')
            for page in doc:
                with_page = page.get_size()
                scale = min(3, 2800 / max(with_page))
                yield page.render(scale=scale).to_pil().copy()
                page.close()
        finally:
            doc.close()
    else:
        with Image.open(io.BytesIO(data), formats=['JPEG', 'PNG', 'WEBP']) as pic:
            if pic.width * pic.height > 25000000:
                raise ValueError('Image exceeds 25 MP.')
            pic = ImageOps.exif_transpose(pic).convert('RGBA')
            bg = Image.new('RGB', pic.size, 'white')
            bg.paste(pic, mask=pic.getchannel('A'))
            bg.thumbnail((2800, 2800))
            yield bg


def extract(lines):
    fields = dict.fromkeys(FIELDS, '')
    evidence, parts = {}, {}
    def put(key, value, source):
        value = value.strip(' :|')
        if value:
            fields[key] = value
            evidence[key] = source

    for line in lines:
        text = line['text'].replace('\u200c','').replace('\u200d','').strip()
        for key, pattern in (
            ('vendor', r'^(?:seller|vendor|supplier|company|from|விற்பனையாளர்|நிறுவனம்)(?: name)?\s*[:\-]?\s+(.+)'),
            ('buyer', r'^(?:bill(?:ed)? to|buyer|customer|வாடிக்கையாளர்)(?: name)?\s*[:\-]?\s+(.+)'),
            ('gstin', r'\b(\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9])\b'),
            ('number', r'(?:invoice|inv\.?|bill|receipt|ரசீது|பட்டியல்)\s*(?:no\.?|number|id|#|எண்|:)\s*[:#\-]?\s*([\w./-]+)'),
            ('date', r'(?<!\d)(\d{1,4}[-/. ](?:\d{1,2}|[a-z]{3,9})[-/. ,]+\d{2,4})(?!\d)')):
            m = re.search(pattern, text, re.I)
            if m and not fields[key] and not (key=='date' and 'due' in text.lower()):
                put(key, line.get('alternate',m[1]) if key=='number' else m[1], line)
        for key, pattern in (
            ('subtotal',r'sub[ -]?total|taxable (?:value|amount)|before tax|கூட்டுத்தொகை'),
            ('cgst',r'cgst'),('sgst',r'sgst'),('igst',r'igst'),
            ('gst',r'total (?:gst|tax)|gst amount|gst|tax amount|வரி'),
            ('total',r'grand total|total amount|amount due|net payable|invoice total|balance due|^total|மொத்தம்')):
            match = re.search(r'(?<!\w)(?:'+pattern+r')(?!\w)', text, re.I)
            if not match:
                continue
            tail = re.sub(r'\d+(?:\.\d+)?\s*%', '',text[match.end():])
            nums = MONEY.findall(tail)
            if nums:
                amount = nums[-1].replace(',','')
                if key in ('cgst','sgst','igst'):
                    parts[key] = (amount,line)
                else:
                    put(key, amount, line)
            break
    if parts and not fields['gst']:
        put('gst', format(sum(float(x[0]) for x in parts.values()),'.2f'),
            {'text':' + '.join(x[1]['text'] for x in parts.values()),'score':min(x[1]['score'] for x in parts.values())})
    if not fields['vendor']:
        for line in lines[:3]:
            if re.search(r'[A-Za-z]{3}|[அ-ஹ]',line['text']) and not re.search('invoice|receipt|date|bill|tax|விலை|ரசீது',line['text'],re.I):
                put('vendor',line['text'],line)
                break
    return fields,evidence


def process(data, lang):
    lines, previews, scores = [], [], []
    with LOCK, PyTessBaseAPI(path=str(BASE/'models'),lang=lang,psm=6) as ocr:
        for page_no, pic in enumerate(pages(data),1):
            ocr.SetImage(ImageOps.autocontrast(pic.convert('L')))
            ocr.Recognize()
            grouped = {}
            for row in ocr.GetTSVText(page_no-1).splitlines():
                cells = row.split('\t',11)
                if len(cells)!=12 or cells[0]!='5' or not cells[11].strip():
                    continue
                conf=float(cells[10])
                scores.append(conf)
                grouped.setdefault(tuple(cells[2:5]),[]).append((cells[11],conf,list(map(int,cells[6:10]))))
            for words in grouped.values():
                lines.append({'page':page_no,'text':' '.join(w[0] for w in words),
                              'score':round(sum(w[1] for w in words)/len(words))})
                if 'tam' in lang and 'எண்' in lines[-1]['text'] and re.fullmatch(r'[a-zA-Z0-9./-]+',words[-1][0]):
                    x,y,w,h=words[-1][2]
                    crop=pic.crop((max(0,x-10),max(0,y-10),x+w+10,y+h+10))
                    with PyTessBaseAPI(path=str(BASE/'models'),lang='eng',psm=7) as latin:
                        latin.SetImage(crop)
                        candidate=latin.GetUTF8Text().strip()
                        lines[-1]['secondScore']=latin.MeanTextConf()
                        if re.fullmatch(r'[a-zA-Z0-9./-]+',candidate) and latin.MeanTextConf()>words[-1][1]:
                            lines[-1]['alternate']=candidate
            pic.thumbnail((1500,1800))
            buf=io.BytesIO()
            pic.convert('RGB').save(buf,'JPEG',quality=86)
            previews.append(buf.getvalue())
    if not lines:
        raise ValueError('No text detected. Try a sharper, upright scan.')
    fields,evidence=extract(lines)
    return dict(fields=fields,evidence=evidence,lines=lines,lang=lang,
                score=round(sum(scores)/len(scores)),pages=len(previews)),previews
