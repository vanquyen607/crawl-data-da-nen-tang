import os, json, threading, uuid, time
from flask import Blueprint, render_template, request, jsonify
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
import pandas as pd
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(BASE_DIR, 'scheduler_jobs.json')
DOWNLOAD_DIR = os.path.join(BASE_DIR, 'static', 'downloads')
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

scheduler_blueprint = Blueprint('scheduler', __name__, template_folder='templates')

scheduler = BackgroundScheduler(daemon=True)
scheduler.start()


def _load_jobs():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return []


def _save_jobs(jobs):
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(jobs, f, indent=2, ensure_ascii=False)


def _run_scrape_job(job_id, platform, params):
    from progress_tracker import create_task, update
    task_id = str(uuid.uuid4())[:8]
    create_task(task_id, total=100, label=f'Scheduler {platform} #{job_id[:6]}')

    try:
        if platform == 'tiktok':
            from tiktok_app.scraper.hashtag_scraper import scrape_hashtag
            data = scrape_hashtag(params.get('hashtag', ''), max_videos=int(params.get('so_luong', 100)))
            fn = f'tiktok_{params.get("hashtag", "auto")}.csv'
        elif platform == 'google':
            from google_app.routes import scrape_google_search
            data = scrape_google_search(params.get('keyword', ''), num_results=int(params.get('num_results', 30)))
            fn = f'google_{params.get("keyword", "auto")}.xlsx'
        elif platform == 'maps':
            from maps_app.routes import crawl_maps
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
                page = browser.new_page()
                data = crawl_maps(page, params.get('keyword', ''), int(params.get('max_results', 20)))
                browser.close()
            fn = f'maps_{params.get("keyword", "auto")}_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
        elif platform == 'facebook':
            update(task_id, message='Facebook scheduler chưa hỗ trợ chạy nền', status='error')
            return
        elif platform == 'instagram':
            from instagram_app.instagram import scrape_hashtag
            data, err = scrape_hashtag(params.get('hashtag', ''), int(params.get('max_items', 30)))
            fn = f'instagram_{params.get("hashtag", "auto")}.csv'
        else:
            update(task_id, message=f'Platform {platform} không hỗ trợ', status='error')
            return

        fp = os.path.join(DOWNLOAD_DIR, fn)
        if platform in ('google', 'maps'):
            try:
                pd.DataFrame(data).to_excel(fp, index=False, engine='openpyxl')
            except Exception:
                fp = fp.replace('.xlsx', '.csv')
                pd.DataFrame(data).to_csv(fp, index=False, encoding='utf-8-sig')
        else:
            pd.DataFrame(data).to_csv(fp, index=False, encoding='utf-8-sig')

        update(task_id, progress=100, message=f'Hoàn thành: {len(data)} kết quả -> {fn}', status='completed')
    except Exception as e:
        update(task_id, progress=0, message=str(e), status='error')


def _register_job(job):
    job_id = job['id']
    platform = job['platform']
    params = job.get('params', {})
    cron = job.get('cron', '0 8 * * *')
    parts = cron.strip().split()
    if len(parts) != 5:
        return
    try:
        scheduler.add_job(
            func=_run_scrape_job,
            trigger=CronTrigger(minute=parts[0], hour=parts[1], day=parts[2], month=parts[3], day_of_week=parts[4]),
            args=[job_id, platform, params],
            id=job_id,
            replace_existing=True,
            misfire_grace_time=300,
        )
    except Exception as e:
        print(f'[SCHEDULER] Loi register job {job_id}: {e}')


def init_scheduler(app):
    """Call from app.py to load persisted jobs"""
    for job in _load_jobs():
        if job.get('enabled', True):
            _register_job(job)


@scheduler_blueprint.route('/')
def index():
    jobs = _load_jobs()
    return render_template('scheduler.html', jobs=jobs)


@scheduler_blueprint.route('/api/list')
def api_list():
    jobs = _load_jobs()
    for j in jobs:
        job = scheduler.get_job(j['id'])
        j['running'] = job is not None and job.next_run_time is not None
        j['next_run'] = str(job.next_run_time) if job and job.next_run_time else ''
    return jsonify(jobs)


@scheduler_blueprint.route('/api/create', methods=['POST'])
def api_create():
    data = request.json
    job_id = str(uuid.uuid4())[:12]
    job = {
        'id': job_id,
        'name': data.get('name', 'Job mới'),
        'platform': data.get('platform', 'tiktok'),
        'cron': data.get('cron', '0 8 * * *'),
        'enabled': True,
        'params': data.get('params', {}),
        'created_at': datetime.now().isoformat(),
    }
    jobs = _load_jobs()
    jobs.append(job)
    _save_jobs(jobs)
    _register_job(job)
    return jsonify({'ok': True, 'id': job_id})


@scheduler_blueprint.route('/api/delete/<job_id>', methods=['POST'])
def api_delete(job_id):
    jobs = [j for j in _load_jobs() if j['id'] != job_id]
    _save_jobs(jobs)
    try:
        scheduler.remove_job(job_id)
    except Exception:
        pass
    return jsonify({'ok': True})


@scheduler_blueprint.route('/api/toggle/<job_id>', methods=['POST'])
def api_toggle(job_id):
    jobs = _load_jobs()
    for j in jobs:
        if j['id'] == job_id:
            j['enabled'] = not j.get('enabled', True)
            if j['enabled']:
                _register_job(j)
            else:
                try:
                    scheduler.remove_job(job_id)
                except Exception:
                    pass
            _save_jobs(jobs)
            return jsonify({'ok': True, 'enabled': j['enabled']})
    return jsonify({'ok': False, 'error': 'Not found'}), 404
