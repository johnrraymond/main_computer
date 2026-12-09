import sys,json,pathlib,hashlib
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.sdk.resources import Resource
mode,nonce=sys.argv[1:]; p=pathlib.Path('/data'); secret='SECRET-FIXTURE-'+nonce
if mode in ('emit','retry_emit'):
 resource=Resource.create({'service.name':'bcfixture','fixture.id':nonce}); prov=TracerProvider(resource=resource); prov.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter(endpoint='http://collector:4318/v1/traces',timeout=5))); tracer=prov.get_tracer('bcfixture'); name='retry' if mode=='retry_emit' else 'root'
 with tracer.start_as_current_span(name,attributes={'fixture.id':nonce,'fixture.secret':secret}) as span:
  trace=format(span.get_span_context().trace_id,'032x')
  with tracer.start_as_current_span(name+'-child'): pass
 prov.shutdown(); (p/(name+'.id')).write_text(trace)
 if mode=='emit':
  reader=PeriodicExportingMetricReader(OTLPMetricExporter(endpoint='http://collector:4318/v1/metrics',timeout=5),export_interval_millis=60000); mp=MeterProvider(resource=resource,metric_readers=[reader]); mp.get_meter('bcfixture').create_counter('fixture.count').add(7,{'fixture.id':nonce}); assert mp.force_flush(timeout_millis=10000); mp.shutdown()
elif mode in ('verify','verify_retry'):
 name='retry' if mode=='verify_retry' else 'root'; trace=(p/(name+'.id')).read_text(); spans=[s for line in (p/'traces.jsonl').read_text().splitlines() for r in json.loads(line)['resourceSpans'] for sc in r['scopeSpans'] for s in sc['spans'] if s['traceId']==trace]; by={s['name']:s for s in spans}; assert set(by)=={name,name+'-child'} and by[name+'-child']['parentSpanId']==by[name]['spanId']
 if mode=='verify':
  metrics=[m for line in (p/'metrics.jsonl').read_text().splitlines() for r in json.loads(line)['resourceMetrics'] for sc in r['scopeMetrics'] for m in sc['metrics'] if m['name']=='fixture.count']; assert any(int(dp['asInt'])==7 and any(a['key']=='fixture.id' and a['value']['stringValue']==nonce for a in dp['attributes']) for m in metrics for dp in m['sum']['dataPoints'])
elif mode=='secret_exclusion':
 for filename in ('traces.jsonl','metrics.jsonl'): assert secret not in (p/filename).read_text() and 'fixture.secret' not in (p/filename).read_text()
else: raise ValueError(mode)
print('BC01D_PASS')
