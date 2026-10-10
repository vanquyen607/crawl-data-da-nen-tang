import sys, io, os, json, time
import pandas as pd
from flask import Flask, render_template, jsonify, request, send_from_directory, Response
from dotenv import load_dotenv, find_dotenv

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

load_dotenv(find_dotenv(usecwd=True))

from flask_cors import CORS

from tiktok_app.routes import tiktok_blueprint
from google_app.routes import google_blueprint
from facebook_app.routes import facebook_blueprint
from maps_app import maps_blueprint
from instagram_app.routes import instagram_blueprint
from scheduler_app.routes import scheduler_blueprint, init_scheduler
from tools_app.routes import tools_blueprint
from progress_tracker import get_task

app = Flask(__name__)
app.config['SCHEDULER_API_ENABLED'] = True
CORS(app)

app.register_blueprint(tiktok_blueprint, url_prefix='/tiktok')
app.register_blueprint(google_blueprint, url_prefix='/google')
app.register_blueprint(facebook_blueprint, url_prefix='/facebook')
app.register_blueprint(maps_blueprint, url_prefix='/maps')
app.register_blueprint(instagram_blueprint, url_prefix='/instagram')
app.register_blueprint(scheduler_blueprint, url_prefix='/scheduler')
app.register_blueprint(tools_blueprint, url_prefix='/tools')

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOAD_DIR = os.path.join(BASE_DIR, 'static', 'downloads')
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

init_scheduler(app)

PLATFORM_MAP = {
    'tiktok': {'nhan': 'TikTok', 'icon': 'music-note-beamed', 'mau': '#db2777'},
    'google': {'nhan': 'Google Search', 'icon': 'google', 'mau': '#0284c7'},
    'maps': {'nhan': 'Google Maps', 'icon': 'geo-alt', 'mau': '#10b981'},
    'facebook': {'nhan': 'Facebook', 'icon': 'facebook', 'mau': '#1877f2'},
    'instagram': {'nhan': 'Instagram', 'icon': 'instagram', 'mau': '#e4405f'},
}


def _detect_loai(f):
    if f.startswith('tiktok_'): return 'tiktok'
    if f.startswith('instagram_'): return 'instagram'
    if f.startswith('facebook_'): return 'facebook'
    if f.startswith('maps_'): return 'maps'
    return 'google'


@app.route('/')
def home():
    return render_template('index.html')


# ===== Dashboard API =====

@app.route('/dashboard/data')
def dashboard_data():
    stats = {
        'tong_ban_ghi': 0, 'tong_file': 0,
        'theo_loai': {k: {'nhan': v['nhan'], 'icon': v['icon'], 'mau': v['mau'], 'file': 0, 'ban_ghi': 0} for k, v in PLATFORM_MAP.items()},
        'cac_file': []
    }
    if not os.path.isdir(DOWNLOAD_DIR):
        return jsonify(stats)
    for f in sorted(os.listdir(DOWNLOAD_DIR), reverse=True):
        if f.startswith('._') or f == '.gitkeep' or f.startswith('facebook_error') or f.startswith('_temp') or f.startswith('merged_'):
            continue
        fpath = os.path.join(DOWNLOAD_DIR, f)
        if not os.path.isfile(fpath):
            continue
        loai = _detect_loai(f)
        ban_ghi = 0
        try:
            if f.endswith('.csv'):
                ban_ghi = len(pd.read_csv(fpath))
            elif f.endswith('.xlsx'):
                ban_ghi = len(pd.read_excel(fpath))
        except Exception:
            ban_ghi = 0
        stats['theo_loai'][loai]['file'] += 1
        stats['theo_loai'][loai]['ban_ghi'] += ban_ghi
        stats['tong_ban_ghi'] += ban_ghi
        stats['tong_file'] += 1
        stats['cac_file'].append({
            'ten': f, 'loai': loai, 'ban_ghi': ban_ghi,
            'kich_thuoc': os.path.getsize(fpath), 'ngay_tao': os.path.getmtime(fpath),
        })
    return jsonify(stats)


