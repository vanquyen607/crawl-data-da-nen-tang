import time
import json
import os
import threading

_lock = threading.Lock()
_tasks = {}
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'progress')
os.makedirs(DATA_DIR, exist_ok=True)


def create_task(task_id, total=100, label=''):
    with _lock:
        _tasks[task_id] = {
            'progress': 0,
            'total': total,
            'status': 'running',
            'message': 'Đang khởi tạo...',
            'label': label,
            'error': None,
            'started_at': time.time(),
            'finished_at': None,
        }
        _persist(task_id)
    return task_id


def update(task_id, progress=None, message=None, status=None, error=None):
    with _lock:
        t = _tasks.get(task_id)
        if not t:
            return
        if progress is not None:
            t['progress'] = progress
        if message is not None:
            t['message'] = message
        if status is not None:
            t['status'] = status
            if status in ('completed', 'error'):
                t['finished_at'] = time.time()
        if error is not None:
            t['error'] = error
            t['status'] = 'error'
            t['finished_at'] = time.time()
        _persist(task_id)


def get_task(task_id):
    with _lock:
        t = _tasks.get(task_id)
        if not t:
            fp = os.path.join(DATA_DIR, f'{task_id}.json')
            if os.path.exists(fp):
                with open(fp, 'r', encoding='utf-8') as f:
                    t = json.load(f)
                _tasks[task_id] = t
            else:
                return None
        # compute percentage
        pct = 0
        if t['total'] > 0:
            pct = min(100, round(t['progress'] / t['total'] * 100, 1))
        return {**t, 'percent': pct, 'elapsed': round(time.time() - t.get('started_at', time.time()), 1)}


def list_tasks():
    with _lock:
        return list(_tasks.keys())


def _persist(task_id):
    t = _tasks.get(task_id)
    if t:
        fp = os.path.join(DATA_DIR, f'{task_id}.json')
        with open(fp, 'w', encoding='utf-8') as f:
            json.dump(t, f)
