import sys,fdb
mode,nonce=sys.argv[1:]; fdb.api_version(730); db=fdb.open('/fixture/fdb.cluster'); db.options.set_transaction_timeout(10000); db.options.set_transaction_retry_limit(10); key=('bc/'+nonce).encode(); counter=key+b'/counter'
if mode=='transaction_write': db[key]=nonce.encode(); db[counter]=b'0'
elif mode=='independent_read': assert db[key]==nonce.encode() and db[counter]==b'0'
elif mode=='conflict_retry':
 a=db.create_transaction(); b=db.create_transaction(); assert a[counter].wait()==b[counter].wait()==b'0'; a[counter]=b'1'; b[counter]=b'1'; a.commit().wait()
 try: b.commit().wait()
 except fdb.FDBError as e: assert e.code==1020; b.on_error(e).wait()
 else: raise AssertionError('FDB_CONFLICT_NOT_DETECTED')
 assert b[counter].wait()==b'1'; b[counter]=b'2'; b.commit().wait(); assert db[counter]==b'2'
elif mode=='restart_retain': assert db[key]==nonce.encode() and db[counter]==b'2'
else: raise ValueError(mode)
print('BC01D_PASS')
