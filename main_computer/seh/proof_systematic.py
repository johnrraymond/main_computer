"""Additional SEH verification-only policy contracts, reviewed source spans.

An atomic observation is a contract on a decision *given* its observed value;
this is not a proof of input acquisition, the selected branch, or its effects.
The original coverage inventory supplies the other source decisions.
"""
# module, method, line, name, source condition, atoms, independent truth patterns
ADDITIONAL = (
('relay','SEHRelay._stream_event',84,'telemetry_socket','ws is not None',(('present','ws is not None'),),('1',)),
('relay','SEHRelay._stream_event',105,'telemetry_exception','exc is not None',(('present','exc is not None'),),('1',)),
('relay','SEHRelay._stream_event',109,'telemetry_cause',"cause in {'local_eof', 'local_read_error', 'write_error', 'write_queue_full', 'write_byte_budget', 'write_aggregate_budget', 'unspecified'}",(('allowed',"cause in {'local_eof', 'local_read_error', 'write_error', 'write_queue_full', 'write_byte_budget', 'write_aggregate_budget', 'unspecified'}"),),('1',)),
('relay','SEHRelay._stream_event',92,'telemetry_peer','isinstance(peer, tuple) and len(peer) > 1 and isinstance(peer[1], int)',(('tuple_ok','isinstance(peer, tuple)'),('length_ok','len(peer) > 1'),('port_ok','isinstance(peer[1], int)')),('111',)),
('relay','SEHRelay._stream_event',95,'telemetry_protocol','protocol is not None',(('present','protocol is not None'),),('1',)),
('relay','SEHRelay._stream_event',107,'telemetry_errno',"isinstance(getattr(exc, 'errno', None), int)",(('integer',"isinstance(getattr(exc, 'errno', None), int)"),),('1',)),
('relay','SEHRelay._stream_event',103,'telemetry_order','isinstance(order, bool)',(('boolean','isinstance(order, bool)'),),('1',)),
('relay','SEHRelay._stream_event',100,'telemetry_code','isinstance(code, int)',(('integer','isinstance(code, int)'),),('1',)),
('relay','SEHRelay._expire_pending',163,'expiry_lab_selector','lab_id',(('lab','lab_id'),),('1',)),
('relay','SEHRelay._send_slh',177,'send_lab_selector','lab_id',(('lab','lab_id'),),('1',)),
('relay','SEHRelay._handle_slh',199,'primary_registration','lab_id is None',(('primary','lab_id is None'),),('1',)),
('relay','SEHRelay._handle_slh',200,'primary_duplicate','self._slh is not None',(('occupied','self._slh is not None'),),('1',)),
('relay','SEHRelay._handle_slh',224,'authenticated_opcode',"op == 'authenticated'",(('matches',"op == 'authenticated'"),),('1',)),
('relay','SEHRelay._handle_slh',229,'data_opcode',"op == 'data'",(('matches',"op == 'data'"),),('1',)),
('relay','SEHRelay._handle_slh',258,'close_opcode',"op == 'close'",(('matches',"op == 'close'"),),('1',)),
('relay','SEHRelay._handle_slh',220,'lookup_lab_selector','lab_id',(('lab','lab_id'),),('1',)),
('relay','SEHRelay._handle_slh',260,'unknown_cause',"cause not in ('local_eof', 'local_read_error', 'write_error', 'write_queue_full', 'write_byte_budget', 'write_aggregate_budget')",(('unknown',"cause not in ('local_eof', 'local_read_error', 'write_error', 'write_queue_full', 'write_byte_budget', 'write_aggregate_budget')"),),('1',)),
('relay','SEHRelay._handle_slh',253,'backpressure_writer','writer is not None',(('present','writer is not None'),),('1',)),
('relay','SEHRelay._handle_slh',254,'backpressure_code',"cause in {'write_aggregate_budget', 'write_byte_budget', 'write_queue_full'}",(('pressure',"cause in {'write_aggregate_budget', 'write_byte_budget', 'write_queue_full'}"),),('1',)),
('relay','SEHRelay._handle_slh',267,'remote_pressure_code',"cause in ('write_queue_full', 'write_byte_budget', 'write_aggregate_budget')",(('pressure',"cause in ('write_queue_full', 'write_byte_budget', 'write_aggregate_budget')"),),('1',)),
('relay','SEHRelay._handle_slh',268,'remote_error_code',"cause in ('write_error', 'local_read_error')",(('error',"cause in ('write_error', 'local_read_error')"),),('1',)),
('relay','SEHRelay._handle_client',315,'register_lab','lab_id',(('lab','lab_id'),),('1',)),
('relay','SEHRelay._handle_client',317,'register_admin',"purpose == 'admin'",(('admin',"purpose == 'admin'"),),('1',)),
('relay','SEHRelay._handle_client',298,'admit_lab_selector','lab_id',(('lab','lab_id'),),('1',)),
('relay','SEHRelay._handle_client',350,'close_label','code is not None',(('present','code is not None'),),('1',)),
('relay','SEHRelay._handle_client',354,'close_writer','writer is not None',(('present','writer is not None'),),('1',)),
('relay','SEHRelay._handle_client',356,'remove_lab','lab_id',(('lab','lab_id'),),('1',)),
('relay','SEHRelay._handle_client',309,'admin_deadline',"purpose == 'admin'",(('admin',"purpose == 'admin'"),),('1',)),
('relay','SEHRelay._handle_client',325,'failed_writer_present','writer is not None',(('present','writer is not None'),),('1',)),
('relay','SEHRelay._handle_client',327,'failed_writer_code','pressure',(('pressure','pressure'),),('1',)),
('relay','SEHRelay._handle_client',328,'failed_writer_reason','pressure',(('pressure','pressure'),),('1',)),
('relay','SEHRelay.handler',367,'route_slh',"path == '/v1/seh/slh'",(('matches',"path == '/v1/seh/slh'"),),('1',)),
('relay','SEHRelay.handler',369,'route_client',"path == '/v1/seh/client'",(('matches',"path == '/v1/seh/client'"),),('1',)),
('relay','SEHRelay.handler',371,'route_admin',"path == '/v1/seh/admin'",(('matches',"path == '/v1/seh/admin'"),),('1',)),
('relay','SEHRelay.handler',379,'route_lab_slh',"parts[4] == 'slh'",(('matches',"parts[4] == 'slh'"),),('1',)),
('relay','SEHRelay.process_request',385,'route_lab_capabilities',"request.path == '/lab-capabilities'",(('matches',"request.path == '/lab-capabilities'"),),('1',)),
('relay','SEHRelay.process_request',388,'route_bound_health',"request.path in ('/healthz', '/readyz')",(('matches',"request.path in ('/healthz', '/readyz')"),),('1',)),
('relay','SEHRelay.stop',423,'stop_server','self._server is not None',(('present','self._server is not None'),),('1',)),
('relay','SEHRelay.stop',425,'stop_thread','self._thread is not None',(('present','self._thread is not None'),),('1',)),
('relay','main',442,'route_unbound_health',"request.path in ('/healthz', '/readyz')",(('matches',"request.path in ('/healthz', '/readyz')"),),('1',)),
('relay','main',444,'unbound_status','is_health',(('health','is_health'),),('1',)),
('writer','StreamWriter.offer',88,'full_queue_refund','self._shared_budget is not None',(('present','self._shared_budget is not None'),),('1',)),
('writer','StreamWriter._drain_queued_locked',103,'drain_until_empty','True',(),('',)),
('writer','StreamWriter._drain_queued_locked',109,'drain_refund','self._shared_budget is not None',(('present','self._shared_budget is not None'),),('1',)),
('writer','StreamWriter._run',125,'send_open_only','not self._closed.is_set()',(('closed','self._closed.is_set()'),),('0',)),
('writer','StreamWriter._run',134,'notify_failure','invoke_failure',(('notify','invoke_failure'),),('1',)),
('writer','StreamWriter._run',140,'send_refund','self._shared_budget is not None',(('present','self._shared_budget is not None'),),('1',)),
('writer','StreamWriter._run',130,'mark_failure','invoke_failure',(('notify','invoke_failure'),),('1',)),
)

# Exact arithmetic state updates. Delta observations are nonnegative; release
# relations are only valid when the release amount is owned (no underflow).
# module, method, line, name, exact source statement, expected direction
UPDATES = (
('relay','SEHRelay._handle_slh',209,'authenticated_count','self.authenticated_slh_count += 1','add'),
('relay','SEHRelay._handle_client',359,'closed_count','self.closed_streams += 1','add'),
('relay','SEHRelay._handle_client',322,'send_bytes','self.bytes_forwarded += len(data)','add'),
('relay','SEHRelay._handle_client',339,'receive_bytes','self.bytes_forwarded += len(raw)','add'),
('writer','SharedWriteBudget.reserve',31,'reserve_bytes','self._used += amount','add'),
('writer','SharedWriteBudget.release',39,'release_bytes','self._used -= amount','sub'),
('writer','StreamWriter.offer',92,'queue_charge','self._pending_bytes += len(data)','add'),
('writer','StreamWriter._drain_queued_locked',108,'queue_drain','self._pending_bytes -= len(data)','sub'),
('writer','StreamWriter._run',139,'inflight_release','self._pending_bytes -= len(data)','sub'),
)
