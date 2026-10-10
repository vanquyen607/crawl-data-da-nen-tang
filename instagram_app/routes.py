import os, time, threading, uuid, json
from flask import Blueprint, render_template, request, send_from_directory, jsonify
import pandas as pd
from .instagram import scrape_hashtag, scrape_profile
from progress_tracker import create_task, update, get_task

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOWNLOAD_DIR = os.path.join(BASE_DIR, 'static', 'downloads')
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

instagram_blueprint = Blueprint('instagram', __name__, template_folder='templates')


@instagram_blueprint.route('/', methods=['GET', 'POST'])
def index():
    result = None
    if request.method == 'POST':
        mode = request.form.get('mode', 'hashtag')
        hashtag = request.form.get('hashtag', '').strip().lstrip('#')
        username = request.form.get('username', '').strip().lstrip('@')
        ig_username = request.form.get('ig_username', '').strip()
        ig_password = request.form.get('ig_password', '')
        max_items = min(200, int(request.form.get('max_items', 50)))

        if mode == 'hashtag' and not hashtag:
            return render_template('instagram.html', error='Vui lòng nhập hashtag.')
        if mode == 'profile' and not username:
            return render_template('instagram.html', error='Vui lòng nhập username.')
        if not ig_username or not ig_password:
            return render_template('instagram.html', error='Vui lòng nhập tên đăng nhập và mật khẩu Instagram.')

        task_id = str(uuid.uuid4())[:8]
        label = f'Instagram #{hashtag}' if mode == 'hashtag' else f'Instagram @{username}'
        create_task(task_id, total=max_items, label=label)

        def run():
            try:
                if mode == 'hashtag':
                    data, err = scrape_hashtag(hashtag, max_items, ig_username, ig_password)
                else:
                    data, err = scrape_profile(username, max_items, ig_username, ig_password)
                fn = f'instagram_{hashtag or username}.csv'
                fp = os.path.join(DOWNLOAD_DIR, fn)
                if data:
                    pd.DataFrame(data).to_csv(fp, index=False, encoding='utf-8-sig')
                    update(task_id, progress=len(data), message=f'Hoàn thành: {len(data)} kết quả', status='completed')
                else:
                    update(task_id, progress=0, message=err or 'Không có kết quả', status='error' if err else 'completed')
            except Exception as e:
                update(task_id, progress=0, message=str(e), status='error')

        threading.Thread(target=run, daemon=True).start()
        return render_template('instagram.html', task_id=task_id, label=label)

    return render_template('instagram.html')


@instagram_blueprint.route('/downloads/<filename>')
def download_file(filename):
    return send_from_directory(DOWNLOAD_DIR, filename, as_attachment=True)
