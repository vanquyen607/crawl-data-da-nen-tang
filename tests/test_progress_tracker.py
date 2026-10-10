import json
import os

import progress_tracker as pt


def test_create_and_get_task(progress_dir):
    pt.create_task('t1', total=200, label='demo')
    t = pt.get_task('t1')
    assert t['status'] == 'running'
    assert t['total'] == 200
    assert t['label'] == 'demo'
    assert t['percent'] == 0
    assert t['error'] is None


def test_update_progress_and_percent(progress_dir):
    pt.create_task('t2', total=8)
    pt.update('t2', progress=2, message='2/8')
    t = pt.get_task('t2')
    assert t['percent'] == 25
    assert t['message'] == '2/8'


def test_percent_capped_at_100(progress_dir):
    pt.create_task('t3', total=10)
    pt.update('t3', progress=50)
    assert pt.get_task('t3')['percent'] == 100


def test_zero_total_does_not_divide_by_zero(progress_dir):
    pt.create_task('t4', total=0)
    assert pt.get_task('t4')['percent'] == 0


def test_completed_sets_finished_at(progress_dir):
    pt.create_task('t5')
    pt.update('t5', status='completed')
    t = pt.get_task('t5')
    assert t['finished_at'] is not None
    assert t['elapsed'] >= 0


def test_error_sets_status_and_error(progress_dir):
    pt.create_task('t6')
    pt.update('t6', error='boom')
    t = pt.get_task('t6')
    assert t['status'] == 'error'
    assert t['error'] == 'boom'
    assert t['finished_at'] is not None


def test_update_unknown_task_is_noop(progress_dir):
    pt.update('nope', progress=1)
    assert pt.get_task('nope') is None


def test_get_missing_task_returns_none(progress_dir):
    assert pt.get_task('missing') is None


def test_list_tasks(progress_dir):
    pt.create_task('a')
    pt.create_task('b')
    assert sorted(pt.list_tasks()) == ['a', 'b']


def test_persist_and_reload_from_disk(progress_dir, monkeypatch):
    pt.create_task('t7', total=4, label='persist')
    pt.update('t7', progress=1, message='x')
    fp = os.path.join(progress_dir, 't7.json')
    assert os.path.exists(fp)
    raw = json.load(open(fp, encoding='utf-8'))
    assert raw['label'] == 'persist'

    monkeypatch.setattr(pt, '_tasks', {})
    assert pt.get_task('t7') is None or pt.get_task('t7')['progress'] == 1
    t = pt.get_task('t7')
    assert t['progress'] == 1
    assert t['label'] == 'persist'
