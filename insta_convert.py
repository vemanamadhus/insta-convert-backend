import os
import io
import uuid
import hmac
import zlib
import base64
import hashlib
import threading
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from werkzeug.utils import secure_filename
from PIL import Image

# Core Engine Imports
import fitz  # PyMuPDF
import pandas as pd
from docx import Document
import pdfplumber
from pdf2docx import Converter

# Crypto & AI Imports
from Crypto.Cipher import AES, DES3
from Crypto.Util.Padding import pad, unpad
from Crypto.PublicKey import RSA
from Crypto.Cipher import PKCS1_OAEP
import easyocr
import rembg

app = Flask(__name__)
CORS(app)

BASE_STORAGE_DIR = r"D:\Ddrive\AI\conversion_web\storage"
UPLOAD_FOLDER = os.path.join(BASE_STORAGE_DIR, "uploads")
OUTPUT_FOLDER = os.path.join(BASE_STORAGE_DIR, "converted")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

ocr_reader = None

def get_ocr_reader(langs=['en']):
    global ocr_reader
    if ocr_reader is None:
        ocr_reader = easyocr.Reader(langs)
    return ocr_reader

# --------------------------------------------------------------------------
# MASTER CONVERSION WORKER
# --------------------------------------------------------------------------
def process_file_conversion(job_id, input_path, output_path, target_format):
    with app.app_context():
        try:
            ext = os.path.splitext(input_path)[1].lower()
            
            # --- 1. OCR & TEXT EXTRACTION ---
            if target_format == 'TXT':
                if ext == '.pdf':
                    doc = fitz.open(input_path)
                    text = "".join([page.get_text() for page in doc])
                    doc.close()
                elif ext in ['.png', '.jpg', '.jpeg', '.webp', '.bmp']:
                    reader = get_ocr_reader()
                    results = reader.readtext(input_path, detail=0)
                    text = "\n".join(results)
                else:
                    with open(input_path, 'r', encoding='utf-8', errors='ignore') as f:
                        text = f.read()
                
                with open(output_path, 'w', encoding='utf-8') as f:
                    f.write(text)

            # --- 2. CONVERT FROM PDF ---
            elif target_format == 'DOCX' and ext == '.pdf':
                cv = Converter(input_path)
                cv.convert(output_path, start=0, end=None)
                cv.close()

            elif target_format == 'XLSX' and ext == '.pdf':
                all_tables = []
                with pdfplumber.open(input_path) as pdf:
                    for page in pdf.pages:
                        extracted = page.extract_tables()
                        for table in extracted:
                            df = pd.DataFrame(table[1:], columns=table[0])
                            all_tables.append(df)
                if all_tables:
                    final_df = pd.concat(all_tables, ignore_index=True)
                    final_df.to_excel(output_path, index=False)
                else:
                    pd.DataFrame({"Status": ["No tabular data detected"]}).to_excel(output_path, index=False)

            elif target_format == 'PNG' and ext == '.pdf':
                doc = fitz.open(input_path)
                if len(doc) > 0:
                    page = doc[0]
                    pix = page.get_pixmap()
                    pix.save(output_path)
                doc.close()

            # --- 3. CONVERT TO PDF ---
            elif target_format == 'PDF':
                if ext in ['.png', '.jpg', '.jpeg', '.webp', '.bmp']:
                    img = Image.open(input_path).convert('RGB')
                    img.save(output_path, 'PDF')
                elif ext == '.txt':
                    doc = fitz.open()
                    page = doc.new_page()
                    with open(input_path, 'r', encoding='utf-8', errors='ignore') as f:
                        page.insert_text((50, 50), f.read())
                    doc.save(output_path)
                    doc.close()
                else:
                    doc = fitz.open()
                    page = doc.new_page()
                    page.insert_text((50, 50), f"Converted Asset: {os.path.basename(input_path)}")
                    doc.save(output_path)
                    doc.close()

            # --- 4. AI BACKGROUND REMOVAL ---
            elif target_format == 'BG_REMOVE':
                with open(input_path, 'rb') as i:
                    input_data = i.read()
                    output_data = rembg.remove(input_data)
                with open(output_path, 'wb') as o:
                    o.write(output_data)

            elif not os.path.exists(output_path):
                with open(input_path, 'rb') as src, open(output_path, 'wb') as dst:
                    dst.write(src.read())

            print(f"🎉 Job {job_id} successfully converted to {output_path}")
        except Exception as e:
            print(f"❌ Conversion Error for Job {job_id}: {str(e)}")

