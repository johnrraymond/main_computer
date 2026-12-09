import sys,time,zenoh
mode,nonce=sys.argv[1:]; cfg=zenoh.Config(); cfg.insert_json5('mode','"client"'); cfg.insert_json5('connect/endpoints','["tcp/router:7447"]')
with zenoh.open(cfg) as s:
    if mode=='serve':
        q=s.declare_queryable('bc/fixture',lambda query:query.reply('bc/fixture',nonce)); time.sleep(600)
    else:
        replies=[r.ok.payload.to_string() for r in s.get('bc/fixture',timeout=5) if r.ok is not None]
        assert replies==[nonce]; print('BC01D_PASS')
