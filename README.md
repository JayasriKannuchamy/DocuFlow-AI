# DocuFlow AI

A local English and Tamil invoice review workspace for Indian rupee invoices. Read PDF scans and photos with Tesseract, inspect the source, correct fields and export a register.

![Three test inputs with one duplicate](dashboard.png)

## Start on Windows

1. Install 64-bit Python 3.12 with the launcher and PATH option. Extract **all** files to a writable folder outside a synced or public directory.
2. Double-click **Start-Windows.bat**. It switches to the correct folder and installs Python packages into a private .venv on first run. Internet is needed for this setup. No API key, separate Tesseract installer, GPU or Node.js is needed to use the bundled interface.
3. Open http://127.0.0.1:8766 in a browser. Keep the terminal open. Stop with Ctrl+C.
4. Start the same launcher next time. The language models, web app and history are local.

If Python is missing, check `py -3.12 --version`. If requirements.txt is missing, open the folder containing app.py in Explorer, type cmd in the address bar and press Enter. Run these inside that folder for manual setup.

```bat
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.venv\Scripts\python.exe app.py
```

If a DLL import fails, check the Microsoft Visual C++ x64 runtime. If the port is occupied, close the previous instance. If you move the app, create a fresh environment in the new folder.

### Linux with Python 3.12

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

## Demo and daily use

- Click **Try sample invoices**. Three fictional, clearly labelled documents go through the same OCR endpoint as uploads. No result files or prefilled database are included. The English JPG duplicates the PDF. The Tamil document contains a mixed-script invoice ID. Check the actual scan against the fields.
- Choose English, Tamil or Tamil + English before adding files. Use bilingual mode for Tamil invoices containing Latin identifiers. Drop multiple JPG, PNG, WebP or unlocked PDF files. Allow 20 MB per file, 25 megapixels per input image and up to 10 PDF pages. Each file represents one invoice. Split unrelated invoices before upload.
- Open **Review**. Zoom and navigate pages. Click an OCR score to see the source page. OCR text shows the original reading and any alternate Tamil ID recognition. Blank fields need manual attention. Edit before saving. Verify requires vendor, ID, date and total. Saving a draft clears verification.
- Identical bytes are skipped, even if the language changes. Delete the record and import again to change OCR language. Matching vendor and invoice ID after removing spaces and case differences marks later files as potential duplicates. Correct an erroneous match by editing those fields. Deleting the earliest record promotes the next match.
- The top vendor chart covers all unique records. Click a bar to filter, then use search or status tabs. Totals include drafts and exclude flagged duplicates. Export includes every visible row, including duplicates if visible. Choose Verified for checked records only. Excel and CSV use a flat register. JSON includes evidence and OCR lines.
- Delete test records before working with client data. Files are processed in memory. SQLite holds extracted text, fields and page images at data/history.db until deleted. Data is not encrypted. Keep the database and exports private. Do not publish the server or use it on a shared network.

## How it works

React and CSS provide the review screen. FastAPI receives raw files on loopback. PDFium rasterises every PDF page, including digital PDFs. Pillow corrects image orientation and enhances grayscale contrast. Tesseract via tesserocr runs locally. For labelled Tamil IDs it can perform a second Latin pass over the last token. The field parser uses English and Tamil labels and numeric patterns. It looks for the first GSTIN, a vendor, buyer, date, invoice number, subtotal, GST or component taxes and total. Vendor fallback uses a candidate heading. SQLite stores history, openpyxl writes workbooks and Python handles CSV and JSON.

Word confidence averaged across a line or document measures OCR recognition, not accounting correctness. The UI shows original line scores or a second-pass word score on applicable IDs. Complex columns, handwritten receipts, stamps, negative amounts, multi-rate GST, conflicting headings, non-INR currencies and poor images need review. No GST validation, line-item accounting or tax advice is provided.

## Development and tests

The compiled web/bundle.js is checked in. To edit the interface change client.jsx or web/style.css. Run npm ci and npm run build to rebuild the React bundle. Run the following using the project environment from the repository root.

```sh
python -m unittest discover -s tests -v
python -m pip install playwright
python -m playwright install chromium
python tests/browser.py
```

Stop other instances first. The browser test uses a temporary database. It checks actual OCR, deduplication, editing, persistence, three export formats, filters, theme switching and mobile page width.

## GitHub

Commit the extracted contents, including models, samples, web, tests and .gitignore. Exclude data, .venv, node_modules and private documents. GitHub Pages cannot run this Python backend.

English and Tamil models come from [Tesseract tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) under Apache 2.0, included at models/LICENSE. The packaged React interface includes React and React DOM under the MIT terms in React-LICENSE.txt.
