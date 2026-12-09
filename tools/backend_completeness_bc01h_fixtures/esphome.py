import sys,asyncio
from aioesphomeapi import APIClient,SensorState,SwitchState,SensorInfo,SwitchInfo
mode=sys.argv[1]
async def main():
 client=APIClient('device',6053,None); await client.connect(login=True)
 try:
  info=await client.device_info(); assert info.name=='bcfixture'; entities,_=await client.list_entities_services(); sensor=next(x for x in entities if isinstance(x,SensorInfo) and x.name=='Fixture sensor'); switch=next(x for x in entities if isinstance(x,SwitchInfo) and x.name=='Fixture switch'); queue=asyncio.Queue(); client.subscribe_states(queue.put_nowait)
  async def wait(pred):
   while True:
    s=await asyncio.wait_for(queue.get(),15)
    if pred(s): return s
  if mode=='sensor_event': await wait(lambda s:isinstance(s,SensorState) and s.key==sensor.key and abs(s.state-42)<1e-6)
  elif mode=='actuator_command':
   client.switch_command(switch.key,True); await wait(lambda s:isinstance(s,SwitchState) and s.key==switch.key and s.state); client.switch_command(switch.key,False); await wait(lambda s:isinstance(s,SwitchState) and s.key==switch.key and not s.state)
  elif mode!='ready': raise ValueError(mode)
 finally: await client.disconnect()
asyncio.run(main()); print('BC01D_PASS')
