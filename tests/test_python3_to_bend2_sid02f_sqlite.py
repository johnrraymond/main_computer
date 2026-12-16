"""Real SQLite C-ABI and source-emission gates, not full SLH acceptance."""
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess

import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.native_scalar import assets
from tools.python3_to_bend2.syntax import TranslationError
from tools.python3_to_bend2.service_objects_gate import oracle
from tools.python3_to_bend2.build import compile_native, unpack_native
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''from contextlib import contextmanager
import sqlite3 as sql
from sqlite3 import Row
import threading

@contextmanager
def db(path):
    c = sql.connect(path, timeout=10)
    try:
        c.row_factory = Row
        with c:
            yield c
    finally:
        c.close()

def example(path):
    with db(path) as c:
        c.executescript('create table if not exists t(k integer primary key, v text);')
        c.executemany('insert into t values (?, ?)', [(1, 'first'), (2, 'second')])
    try:
        with db(path) as c:
            c.execute('insert into t values (?, ?)', (3, 'rolled back'))
            raise ValueError('rollback')
    except ValueError:
        pass
    try:
        with db(path) as c:
            c.execute('insert into t values (?, ?)', (1, 'duplicate'))
    except sql.IntegrityError:
        pass
    with db(path) as c:
        return [dict(row) for row in c.execute('select * from t order by k')]

def direct():
    c = sql.connect(':memory:', isolation_level=None)
    try:
        with c as conn:
            conn.execute('create table t(k int)')
            conn.execute('insert into t values (?)', (7,))
            return conn.execute('select k from t').fetchone()[0]
    finally:
        c.close()

def nested_lock():
    lock = threading.RLock()
    with lock:
        return direct()
