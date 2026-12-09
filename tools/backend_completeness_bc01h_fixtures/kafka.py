import sys,time
from confluent_kafka import Producer,Consumer,TopicPartition,KafkaException,KafkaError
from confluent_kafka.admin import AdminClient,NewTopic
mode,pw,nonce,mechanism=sys.argv[1:]
conf={'bootstrap.servers':'broker:9092','security.protocol':'SASL_PLAINTEXT','sasl.mechanisms':mechanism,'sasl.username':'bc','sasl.password':pw,'socket.timeout.ms':5000}
topic='bc-'+nonce
values=[(nonce+':'+str(i)).encode() for i in range(3)]
def consume(group, count, explicit=False):
 c=Consumer({**conf,'group.id':group,'auto.offset.reset':'earliest','enable.auto.commit':False}); msgs=[]
 try:
  if explicit: c.assign([TopicPartition(topic,0,0)])
  else: c.subscribe([topic])
  deadline=time.monotonic()+35
  while len(msgs)<count and time.monotonic()<deadline:
   m=c.poll(1)
   if m is not None:
    assert not m.error(); msgs.append((m.offset(),m.value())); c.commit(message=m,asynchronous=False)
  assert len(msgs)==count,'KAFKA_RECORD_COUNT'
  if explicit:
   assert c.get_watermark_offsets(TopicPartition(topic,0),timeout=5,cached=False)==(0,len(values)),'KAFKA_UNEXPECTED_RECORD'
  return msgs
 finally: c.close()
if mode=='ready': assert AdminClient(conf).list_topics(timeout=5).brokers
elif mode=='publish':
 a=AdminClient(conf); a.create_topics([NewTopic(topic,1,1)])[topic].result(timeout=15); p=Producer(conf); errors=[]
 for v in values: p.produce(topic,v,partition=0,on_delivery=lambda e,m:errors.append(e))
 assert p.flush(20)==0 and errors==[None]*3
elif mode=='read': assert consume('read-'+str(time.time_ns()),3,True)==list(enumerate(values))
elif mode=='group_first': assert consume('group-'+nonce,1)==[(0,values[0])]
elif mode=='group_resume': assert consume('group-'+nonce,2)==list(enumerate(values[1:],1))
elif mode=='denied':
 errors=[]; p=Producer({**conf,'sasl.password':'wrong-fixture-password','message.timeout.ms':10000,'error_cb':lambda e:errors.append(e.code())}); p.produce(topic,b'forbidden'); p.flush(15); assert KafkaError._AUTHENTICATION in errors or KafkaError.SASL_AUTHENTICATION_FAILED in errors,'KAFKA_AUTH_NOT_PROVEN'; assert consume('verify-'+nonce,3,True)==list(enumerate(values))
else: raise ValueError(mode)
print('BC01D_PASS')
