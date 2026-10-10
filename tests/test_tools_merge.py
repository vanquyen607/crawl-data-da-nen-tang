import json
import os


def test_tools_index(client):
    assert client.get('/tools/').status_code == 200


def test_tools_files_empty(client):
    assert client.get('/tools/api/files').get_json() == []


def test_tools_files_lists_and_classifies(client, sample_csv):
    sample_csv('tiktok_a.csv', [['u1']], ['user'])
    sample_csv('maps_b.csv', [['p1']], ['place'])
    sample_csv('random_c.csv', [['x']], ['col'])
    data = client.get('/tools/api/files').get_json()
    by_name = {f['ten']: f for f in data}
    assert by_name['tiktok_a.csv']['loai'] == 'tiktok'
    assert by_name['maps_b.csv']['loai'] == 'maps'
    assert by_name['random_c.csv']['loai'] == 'google'
    assert by_name['tiktok_a.csv']['ext'] == 'csv'


def test_merge_requires_files(client):
    r = client.post('/tools/api/merge', json={'files': []})
    assert r.status_code == 400
    assert 'error' in r.get_json()


def test_merge_missing_inputs_400(client):
    r = client.post('/tools/api/merge', json={'files': ['ghost.csv']})
    assert r.status_code == 400


def test_merge_with_dedup(client, download_dir, sample_csv):
    sample_csv('tiktok_a.csv', [['u1', '10'], ['u2', '20']], ['user', 'likes'])
    sample_csv('tiktok_b.csv', [['u2', '20'], ['u3', '30']], ['user', 'likes'])

    r = client.post('/tools/api/merge', json={
        'files': ['tiktok_a.csv', 'tiktok_b.csv'],
        'dedup_col': 'user',
        'output_name': 'my merged!',
    })
    data = r.get_json()
    assert r.status_code == 200
    assert data['ok'] is True
    assert data['before'] == 4
    assert data['after'] == 3
    assert data['removed'] == 1
    assert data['columns'] == ['user', 'likes']

    out = data['filename']
    assert out == 'my_merged_.csv'
    assert os.path.exists(os.path.join(download_dir, out))

    lines = open(os.path.join(download_dir, out), encoding='utf-8-sig').read().strip().splitlines()
    assert lines[0] == 'user,likes'
    assert len(lines) == 4


def test_merge_without_dedup_keeps_duplicates(client, sample_csv):
    sample_csv('tiktok_a.csv', [['u1'], ['u1']], ['user'])
    r = client.post('/tools/api/merge', json={
        'files': ['tiktok_a.csv'], 'dedup_col': '', 'output_name': 'nodedup',
    })
    data = r.get_json()
    assert data['before'] == 2
    assert data['after'] == 2
    assert data['removed'] == 0


def test_merge_unknown_dedup_col_noop(client, sample_csv):
    sample_csv('tiktok_a.csv', [['u1'], ['u1']], ['user'])
    r = client.post('/tools/api/merge', json={
        'files': ['tiktok_a.csv'], 'dedup_col': 'nope', 'output_name': 'x',
    })
    data = r.get_json()
    assert data['removed'] == 0
    assert data['after'] == 2


def test_merge_output_name_sanitized(client, sample_csv):
    sample_csv('tiktok_a.csv', [['u1']], ['user'])
    r = client.post('/tools/api/merge', json={
        'files': ['tiktok_a.csv'], 'output_name': 'a/b\\c: d*?"e',
    })
    filename = r.get_json()['filename']
    assert filename.endswith('.csv')
    assert '/' not in filename and '\\' not in filename and ':' not in filename
    assert len(filename) <= 44


def test_merge_corrupt_file_500(client, download_dir):
    (download_dir / 'tiktok_bad.csv').write_text('a,b\n1,2\n3,4,5', encoding='utf-8')
    r = client.post('/tools/api/merge', json={'files': ['tiktok_bad.csv']})
    assert r.status_code == 500
    assert 'error' in r.get_json()


def test_merged_files_hidden_from_dashboard_but_not_tools(client, sample_csv):
    sample_csv('tiktok_a.csv', [['u1']], ['user'])
    sample_csv('tiktok_b.csv', [['u2']], ['user'])
    client.post('/tools/api/merge', json={
        'files': ['tiktok_a.csv', 'tiktok_b.csv'], 'output_name': 'merged_data',
    })

    dash = [f['ten'] for f in client.get('/dashboard/files').get_json()]
    assert not any(n.startswith('merged_') for n in dash)

    tools = [f['ten'] for f in client.get('/tools/api/files').get_json()]
    assert 'merged_data.csv' in tools