@app.route('/dashboard/files')
def list_files():
    if not os.path.isdir(DOWNLOAD_DIR):
        return jsonify([])
    files = []
    for f in sorted(os.listdir(DOWNLOAD_DIR), reverse=True):
        if f.startswith('._') or f == '.gitkeep' or f.startswith('facebook_error') or f.startswith('_temp') or f.startswith('merged_'):
            continue
        fpath = os.path.join(DOWNLOAD_DIR, f)
        if not os.path.isfile(fpath):
            continue
        loai = _detect_loai(f)
        files.append({'ten': f, 'loai': loai, 'kich_thuoc': os.path.getsize(fpath), 'ngay_tao': os.path.getmtime(fpath)})
    return jsonify(files)


@app.route('/dashboard/file/<path:filename>/data')
def file_data(filename):
    fpath = os.path.join(DOWNLOAD_DIR, filename)
    if not os.path.isfile(fpath):
        return jsonify({'error': 'File not found'}), 404
    try:
        df = pd.read_csv(fpath) if fpath.endswith('.csv') else pd.read_excel(fpath, engine='openpyxl')
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    df = df.fillna('')
    cols = list(df.columns)
    rows = [{c: str(r[c]) for c in cols} for _, r in df.iterrows()]
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 50, type=int)
    search = request.args.get('search', '').strip().lower()
    sort_col = request.args.get('sort_col', '')
    sort_dir = request.args.get('sort_dir', 'asc')
    if search:
        rows = [r for r in rows if any(search in str(v).lower() for v in r.values())]
    if sort_col and sort_col in cols:
        rows.sort(key=lambda r: str(r.get(sort_col, '')).lower(), reverse=(sort_dir == 'desc'))
    total = len(rows)
    total_pages = max(1, (total + per_page - 1) // per_page)
    start = (page - 1) * per_page
    stats = {}
    for c in cols:
        vals = [str(r[c]) for r in rows if str(r[c])]
        stats[c] = {'unique': len(set(vals)), 'filled': len(vals), 'total': total}
    return jsonify({
        'columns': cols, 'rows': rows[start:start + per_page], 'total': total,
        'page': page, 'per_page': per_page, 'total_pages': total_pages,
        'stats': stats, 'filename': filename,
    })


# ===== Progress API =====

@app.route('/api/progress/<task_id>')
def api_progress(task_id):
    t = get_task(task_id)
    if not t:
        return jsonify({'error': 'Task not found'}), 404
    return jsonify(t)


# ===== File API / JSON Export =====

@app.route('/api/files')
def api_files_list():
    files = []
    if os.path.isdir(DOWNLOAD_DIR):
        for f in sorted(os.listdir(DOWNLOAD_DIR), reverse=True):
            if f.startswith('._') or f == '.gitkeep' or f.startswith('facebook_error'):
                continue
            fp = os.path.join(DOWNLOAD_DIR, f)
            if os.path.isfile(fp):
                loai = _detect_loai(f)
                ext = 'csv' if f.endswith('.csv') else 'xlsx'
                try:
                    df = pd.read_csv(fp, nrows=1) if ext == 'csv' else pd.read_excel(fp, nrows=1)
                    cols = list(df.columns)
                except Exception:
                    cols = []
                files.append({'name': f, 'platform': loai, 'size': os.path.getsize(fp), 'columns': cols, 'format': ext})
    return jsonify(files)


@app.route('/api/file/<path:filename>')
def api_file_data(filename):
    fpath = os.path.join(DOWNLOAD_DIR, filename)
    if not os.path.isfile(fpath):
        return jsonify({'error': 'File not found'}), 404
    try:
        df = pd.read_csv(fpath) if fpath.endswith('.csv') else pd.read_excel(fpath, engine='openpyxl')
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    df = df.fillna('')
    return jsonify({
        'filename': filename,
        'columns': list(df.columns),
        'total': len(df),
        'rows': [{c: str(r[c]) for c in df.columns} for _, r in df.iterrows()],
    })


@app.route('/api/file/<path:filename>/json')
def api_file_json(filename):
    fpath = os.path.join(DOWNLOAD_DIR, filename)
    if not os.path.isfile(fpath):
        return jsonify({'error': 'File not found'}), 404
    try:
        df = pd.read_csv(fpath) if fpath.endswith('.csv') else pd.read_excel(fpath, engine='openpyxl')
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    df = df.fillna('')
    data = df.to_dict(orient='records')
    return Response(
        json.dumps(data, ensure_ascii=False, indent=2),
        mimetype='application/json',
        headers={'Content-Disposition': f'attachment; filename="{filename.rsplit(".", 1)[0]}.json"'}
    )


if __name__ == '__main__':
    app.run(debug=True, use_reloader=False, port=5001)
