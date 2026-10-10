import os, re
from flask import Blueprint, render_template, request, send_from_directory, jsonify
import pandas as pd
import json

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOWNLOAD_DIR = os.path.join(BASE_DIR, 'static', 'downloads')
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

tools_blueprint = Blueprint('tools', __name__, template_folder='templates')


@tools_blueprint.route('/')
def index():
    return render_template('tools.html')


@tools_blueprint.route('/api/files')
def api_files():
    if not os.path.isdir(DOWNLOAD_DIR):
        return jsonify([])
    files = []
    for f in sorted(os.listdir(DOWNLOAD_DIR), reverse=True):
        if f.startswith('._') or f == '.gitkeep' or f.startswith('facebook_error') or f.startswith('_temp'):
            continue
        fp = os.path.join(DOWNLOAD_DIR, f)
        if not os.path.isfile(fp):
            continue
        loai = 'google'
        if f.startswith('tiktok_'): loai = 'tiktok'
        elif f.startswith('facebook_'): loai = 'facebook'
        elif f.startswith('maps_'): loai = 'maps'
        elif f.startswith('instagram_'): loai = 'instagram'
        ext = 'csv' if f.endswith('.csv') else 'xlsx'
        try:
            df = pd.read_csv(fp, nrows=1) if ext == 'csv' else pd.read_excel(fp, nrows=1)
            cols = list(df.columns)
        except Exception:
            cols = []
        files.append({
            'ten': f,
            'loai': loai,
            'kich_thuoc': os.path.getsize(fp),
            'columns': cols,
            'ext': ext,
        })
    return jsonify(files)


@tools_blueprint.route('/api/merge', methods=['POST'])
def api_merge():
    data = request.json
    files = data.get('files', [])
    dedup_col = data.get('dedup_col', '')
    output_name = data.get('output_name', 'merged_data')

    if not files:
        return jsonify({'error': 'Chọn ít nhất 1 file'}), 400

    frames = []
    for fn in files:
        fp = os.path.join(DOWNLOAD_DIR, fn)
        if not os.path.isfile(fp):
            continue
        try:
            if fn.endswith('.csv'):
                df = pd.read_csv(fp, dtype=str)
            else:
                df = pd.read_excel(fp, dtype=str, engine='openpyxl')
            frames.append(df)
        except Exception as e:
            return jsonify({'error': f'Lỗi đọc {fn}: {e}'}), 500

    if not frames:
        return jsonify({'error': 'Không đọc được file nào'}), 400

    merged = pd.concat(frames, ignore_index=True)
    before = len(merged)

    if dedup_col and dedup_col in merged.columns:
        merged = merged.drop_duplicates(subset=[dedup_col], keep='first')
        merged = merged.reset_index(drop=True)

    merged = merged.fillna('')
    after = len(merged)
    removed = before - after

    safe = re.sub(r'[^\w\-]', '_', output_name)[:40]
    ext = 'csv'
    fp = os.path.join(DOWNLOAD_DIR, f'{safe}.{ext}')
    merged.to_csv(fp, index=False, encoding='utf-8-sig')

    return jsonify({
        'ok': True,
        'filename': f'{safe}.{ext}',
        'before': before,
        'after': after,
        'removed': removed,
        'columns': list(merged.columns),
    })


@tools_blueprint.route('/downloads/<filename>')
def download_file(filename):
    return send_from_directory(DOWNLOAD_DIR, filename, as_attachment=True)
