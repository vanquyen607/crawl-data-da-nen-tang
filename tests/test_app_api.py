import io

import pandas as pd

import progress_tracker as pt


def test_home_page(client):
    r = client.get('/')
    assert r.status_code == 200


def test_progress_unknown_task_404(client):
    r = client.get('/api/progress/does-not-exist')
    assert r.status_code == 404
    assert r.get_json()['error'] == 'Task not found'


def test_progress_known_task(client):
    pt.create_task('api-task', total=10, label='l')
    pt.update('api-task', progress=5)
    r = client.get('/api/progress/api-task')
    assert r.status_code == 200
    data = r.get_json()
    assert data['percent'] == 50
    assert data['label'] == 'l'


def test_api_files_empty(client):
    r = client.get('/api/files')
    assert r.status_code == 200
    assert r.get_json() == []


def test_api_files_lists_csv(client, sample_csv):
    sample_csv('tiktok_a.csv', [['u1', '10'], ['u2', '20']], ['user', 'likes'])
    r = client.get('/api/files')
    data = r.get_json()
    assert len(data) == 1
    assert data[0]['name'] == 'tiktok_a.csv'
    assert data[0]['platform'] == 'tiktok'
    assert data[0]['format'] == 'csv'
    assert data[0]['columns'] == ['user', 'likes']


def test_api_file_data(client, sample_csv):
    sample_csv('maps_x.csv', [['A', '1'], ['B', '2']], ['name', 'phone'])
    r = client.get('/api/file/maps_x.csv')
    assert r.status_code == 200
    data = r.get_json()
    assert data['total'] == 2
    assert data['columns'] == ['name', 'phone']
    assert data['rows'][0]['name'] == 'A'


def test_api_file_data_missing_404(client):
    assert client.get('/api/file/nope.csv').status_code == 404


def test_api_file_json_download(client, sample_csv):
    sample_csv('google_g.csv', [['x']], ['col'])
    r = client.get('/api/file/google_g.csv/json')
    assert r.status_code == 200
    assert 'attachment' in r.headers['Content-Disposition']
    assert 'google_g.json' in r.headers['Content-Disposition']
    assert b'"col"' in r.data


def test_api_file_json_missing_404(client):
    assert client.get('/api/file/nope.csv/json').status_code == 404


def test_dashboard_files_skips_special_names(client, download_dir):
    (download_dir / '.gitkeep').write_text('')
    (download_dir / 'facebook_error.log').write_text('x')
    (download_dir / '_temp_a.csv').write_text('a,b\n1,2')
    (download_dir / 'merged_out.csv').write_text('a,b\n1,2')
    (download_dir / 'tiktok_ok.csv').write_text('a,b\n1,2\n3,4')
    r = client.get('/dashboard/files')
    names = [f['ten'] for f in r.get_json()]
    assert names == ['tiktok_ok.csv']


def test_dashboard_data_counts_rows(client, sample_csv):
    sample_csv('tiktok_a.csv', [['u1'], ['u2'], ['u3']], ['user'])
    sample_csv('google_b.csv', [['q1']], ['query'])
    data = client.get('/dashboard/data').get_json()
    assert data['tong_file'] == 2
    assert data['tong_ban_ghi'] == 4
    assert data['theo_loai']['tiktok']['file'] == 1
    assert data['theo_loai']['tiktok']['ban_ghi'] == 3
    assert data['theo_loai']['google']['ban_ghi'] == 1


def test_dashboard_data_detects_platforms(client, sample_csv):
    sample_csv('maps_m.csv', [['a']], ['n'])
    sample_csv('facebook_f.csv', [['a']], ['n'])
    sample_csv('instagram_i.csv', [['a']], ['n'])
    data = client.get('/dashboard/data').get_json()
    assert data['theo_loai']['maps']['file'] == 1
    assert data['theo_loai']['facebook']['file'] == 1
    assert data['theo_loai']['instagram']['file'] == 1


def test_file_data_pagination_search_sort(client, download_dir):
    rows = [{'name': f'user{i}', 'score': str(10 - i)} for i in range(10)]
    df = pd.DataFrame(rows)
    df.to_csv(download_dir / 'google_p.csv', index=False)

    r = client.get('/dashboard/file/google_p.csv/data?per_page=4&page=2')
    data = r.get_json()
    assert data['total'] == 10
    assert data['total_pages'] == 3
    assert len(data['rows']) == 4
    assert data['page'] == 2

    r = client.get('/dashboard/file/google_p.csv/data?search=user3')
    data = r.get_json()
    assert data['total'] == 1

    r = client.get('/dashboard/file/google_p.csv/data?sort_col=score&sort_dir=asc&per_page=10')
    data = r.get_json()
    assert data['rows'][0]['score'] == '1'


def test_file_data_missing_404(client):
    assert client.get('/dashboard/file/nope.csv/data').status_code == 404


def test_file_data_invalid_csv_500(client, download_dir):
    (download_dir / 'google_bad.csv').write_text('a,b\n1,2\n3,4,5', encoding='utf-8')
    assert client.get('/dashboard/file/google_bad.csv/data').status_code == 500
