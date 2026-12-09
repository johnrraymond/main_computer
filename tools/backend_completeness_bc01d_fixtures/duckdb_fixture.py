import sys,duckdb
mode,nonce=sys.argv[1:]; c=duckdb.connect(); c.execute('SET threads=1')
if mode=='write':
    c.execute('CREATE TABLE records(v VARCHAR,n INTEGER)'); c.executemany('INSERT INTO records VALUES (?,?)',[(nonce,2),(nonce,3),('other',10)]); c.execute("COPY records TO '/data/fixture.parquet' (FORMAT PARQUET)")
assert c.execute("SELECT SUM(n) FROM read_parquet('/data/fixture.parquet') WHERE v=?",[nonce]).fetchone()==(5,)
print('BC01D_PASS')