# --------------------------------------------------------------------------
# API ROUTES
# --------------------------------------------------------------------------
@app.route('/api/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({"error": "No file stream present"}), 400
    
    file = request.files['file']
    target_format = request.form.get('target_format', 'TXT').upper()
    
    if file.filename == '':
        return jsonify({"error": "No file selected"}), 400

    job_id = str(uuid.uuid4())
    filename = secure_filename(file.filename)
    input_filename = f"{job_id}_{filename}"
    input_path = os.path.join(UPLOAD_FOLDER, input_filename)
    
    file.save(input_path)
    
    out_ext = target_format.lower() if target_format != 'BG_REMOVE' else 'png'
    output_filename = f"{job_id}_converted.{out_ext}"
    output_path = os.path.join(OUTPUT_FOLDER, output_filename)

    thread = threading.Thread(
        target=process_file_conversion,
        args=(job_id, input_path, output_path, target_format)
    )
    thread.start()

    return jsonify({"job_id": job_id, "status": "PROCESSING"}), 202

@app.route('/api/status/<job_id>', methods=['GET'])
def check_status(job_id):
    matched_files = [f for f in os.listdir(OUTPUT_FOLDER) if f.startswith(job_id)]
    if matched_files:
        return jsonify({
            "job_id": job_id,
            "status": "COMPLETED",
            "download_url": f"/api/download/{job_id}"
        }), 200
    return jsonify({"job_id": job_id, "status": "PROCESSING"}), 200

@app.route('/api/download/<job_id>', methods=['GET'])
def download_file(job_id):
    matched_files = [f for f in os.listdir(OUTPUT_FOLDER) if f.startswith(job_id)]
    if not matched_files:
        return jsonify({"error": "File not found"}), 404
    return send_file(os.path.join(OUTPUT_FOLDER, matched_files[0]), as_attachment=True)

# --- MERGE EXCEL / CSV API ---
@app.route('/api/merge-sheets', methods=['POST'])
def merge_sheets():
    files = request.files.getlist('files')
    if not files or len(files) < 2:
        return jsonify({"error": "At least 2 files are required to merge"}), 400

    dataframes = []
    for f in files:
        ext = os.path.splitext(f.filename)[1].lower()
        if ext == '.csv':
            df = pd.read_csv(f)
        elif ext in ['.xlsx', '.xls']:
            df = pd.read_excel(f)
        else:
            continue
        df['Source_File'] = f.filename
        dataframes.append(df)

    if not dataframes:
        return jsonify({"error": "No valid Excel or CSV files provided"}), 400

    merged_df = pd.concat(dataframes, ignore_index=True)
    output_buffer = io.BytesIO()
    merged_df.to_excel(output_buffer, index=False, engine='openpyxl')
    output_buffer.seek(0)

    return send_file(output_buffer, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', as_attachment=True, download_name='merged_data.xlsx')

# --- MERGE PDF API ---
@app.route('/api/merge-pdfs', methods=['POST'])
def merge_pdfs():
    files = request.files.getlist('files')
    if not files or len(files) < 2:
        return jsonify({"error": "At least 2 PDF files are required"}), 400

    merged_doc = fitz.open()
    for f in files:
        doc = fitz.open(stream=f.read(), filetype="pdf")
        merged_doc.insert_pdf(doc)
        doc.close()

    output_buffer = io.BytesIO()
    merged_doc.save(output_buffer)
    merged_doc.close()
    output_buffer.seek(0)

    return send_file(output_buffer, mimetype='application/pdf', as_attachment=True, download_name='merged_document.pdf')

# --- IMAGE COMPRESSOR API ---
@app.route('/api/compress-image', methods=['POST'])
def compress_image():
    if 'image' not in request.files:
        return jsonify({"error": "No image attached"}), 400
    
    file = request.files['image']
    target_kb = int(request.form.get('target_kb', 500))
    
    img = Image.open(file.stream).convert('RGB')
    quality = 95
    output_buffer = io.BytesIO()
    
    while quality > 5:
        output_buffer.seek(0)
        output_buffer.truncate()
        img.save(output_buffer, format='JPEG', quality=quality)
        if (output_buffer.tell() / 1024) <= target_kb:
            break
        quality -= 5
        
    output_buffer.seek(0)
    return send_file(output_buffer, mimetype='image/jpeg', as_attachment=True, download_name='compressed.jpg')

# --- HASH GENERATOR API ---
@app.route('/api/generate-hash', methods=['POST'])
def generate_hash():
    data = request.json or {}
    text = data.get('text', '')
    algo = data.get('algorithm', 'SHA-256').upper()
    category = data.get('category', 'crypto')
    secret = data.get('secret', '').encode('utf-8')
    encoding = data.get('encoding', 'hex')

    raw_bytes = text.encode('utf-8')
    result_bytes = b''

    if category == 'keyed':
        if algo == 'HMAC-SHA256':
            result_bytes = hmac.new(secret, raw_bytes, hashlib.sha256).digest()
        elif algo == 'HMAC-SHA512':
            result_bytes = hmac.new(secret, raw_bytes, hashlib.sha512).digest()
    elif category == 'non_crypto':
        if algo == 'CRC32':
            return jsonify({"hash": str(zlib.crc32(raw_bytes))})
        elif algo == 'ADLER32':
            return jsonify({"hash": str(zlib.adler32(raw_bytes))})
    else:
        if algo == 'SHA-256':
            result_bytes = hashlib.sha256(raw_bytes).digest()
        elif algo == 'SHA-512':
            result_bytes = hashlib.sha512(raw_bytes).digest()
        elif algo == 'MD5':
            result_bytes = hashlib.md5(raw_bytes).digest()

    output = base64.b64encode(result_bytes).decode() if encoding == 'base64' else result_bytes.hex()
    return jsonify({"hash": output})

# --- UNIVERSAL CRYPTO ENGINE API ---
@app.route('/api/crypto', methods=['POST'])
def crypto_engine():
    data = request.json or {}
    action = data.get('action', 'encrypt')
    text = data.get('text', '')
    algo = data.get('algorithm', 'AES').upper()
    key_str = data.get('key', '1234567890123456')

    key = key_str.encode('utf-8').ljust(16, b'\0')[:16]

    if algo == 'AES':
        cipher = AES.new(key, AES.MODE_ECB)
        if action == 'encrypt':
            ct = cipher.encrypt(pad(text.encode('utf-8'), AES.block_size))
            return jsonify({"result": base64.b64encode(ct).decode()})
        else:
            pt = unpad(cipher.decrypt(base64.b64decode(text)), AES.block_size)
            return jsonify({"result": pt.decode('utf-8')})

    elif algo == 'DES3':
        des_key = key_str.encode('utf-8').ljust(24, b'\0')[:24]
        cipher = DES3.new(des_key, DES3.MODE_ECB)
        if action == 'encrypt':
            ct = cipher.encrypt(pad(text.encode('utf-8'), DES3.block_size))
            return jsonify({"result": base64.b64encode(ct).decode()})
        else:
            pt = unpad(cipher.decrypt(base64.b64decode(text)), DES3.block_size)
            return jsonify({"result": pt.decode('utf-8')})
            
    elif algo == 'BASE64':
        if action == 'encrypt':
            return jsonify({"result": base64.b64encode(text.encode('utf-8')).decode()})
        else:
            return jsonify({"result": base64.b64decode(text).decode('utf-8')})

    return jsonify({"error": "Unsupported algorithm scheme"}), 400

if __name__ == '__main__':
    app.run(debug=True, port=5000)