"""Read-only regression checks for the same validator used by both import modes."""
from io import BytesIO
from zipfile import ZipFile
from fastapi import UploadFile
from app.core import bundle_import as bundle, extended_demo as demo


def test_loose_and_zipped_demo_match():
    raw = demo.archive(include_common=True)
    with ZipFile(BytesIO(raw)) as archive:
        files = [UploadFile(filename=n.split('/')[-1], file=BytesIO(archive.read(n)))
                 for n in archive.namelist() if n.startswith('files/') and not n.endswith('/')]
    assert len(files) == 64
    _, loose = bundle.validate_package(files[::-1])
    _, zipped = bundle.validate_package([UploadFile(filename='test.zip', file=BytesIO(raw))])
    assert [(s['filename'], bundle.destination(s), s['data']) for s in loose] == [
        (s['filename'], bundle.destination(s), s['data']) for s in zipped]
    assert sum(s.get('stage') == 0 for s in loose) == 2
