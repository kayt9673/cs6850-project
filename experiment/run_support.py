"""Durable CSV checkpoints and graceful pause support for research runners."""
import csv
import hashlib
import importlib.metadata
import json
import os
import platform
from pathlib import Path
from contextlib import contextmanager
import fcntl
import signal


def _manifest(config, datasets):
    code = Path(__file__).resolve().parent
    return {'config': config, 'python': platform.python_version(),
            'versions': {p: importlib.metadata.version(p) for p in
                         ('numpy', 'networkx', 'pandas', 'matplotlib')},
            'inputs': {str(s[k]): hashlib.sha256(Path(s[k]).read_bytes()).hexdigest()
                       for s in datasets for k in ('path', 'nodes_path') if s.get(k)},
            'code': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted(code.glob('*.py'))}}

def _write_manifest(path, metadata):
    temporary = path.with_suffix('.json.tmp')
    with temporary.open('w', encoding='utf-8') as stream:
        json.dump(metadata, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)

def _resume_rows(path, total):
    """Count durable CSV records, trimming a torn final record if needed."""
    if not path.exists():
        return 0, set(), False
    logged_plans = set()
    count = 0
    with path.open('r+b') as stream:
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        stream.seek(0)
        header_line = stream.readline()
        if not header_line:
            return 0, logged_plans, False
        if not header_line.endswith(b'\n'):
            stream.truncate(0)
            return 0, logged_plans, False
        fields = next(csv.reader([header_line.decode('utf-8')]))
        required = {'evaluation_index', 'mode', 'planning_seed', 'network', 'trial', 'strategy'}
        if not required <= set(fields):
            raise ValueError('Resume CSV header is incompatible with this runner')
        valid_end = stream.tell()
        while True:
            line = stream.readline()
            if not line:
                break
            try:
                values = next(csv.reader([line.decode('utf-8')]))
            except (UnicodeDecodeError, csv.Error):
                values = []
            if not line.endswith(b'\n') or len(values) != len(fields):
                if stream.tell() != size:
                    raise ValueError('Resume CSV has a damaged record before its end')
                stream.truncate(valid_end)
                break
            row = dict(zip(fields, values))
            try:
                index = int(row['evaluation_index'])
            except ValueError as exc:
                if stream.tell() == size:
                    stream.truncate(valid_end)
                    break
                raise ValueError('Resume CSV has an invalid evaluation index') from exc
            if index != count + 1:
                if stream.tell() == size:
                    stream.truncate(valid_end)
                    break
                raise ValueError('Resume CSV has a missing or duplicate evaluation')
            if row['mode'] == 'static':
                try:
                    logged_plans.add(int(row['planning_seed']))
                except ValueError as exc:
                    if stream.tell() == size:
                        stream.truncate(valid_end)
                        break
                    raise ValueError('Resume CSV has an invalid planning seed') from exc
            count += 1
            valid_end = stream.tell()
    if count > total:
        raise ValueError(f'Resume CSV has {count} rows; expected at most {total}')
    return count, logged_plans, True

@contextmanager
def _exclusive_run(output):
    # Advisory lock is released by the OS even after SIGKILL. Never unlink it:
    # unlinking would let another process lock a different inode at this path.
    with (output / '.run.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(f'Another process is already using {output}') from exc
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)

@contextmanager
def _pause_signals():
    requested = [False]

    def handler(signum, frame):
        if requested[0]:
            raise KeyboardInterrupt
        requested[0] = True
        print('\nPause requested; finishing the current method and saving results. '
              'Press Ctrl+C again to abandon the unfinished method.', flush=True)

    previous = {s: signal.signal(s, handler) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield requested
    finally:
        for s, old in previous.items():
            signal.signal(s, old)
