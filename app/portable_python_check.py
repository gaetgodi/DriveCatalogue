"""Dependency-only check; does not enumerate drives or open a catalogue."""
from pathlib import Path
import sys
import struct
sys.dont_write_bytecode = True
if sys.version_info < (3, 12) or struct.calcsize('P') != 8:
    raise SystemExit('Windows x64 Python 3.12+ is required; see README.md.')
import ctypes
import sqlite3
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalogue_scan_service
with sqlite3.connect(':memory:') as db:
    assert db.execute('SELECT 1').fetchone() == (1,)
print('Python:', sys.version.split()[0], 'SQLite:', sqlite3.sqlite_version)
