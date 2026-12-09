from tools.native_managed import guest


def test_failure_trace_keeps_context_and_rejects_unrelated_output(tmp_path):
    p = tmp_path/'stderr.log'
    marker = 'PY3_SERVICE_PRIMITIVE_FAILURE command=items objects=12/65536 bytes=100/67108864 stage=dispatch argc=1 arg0=12:LIST:0'
    context = [f'PY3_SERVICE_PRIMITIVE_CONTEXT back={i} command=text argc=0 result=1:STR:0' for i in range(32, 0, -1)]
    p.write_text('\n'.join(['unrelated stderr', marker, *context, 'other noise'])+'\n', encoding='utf8')
    assert guest.native_failure_trace(p) == [marker, *context]
