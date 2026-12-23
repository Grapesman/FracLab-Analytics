"""Remove only unreferenced managed originals. Database deletion precedes unlink.

All original writers insert/lock raw.document before writing bytes. The cleanup
holds a conflicting table lock, then rechecks live keys, so a concurrent import
cannot acquire a reference to bytes being removed. Never touch external files,
backups, or filenames not belonging to the content-addressed store.
"""
from pathlib import Path
import os, re, logging
from sqlalchemy import select, delete, text
from sqlalchemy.exc import SQLAlchemyError
from . import schema as s
from .db import engine

log = logging.getLogger(__name__)
KEY = re.compile(r'[0-9a-f]{64}\.(?:xls|xlsx|xlsm|xlsb|txt|csv|pdf)')
WARNING = 'Записи удалены, но не все копии файлов удалось удалить из хранилища.'


def purge_documents(c, ids):
    """Return keys of deleted RAW documents. Do not touch the filesystem here."""
    keys = []
    for id_ in sorted(set(x for x in ids if x is not None)):
        doc = c.execute(select(s.document).where(s.document.c.id == id_).with_for_update()).mappings().one_or_none()
        if doc is None:
            continue
        # Any remaining import, well attachment, report or CORE document/source
        # reference protects the whole shared original and its provenance.
        u, ref = s.document_upload, s.source_reference
        def exists(q):
            return c.execute(q.limit(1)).first() is not None
        if exists(select(s.import_job.c.id).join(u, s.import_job.c.upload_id == u.c.id).where(u.c.document_id == id_)):
            continue
        if exists(select(u.c.id).where(u.c.document_id == id_, u.c.well_id.is_not(None))):
            continue
        live = False
        for table in s.metadata.tables.values():
            for fk in table.foreign_keys:
                if fk.column.table is s.document and table not in (u, ref):
                    live |= exists(select(fk.parent).where(fk.parent == id_))
                elif fk.column.table is ref:
                    live |= exists(select(fk.parent).join(ref, fk.parent == ref.c.id).where(ref.c.document_id == id_))
            if live:
                break
        if live:
            continue
        c.execute(delete(ref).where(ref.c.document_id == id_))
        c.execute(delete(u).where(u.c.document_id == id_))
        c.execute(delete(s.document).where(s.document.c.id == id_))
        keys.append(doc['storage_key'])
    return keys


def remove_files(keys=(), *, all_managed=False, get_engine=engine):
    """Run after commit. If unlink fails, report partial cleanup truthfully."""
    if not keys and not all_managed:
        return None
    root = Path(os.environ.get('ORIGINALS_DIR', 'originals'))
    try:
        with get_engine().begin() as c:
            c.execute(text("SET LOCAL lock_timeout = '10s'"))
            c.execute(text('LOCK TABLE raw.document IN SHARE MODE'))
            pending = set(keys)
            if all_managed and root.is_dir():
                pending.update(p.name for p in root.iterdir() if KEY.fullmatch(p.name))
            if not pending:
                return None
            live = set(c.execute(select(s.document.c.storage_key)).scalars())
            failed = False
            for key in pending - live:
                if not KEY.fullmatch(key):
                    failed = True
                    continue
                path = root / key
                try:
                    # Reject symlinks/non-regular entries; managed copies are regular files.
                    if path.is_symlink() or (path.exists() and not path.is_file()):
                        failed = True
                        continue
                    path.unlink(missing_ok=True)
                except OSError:
                    log.exception('Cannot remove managed original %s', key)
                    failed = True
            return WARNING if failed else None
    except (OSError, SQLAlchemyError):
        log.exception('Original cleanup failed after database commit')
        return WARNING


def result_with_cleanup(result, keys=(), *, all_managed=False, get_engine=engine):
    warning = remove_files(keys, all_managed=all_managed, get_engine=get_engine)
    if warning:
        result['warning'] = warning
    return result