'''


def test_source_emission():
    code = Compiler(SOURCE, 'sqlite_fixture.py').compile(cases=[])
    for op in ('sqlite_connect', 'sqlite_enter', 'sqlite_exit_ok', 'sqlite_rollback',
               'sqlite_close', 'sqlite_execute', 'sqlite_executemany', 'sqlite_executescript',
               'sqlite_row_factory', 'sqlite_fetchone', 'erris:SQLiteIntegrityError',
               'lock_poll', 'task_lock_release', 'dictcopy'):
        assert op in code
    asset = assets(code)['native_scalar_effects.c']
    assert b'libsqlite3.so.0' in asset and b'#include "service_sqlite.h"' not in asset


def test_unsupported_sqlite_api_refused():
    with pytest.raises(TranslationError):
        Compiler('import sqlite3\ndef f():\n    return sqlite3.connect(":memory:", uri=True)\n', 'sqlite_fixture.py').compile(cases=[])
    with pytest.raises(TranslationError):
        Compiler('from sqlite3 import register_adapter\ndef f():\n    return 0\n', 'sqlite_fixture.py').compile(cases=[])


def test_native_database_contract(native_store, tmp_path):
    c = native_store
    def op(name, *refs): return c(name, ','.join(refs))
    def text(s): return c('text', s)
    def integer(n): return c('integer', str(n))
    def tup(*refs): return op('tuple', *refs)
    def expect(ref, value): assert op('probe', ref) == value
    def ok(ref): assert ref.startswith('v'), op('probe', ref)
    def err(ref, tag):
        assert op('probe', ref).startswith('ERR:'+tag+':')
        assert op('flag', op('erris:SQLiteError', ref)) == '1'
        label=tag.removeprefix('SQLite')
        assert op('probe', op('type_name',op('catch',ref)))==f'OK:S{len(label)}:{label}'
    dbfile = tmp_path/'db.sqlite3'
    db = op('sqlite_connect', text(str(dbfile)), integer(1), text(''))
    ok(db)
    def execute(sql, *refs): return op('sqlite_execute', db, text(sql), tup(*refs))
    def select(sql): return op('sqlite_fetchone', execute(sql))
    ok(op('sqlite_executescript', db, text('PRAGMA foreign_keys=ON; CREATE TABLE p(k INTEGER PRIMARY KEY, v TEXT, blob BLOB, n INTEGER); CREATE TABLE q(k INTEGER REFERENCES p(k));')))
    rowfactory = op('sqlite_row_factory')
    ok(op('attrset:row_factory', db, rowfactory))
    sentinel = "x'); DROP TABLE p; --"
    expect(op('attr:rowcount', execute('INSERT INTO p VALUES (?,?,?,?)', integer(1), text(sentinel), c('bytes','0001ff'), c('none'))), 'OK:I1;')
    expect(op('attr:in_transaction', db), 'OK:B1;')
    # A separate CPython connection must not see uncommitted changes.
    with sqlite3.connect(dbfile) as other:
        assert other.execute('SELECT count(*) FROM p').fetchone() == (0,)
    ok(op('sqlite_exit_ok', db))
    expect(op('attr:in_transaction', db), 'OK:B0;')
    row = select('SELECT * FROM p')
    expect(op('index', row, text('V')), f'OK:S{len(sentinel)}:{sentinel}')
    expect(op('index', row, integer(-2)), 'OK:Y3:0001ff')
    expect(op('index', row, text('n')), 'OK:N;')
    expect(op('len', row), 'OK:I4;')
    expect(op('keys', row), 'OK:L[S1:kS1:vS4:blobS1:n]')
    expect(op('dictcopy', row), f'OK:D[S1:kI1;S1:vS{len(sentinel)}:{sentinel}S4:blobY3:0001ffS1:nN;]')
    expect(op('tuple_from', row), f'OK:T[I1;S{len(sentinel)}:{sentinel}Y3:0001ffN;]')
    with sqlite3.connect(dbfile) as other:
        assert other.execute('SELECT * FROM p').fetchall() == [(1, sentinel, b'\x00\x01\xff', None)]
    # SQLite uses bound parameters, not SQL interpolation or a Python fallback.
    err(execute('INSERT INTO p(k) VALUES (?)', integer(1)), 'SQLiteIntegrityError')
    ok(op('sqlite_rollback', db))
    err(execute('INSERT INTO q(k) VALUES (?)', integer(99)), 'SQLiteIntegrityError')
    ok(op('sqlite_rollback', db))
    err(execute('INSERT INTO p(k) VALUES (?)'), 'SQLiteProgrammingError')
    expect(op('attr:in_transaction', db), 'OK:B1;')
    ok(op('sqlite_rollback', db))
    err(execute('INSERT INTO p(k) VALUES (2); DELETE FROM p'), 'SQLiteProgrammingError')
    ok(execute('INSERT INTO p(k) VALUES (2)'))
    ok(op('sqlite_rollback', db))
    expect(op('index', select('SELECT count(*) FROM p'), integer(0)), 'OK:I1;')
    batch = op('list', tup(integer(3)), tup(integer(4)))
    expect(op('attr:rowcount', op('sqlite_executemany', db, text('INSERT INTO p(k) VALUES (?)'), batch)), 'OK:I2;')
    ok(op('sqlite_commit', db))
    cur = execute('SELECT k FROM p ORDER BY k')
    it = op('iter', cur)
    for key in (1,3,4): expect(op('index', op('next', it), integer(0)), f'OK:I{key};')
    assert op('next', it) == 'n'
    expect(op('sqlite_fetchone', cur), 'OK:N;')
    # tuple mode, UTF-8, scalar floating point, BLOB and NULL
    ok(op('attrset:row_factory', db, c('none')))
    utf8 = c('text_hex', 'c3a9')
    expect(op('sqlite_fetchone', execute('SELECT ?, ?, ?, ?', utf8, c('float_bits','3ff8000000000000'), c('bytes',''), c('none'))), 'OK:T[S1:éF3ff8000000000000;Y0:N;]')
    expect(op('sqlite_fetchall', execute('SELECT k FROM p ORDER BY k')), 'OK:L[T[I1;]T[I3;]T[I4;]]')
    # Closing with an active statement finalizes it and rolls back pending data.
    pending = execute('SELECT k FROM p ORDER BY k')
    ok(execute('INSERT INTO p(k) VALUES (5)'))
    ok(op('sqlite_close', db))
    err(op('sqlite_fetchone', pending), 'SQLiteProgrammingError')
    err(execute('SELECT 1'), 'SQLiteProgrammingError')
    with sqlite3.connect(dbfile) as other:
        assert other.execute('SELECT k FROM p ORDER BY k').fetchall() == [(1,),(3,),(4,)]
    ok(op('sqlite_close', db))
    db=op('sqlite_connect', text(str(dbfile)), integer(1), c('none'))
    ok(db)
    ok(execute('INSERT INTO p(k) VALUES (6)'))
    expect(op('attr:in_transaction',db),'OK:B0;')
    with sqlite3.connect(dbfile) as other:
        assert other.execute('SELECT k FROM p WHERE k=6').fetchone()==(6,)
    ok(op('sqlite_close',db))


def test_gc_and_commit_failure(native_store, tmp_path):
    c = native_store
    def op(name, *refs): return c(name, ','.join(refs))
    dbfile = tmp_path/'gc.sqlite3'
    db = op('sqlite_connect', c('text',str(dbfile)), c('integer','0'), c('text',''))
    def execute(sql): return op('sqlite_execute',db,c('text',sql),c('tuple'))
    assert op('sqlite_executescript',db,c('text','PRAGMA foreign_keys=ON; CREATE TABLE parent(k PRIMARY KEY); CREATE TABLE child(k REFERENCES parent(k) DEFERRABLE INITIALLY DEFERRED);')).startswith('v')
    assert execute('INSERT INTO child VALUES (1)').startswith('v')
    error = op('sqlite_exit_ok', db)
    assert op('probe',error).startswith('ERR:SQLiteIntegrityError:')
    assert op('probe',op('attr:in_transaction',db))=='OK:B0;'
    assert op('probe',op('sqlite_fetchone',execute('SELECT count(*) FROM child')))=='OK:T[I0;]'
    # Rooted cursor retains the connection even when not rooted independently.
    root=c('frame');cursor=execute('SELECT 7 UNION ALL SELECT 8')
    op('put:cursor',root,cursor)
    assert op('flag',op('collect_quiescent',root))=='1'
    assert op('probe',op('sqlite_fetchone',cursor))=='OK:T[I7;]'
    assert execute('INSERT INTO parent VALUES (2)').startswith('v')
    # Drop the frame; collector destroys statements before closing their owner.
    root=c('frame')
    assert op('flag',op('collect_quiescent',root))=='1'
    with sqlite3.connect(dbfile) as other:
        assert other.execute('SELECT * FROM parent').fetchall()==[]


def test_native_differential_when_bend_available(tmp_path):
    bend=shutil.which('bend')
    if not bend or os.name!='posix':pytest.skip('POSIX Bend toolchain required; source emission is not native execution')
    source=tmp_path/'entry.py';source.write_text(SOURCE,encoding='utf8')
    cases=[('example',[str(tmp_path/'oracle.sqlite3')]),('direct',[]),('nested_lock',[])]
    expected=oracle(source,'',cases,tmp_path,30)
    cases[0]=('example',[str(tmp_path/'native.sqlite3')])
    code=Compiler(SOURCE,'entry.py').compile(cases=cases)
    binary,_,_=unpack_native(compile_native(code,bend,False,300))
    exe=tmp_path/'program.bin';exe.write_bytes(binary);exe.chmod(0o700)
    proc=subprocess.run([str(exe)],cwd=tmp_path,capture_output=True,text=True,timeout=60)
    assert proc.returncode==0 and not proc.stderr
    assert proc.stdout.splitlines()==expected
