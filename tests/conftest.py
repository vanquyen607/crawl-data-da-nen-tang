import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest

# app.py re-wraps sys.stdout/sys.stderr on import, which breaks pytest capture.
# Save them and restore immediately after the import. The new wrappers must stay
# referenced: when TextIOWrapper is garbage-collected it closes the underlying
# buffer, which is the pytest capture tmpfile.
_out, _err = sys.stdout, sys.stderr
import app as app_module  # noqa: E402
import tools_app.routes as tools_routes  # noqa: E402
import progress_tracker  # noqa: E402
_keep_wrappers = (sys.stdout, sys.stderr)
sys.stdout, sys.stderr = _out, _err


@pytest.fixture()
def download_dir(tmp_path, monkeypatch):
    dl = tmp_path / 'downloads'
    dl.mkdir()
    monkeypatch.setattr(app_module, 'DOWNLOAD_DIR', str(dl))
    monkeypatch.setattr(tools_routes, 'DOWNLOAD_DIR', str(dl))
    return dl


@pytest.fixture()
def progress_dir(tmp_path, monkeypatch):
    import progress_tracker
    pdata = tmp_path / 'progress'
    pdata.mkdir()
    monkeypatch.setattr(progress_tracker, 'DATA_DIR', str(pdata))
    monkeypatch.setattr(progress_tracker, '_tasks', {})
    return pdata


@pytest.fixture()
def client(download_dir, progress_dir):
    import app as app_module
    app_module.app.config['TESTING'] = True
    return app_module.app.test_client()


@pytest.fixture()
def sample_csv(download_dir):
    def _make(name, rows, header):
        p = download_dir / name
        lines = [','.join(header)]
        lines += [','.join(r) for r in rows]
        p.write_text('\n'.join(lines) + '\n', encoding='utf-8-sig')
        return p
    return _make
