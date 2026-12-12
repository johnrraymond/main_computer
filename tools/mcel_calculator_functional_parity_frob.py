"""Canonical Calculator behavioral oracle after retirement of the SPA.

Expected results are independent of the tested renderer. The 23 scenarios are
retained from the pre-purge differential battery; the removed implementation
is no longer instantiated or required. No real provider or production data.
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from typing import Any
from main_computer.mcel_calculator_expanded_host import compile_expanded, render_expanded_page
from tools.mcel_phase2b_browser import launch_semantic_browser
ROOT=Path(__file__).resolve().parents[1]
REPORT=Path('runtime/reports/mcel-calculator-functional-parity/report.json')
class BrowserProbeError(RuntimeError):
    def __init__(self,message,cases,page_errors):
        super().__init__(message);self.cases=cases;self.page_errors=page_errors

def _select_mode(page, mode: str) -> None:
    selector = page.locator(f'[data-mcel-mode-tabs] button[data-value="{mode}"]')
    if selector.count() and selector.is_visible():
        selector.click()
    else:
        page.locator('select[data-intent="intent:switch-mode"]').select_option(mode)
    page.wait_for_function('m => window.__mcelExpanded.app.readState("state:mode") === m',arg=mode)


def _candidate_eval(page, expression: str) -> dict:
    form = page.locator('form[data-intent="intent:evaluate"]')
    previous=page.locator('li[data-intent="intent:evaluate"]').count()
    form.locator('input[name="expression"]').fill(expression)
    form.locator('button[type="submit"]').click()
    page.wait_for_function('''count =>
      document.querySelectorAll('li[data-intent="intent:evaluate"]').length > count''',
      arg=previous,timeout=5000)
    return {'result':page.evaluate('window.__mcelExpanded.app.readState("state:arithmetic-result")'),
            'failed':bool(page.locator('[data-intent="intent:evaluate"][data-disposition="failed"]').count())}


def _mock_http(page) -> None:
    page.evaluate('''() => {
      window.__calcParityRequests=[];
      window.fetch=async (url, options={}) => {
        const path=String(url); const payload=JSON.parse(options.body || '{}');
        window.__calcParityRequests.push({path,payload});
        const input=String(payload.cell?.source||'');
        const text=input.includes('graph')?'x^2':input.includes('mathics')?
          'Integrate[x^2,x]':input.includes('why?')?'The result is four.':
          input.includes('prose')?'Please describe the calculation further.':'2+2';
        const data=path==='/api/applications/chat-console/cell/evaluate' ?
          {ok:true,output_cell:{id:'calculator-help-output-'+window.__calcParityRequests.length,
            type:'output',status:'ok',source_cell_id:payload.cell?.id,
            parts:[{id:'calculator-help-part',kind:'markdown',content:text}]}}:
          path==='/api/applications/calculator/mathics/prepare' ? {ok:true,ready:true}:
          path==='/api/applications/calculator/mathics/evaluate' ?
          {ok:true,result_text:'4'}:
          path==='/api/applications/calculator/mathics/ask' ?
          {ok:true,expression:'Integrate[x^2,x]'}:
          path==='/api/applications/calculator/qa' ?
          {ok:true,answer:'The result is four.'}:
          path==='/api/chat' ?
          {ok:true,content:String(payload.prompt||'').includes('graphing calculator request')?'x^2':'2+2'}:
          path.startsWith('/api/applications/chat-console/ai/capacity') || path.startsWith('/api/activity/') ?
          {ok:true} : {ok:false,error:'unexpected-path'};
        return {ok:data.ok,status:data.ok?200:404,json:async()=>data};
      };
    }''')


def _comparison(case: str, feature: str, expected: Any, candidate: Any,
                same: bool, *, mocked: bool = False, note: str = '') -> dict:
    return {'id':case,'feature':feature,'status':'PASS' if same else 'MISMATCH',
            'expected':expected,'candidate':candidate,'mockedHttp':mocked,
            'note':note or None}


def browser_comparison(repo: Path) -> dict:
    """Independent behavioral witnesses against fixed expected values, never live effects."""
    from playwright.sync_api import sync_playwright
    evidence: list[dict] = []
    observed_receipts: list[dict] = []
    page_errors: dict[str, list[str]] = {'canonical': []}
    with sync_playwright() as p:
        browser, backend = launch_semantic_browser(p)
        try:
            right = browser.new_page(viewport={'width':1100,'height':900})
            right.on('pageerror', lambda exc: page_errors['canonical'].append(str(exc)[:400]))
            # Never load remotely fetched resources. Both are assembled locally.
            right.route('**/*', lambda route: route.abort())
            # The two offline documents use opaque origins. Provide isolated
            # in-memory storage exclusively for Chat Console's thread store;
            # this never accesses the user's canonical browser storage.
            storage_stub="""() => {const data=new Map();
              Object.defineProperty(window,'localStorage',{configurable:true,value:{
                getItem:k=>data.get(String(k))??null,
                setItem:(k,v)=>data.set(String(k),String(v)),
                removeItem:k=>data.delete(String(k)),
                clear:()=>data.clear(),key:i=>[...data.keys()][i]??null,
                get length(){return data.size;}}});}"""
            right.evaluate(storage_stub)
            right.set_content(render_expanded_page(repo,promoted=True),wait_until='load')
            if right.locator('#mcel-expanded-diagnostic').inner_text() != 'Semantic Calculator ready':
                raise RuntimeError('Semantic candidate did not mount')
            # The deterministic core is shared, but this tests that both real
            # application event paths actually produce matching visible outputs.
            for expression, expected in (('2.5 + 3.25','5.75'), ('3 m + 40 cm','3.4 m'), ('7 * (3 + 2)','35')):
                current = _candidate_eval(right,expression)
                evidence.append(_comparison('arithmetic:'+expression,'arithmetic',
                    expected,current['result'],
                    not current['failed'] and expected==current['result']))
            # Bad units must fail rather than invent a number. Error text and
            # retention policies are separately reported, not assumed equal.
            prior=right.evaluate('window.__mcelExpanded.app.readState("state:arithmetic-result")')
            _candidate_eval(right,'3 m + 2 s')
            right.locator('li[data-intent="intent:evaluate"][data-disposition="failed"]').wait_for(state='attached',timeout=5000)
            candidate_after_error=right.evaluate('window.__mcelExpanded.app.readState("state:arithmetic-result")')
            evidence.append(_comparison('arithmetic:incompatible-units','arithmetic',
                {'failed':True,'lastGoodResultRetained':True},
                {'failed':True,'lastGoodResultRetained':candidate_after_error==prior},
                candidate_after_error==prior,
                note='Rejects incompatible units and retains last valid result.'))
            # Genuine keypad path, including clear and submit; not merely core API.

            pad = right.locator('[data-mcel-expression-pad]')
            arithmetic_field=right.locator('form[data-intent="intent:evaluate"] input[name="expression"]')
            assert arithmetic_field.input_value() and prior
            receipt_count=right.locator('li[data-intent="intent:evaluate"]').count()
            pad.locator('button[data-pad-action="clear"]').click()
            assert arithmetic_field.input_value()==''
            assert right.evaluate('window.__mcelExpanded.app.readState("state:arithmetic-result")')==''
            for key in ('2','+','3'):

                pad.locator('button[data-pad-action="'+key+'"]').click()
            incumbent_input = '2+3'
            candidate_input = right.locator('form[data-intent="intent:evaluate"] input[name="expression"]').input_value()
            evidence.append(_comparison('keypad-entry','expression-keypad',incumbent_input,
                                        candidate_input,incumbent_input==candidate_input
                                        and right.locator('li[data-intent="intent:evaluate"]').count()==receipt_count
                                        and right.evaluate('window.__mcelExpanded.app.readState("state:arithmetic-result")')==''))

            pad.locator('button[data-pad-action="submit"]').click()
            right.locator('[data-state="state:arithmetic-result"]').get_by_text('5').wait_for(timeout=5000)
            legacy_value = '5'
            new_value = right.evaluate('window.__mcelExpanded.app.readState("state:arithmetic-result")')
            evidence.append(_comparison('keypad-equals','expression-keypad',legacy_value,new_value,
                                        legacy_value==new_value))
            # Mode transitions must retain the user's expression, even though
            # the incumbent and candidate expose different mode topologies.
            legacy_before='2+3'
            candidate_before=right.locator('form[data-intent="intent:evaluate"] input[name="expression"]').input_value()

            _select_mode(right,'graphing')

            _select_mode(right,'basic')
            legacy_after='2+3'
            candidate_after=right.locator('form[data-intent="intent:evaluate"] input[name="expression"]').input_value()
            evidence.append(_comparison('mode-preserves-arithmetic-input','mode-state',
                {'before':legacy_before,'after':legacy_after},
                {'before':candidate_before,'after':candidate_after},
                candidate_before==candidate_after==legacy_before))
            # Graph uses the shared core; compare the real legacy draw and
            # actual semantic runtime plot's sampled near-origin values.
            _select_mode(right,'graphing')
            graph_form = right.locator('form[data-intent="intent:draw-graph"]')
            for k,v in [('expression','x^2'),('xMin','-2'),('xMax','2'),('yMin','-2'),('yMax','5')]:
                graph_form.locator('input[name="'+k+'"]').fill(v)
            graph_form.locator('button[type="submit"]').click()
            right.locator('[data-mcel-plot] svg path').wait_for(timeout=5000)
            samples = right.evaluate('window.__mcelExpanded.app.readState("state:graph-points")')
            graph_valid = bool(len(samples)>100
                               and any(abs(x['x']) < .02 and abs(x['y']) < .01 for x in samples))
            evidence.append(_comparison('graph:x^2','graph',
                {'samplesGreaterThan':100,'nearOrigin':True},
                {'samples':len(samples),'hasSvgPath':right.locator('[data-mcel-plot] svg path').count()>0},graph_valid,
                note='Verifies the expected mathematical graph, not pixel equivalence.'))
            # A constant graph retains the complete X domain when reset; a
            # clipped parabola cannot witness that full-domain redraw.
            graph_form.locator('input[name="expression"]').fill('2+2')
            graph_form.locator('button[type="submit"]').click()
            right.wait_for_function('() => window.__mcelExpanded.app.readState("state:graph-points")?.length > 150')
            samples=right.evaluate('window.__mcelExpanded.app.readState("state:graph-points")')
            # Reset defaults expose a real functional mismatch if they differ.

            left_defaults = {'x-min':'-10','x-max':'10','y-min':'-5','y-max':'5'}
            graph_form.locator('button[type="reset"]').click()
            candidate_defaults = {k:graph_form.locator('input[name="'+v+'"]').input_value()
                                  for k,v in (('x-min','xMin'),('x-max','xMax'),('y-min','yMin'),('y-max','yMax'))}
            evidence.append(_comparison('graph-reset-defaults','graph-reset',left_defaults,candidate_defaults,
                                        left_defaults==candidate_defaults and graph_form.locator('input[name="expression"]').input_value()=='2+2'))
            # The incumbent reset also re-renders, while resetting input
            # fields alone leaves the previous plotted sample coordinates.
            displayed_sample_limits={'minX':round(min(x['x'] for x in samples),5),
                                     'maxX':round(max(x['x'] for x in samples),5)}
            right.wait_for_function('() => {const rows=window.__mcelExpanded.app.readState("state:graph-points");return rows?.length>2 && rows[0].x < -9.9;}',timeout=5000)
            after_reset=right.evaluate('window.__mcelExpanded.app.readState("state:graph-points")')
            candidate_sample_limits=({'minX':round(min(x['x'] for x in after_reset),5),
                                      'maxX':round(max(x['x'] for x in after_reset),5)}
                                     if after_reset else None)
            reset_redrew=bool(candidate_sample_limits is not None and
                              candidate_sample_limits['minX'] <= -9.9 and
                              candidate_sample_limits['maxX'] >= 9.9)
            evidence.append(_comparison('graph-reset-redraw','graph-reset',
                {'redrew':True,'rangeX':[-10,10]},
                {'sampleRangeX':candidate_sample_limits,'previousRangeX':displayed_sample_limits},
                reset_redrew,note='A form reset is not a redraw of the previous graph.'))
            _mock_http(right)

            _select_mode(right,'symbolic')
            mf=right.locator('form[data-intent="intent:evaluate-symbolic"]')
            mf.locator('input[name="expression"]').fill('2+2');mf.locator('button[type="submit"]').click()
            right.locator('[data-state="state:symbolic-result"]').get_by_text('4').wait_for(timeout=5000)
            lr='4'
            cr=right.evaluate('window.__mcelExpanded.app.readState("state:symbolic-result")')
            evidence.append(_comparison('symbolic:evaluate','symbolic-evaluate',lr,cr,
                                        lr==cr,mocked=True))
            # The legacy Calculator had four separate AI entrypoints. The
            # semantic Calculator intentionally consolidates them into the
            # *one* embedded Help/Chat Console. Real, reviewed handoff actions
            # below preserve the old completion behavior without reviving
            # competing model prompts. HTTP responses remain test mocks.
            def compute_snapshot():
                return right.evaluate("""() => Object.fromEntries([
                    'arithmetic-expression','arithmetic-result','graph-expression',
                    'graph-x-min','graph-x-max','graph-y-min','graph-y-max','graph-points',
                    'symbolic-expression','symbolic-result'
                ].map(k=>[k,window.__mcelExpanded.app.readState('state:'+k)]))""")

            def ask_help(prompt: str):
                _select_mode(right,'help')
                computation_before=compute_snapshot()
                notebook=right.locator('[data-chat-console-embedded-notebook]')
                editor=notebook.locator('textarea').last
                editor.fill(prompt)
                before=notebook.locator('.chat-console-cell-output').count()
                notebook.get_by_role('button',name='Run',exact=True).last.click()
                right.wait_for_function('''count=>document.querySelectorAll('[data-chat-console-embedded-notebook] .chat-console-cell-output').length>count''',arg=before,timeout=6000)
                assert compute_snapshot()==computation_before, "Model output mutated computation before explicit handoff"
                return notebook

            help_notebook=ask_help('arithmetic: two and two')
            # The model reply alone must not change the current result.
            before_transfer=right.evaluate('window.__mcelExpanded.app.readState("state:arithmetic-result")')
            assert before_transfer!='4','ASSISTANT_AUTOMATIC_EXECUTION_REFUSED'
            help_notebook.locator('[data-chat-output-action="calculator-apply-arithmetic"]').last.click(timeout=5000)
            right.wait_for_function('''()=>window.__mcelExpanded.app.readState('state:arithmetic-result')==='4' ''',timeout=5000)
            new_a=right.locator('form[data-intent="intent:evaluate"] input[name="expression"]').input_value()
            evidence.append(_comparison('chat-applies-arithmetic','arithmetic-model-handoff',
                {'expression':'2+2','result':'4'},
                {'expression':new_a,'result':right.evaluate('window.__mcelExpanded.app.readState("state:arithmetic-result")')},
                '4'==right.evaluate('window.__mcelExpanded.app.readState("state:arithmetic-result")') and
                new_a=='2+2',mocked=True,
                note='Explicit handoff preserves the suggested expression and produces the expected result.'))


            help_notebook=ask_help('graph x squared')
            help_notebook.locator('[data-chat-output-action="calculator-apply-graph"]').last.click()
            right.wait_for_function('''()=>window.__mcelExpanded.app.readState('state:graph-points')?.length>10''',timeout=5000)
            old_g='x^2'
            new_g=right.locator('form[data-intent="intent:draw-graph"] input[name="expression"]').input_value()
            evidence.append(_comparison('chat-applies-graph','graph-model-handoff',
                {'expression':old_g,'drawSucceeded':True},
                {'expression':new_g,'sampleCount':len(right.evaluate('window.__mcelExpanded.app.readState("state:graph-points")'))},
                True and old_g==new_g,mocked=True))

            help_notebook=ask_help('mathics integrate x squared')
            symbolic_before=right.evaluate('window.__mcelExpanded.app.readState("state:symbolic-expression")')
            symbolic_result_before=right.evaluate('window.__mcelExpanded.app.readState("state:symbolic-result")')
            help_notebook.locator('[data-chat-output-action="calculator-review-symbolic"]').last.click()
            right.wait_for_function('''()=>window.__mcelExpanded.app.readState('state:symbolic-expression')==='Integrate[x^2,x]' ''',timeout=5000)
            old_m='Integrate[x^2,x]'
            new_m=right.locator('form[data-intent="intent:evaluate-symbolic"] input[name="expression"]').input_value()
            evidence.append(_comparison('chat-reviews-symbolic','symbolic-model-handoff',
                {'expression':old_m,'ok':True},
                {'expression':new_m,'result':right.evaluate('window.__mcelExpanded.app.readState("state:symbolic-result")')},
                True and old_m==new_m and
                symbolic_before!=new_m and
                right.evaluate('window.__mcelExpanded.app.readState("state:symbolic-result")')==symbolic_result_before,
                mocked=True,
                note='Model-derived symbolic expression is populated for review, never silently evaluated.'))

            # A question is answered by the same Chat Console with complete
            # dynamic calculator context; no second Q&A API/UI is introduced.

            help_notebook=ask_help('why?')
            displayed=help_notebook.locator('.chat-console-cell-output').last.inner_text()
            candidate_requests=right.evaluate('window.__calcParityRequests')
            qa_request=next((x['payload'] for x in reversed(candidate_requests)
                            if x['path'].endswith('/chat-console/cell/evaluate')),None)
            ctx=qa_request.get('embedded_context') if qa_request else None
            manual=right.evaluate('window.MainComputerChatConsole.getActiveEmbeddedContext()')
            qa_ok=bool(ctx and manual and ctx==manual and
                ctx.get('arithmetic',{}).get('result')=='4' and
                ctx.get('graph',{}).get('expression')=='x^2' and
                ctx.get('mathics',{}).get('expression')=='Integrate[x^2,x]' and
                'The result is four.' in displayed)
            evidence.append(_comparison('chat-result-qa-with-full-context','result-question',
                {'incumbentContextKeys':'basic_expression,basic_result,graph_expression,graph_range,mathics_expression,mathics_output'},
                {'chatContext':ctx,'answerText':displayed},qa_ok,mocked=True,
                note='Context semantics tested through the one Chat Console, not endpoint-shape equivalence.'))
            # Non-expressions received through Help must never offer Calculator
            # actions; text-only advice is not a typed, executable formula.
            help_notebook=ask_help('prose: please explain')
            latest=help_notebook.locator('.chat-console-cell-output').last
            actions=latest.locator('[data-chat-output-action]').count()
            evidence.append(_comparison('help-prose-never-creates-handoff','contextual-chat',
                {'expression':'none','actions':0},{'actions':actions,'text':latest.inner_text()},
                actions==0,mocked=True))
            # All four AI tasks use the existing embedded Chat Console.
            # The candidate never reaches the retired separate model/Q&A
            # endpoints; its notebook supplies the only model-input surface.
            paths=[req['path'] for req in right.evaluate('window.__calcParityRequests')]
            endpoint_count=sum(path=='/api/applications/chat-console/cell/evaluate' for path in paths)
            retired=[path for path in paths if path in (
                '/api/chat','/api/applications/calculator/mathics/ask',
                '/api/applications/calculator/qa')]
            one_help=(right.locator('[data-chat-console-embedded-notebook]').count()==1 and
                      right.locator('form[data-intent^="intent:ask-"]').count()==0 and
                      endpoint_count==5 and not retired)
            evidence.append(_comparison('help-single-model-terminus','contextual-chat',
                {'termini':1,'modelEndpoints':'shared-help-only'},
                {'termini':right.locator('[data-chat-console-embedded-notebook]').count(),
                 'requests':endpoint_count,'retiredEndpoints':retired},one_help,mocked=True))
            # Incumbent's clear removes both expression and previous output;
            # candidate generic reset may only clear the form field.


            _select_mode(right,'symbolic')
            if mf.locator('[data-mcel-clear-intent]').count():
                mf.locator('[data-mcel-clear-intent]').click()
                right.wait_for_function('() => window.__mcelExpanded.app.readState("state:symbolic-result") === "Mathics ready."',timeout=5000)
            incumbent_clear={'expression':'','output':'Mathics ready.'}
            candidate_clear={'expression':mf.locator('input[name="expression"]').input_value(),
                             'output':right.evaluate('window.__mcelExpanded.app.readState("state:symbolic-result")'),
                             'clearControlPresent':mf.locator('[data-mcel-clear-intent]').count()>0}
            evidence.append(_comparison('symbolic-clear-output','symbolic-clear',
                incumbent_clear,candidate_clear,all(candidate_clear.get(k)==v for k,v in incumbent_clear.items())
                and candidate_clear['clearControlPresent']))
            # The incumbent's graph template and token editing are genuine
            # interactive controls. Compare source-core results and caret
            # positions through both browser UIs, then exercise semantic
            # backspace/clear against normal keyboard editing.

            _select_mode(right,'graphing')
            r_expr=right.locator('form[data-intent="intent:draw-graph"] input[name="expression"]')
            r_expr.fill('')
            editor=right.locator('[data-mcel-expression-editor]')
            def editor_snapshot(page, selector):
                return page.evaluate('''selector => {const el=document.querySelector(selector);
                  return {expression:el.value,selectionStart:el.selectionStart,selectionEnd:el.selectionEnd};}''',selector)
            for token,expected,caret in (('sin()','sin()',4), ('x','sin(x)',5)):

                editor.locator('button[data-editor-token="'+token+'"]').click()
                right.wait_for_function("value => document.querySelector('form[data-intent=\"intent:draw-graph\"] input[name=\"expression\"]')?.value === value",
                                        arg=expected,timeout=5000)
                legacy_state={'expression':expected,'selectionStart':caret,'selectionEnd':caret}
                semantic_state=editor_snapshot(right,'form[data-intent="intent:draw-graph"] input[name="expression"]')
                evidence.append(_comparison('graph-editor:'+token,'graph-editor',legacy_state,semantic_state,
                                            legacy_state==semantic_state))

            editor.locator('button[data-editor-action="backspace"]').click()
            right.wait_for_function("() => document.querySelector('form[data-intent=\"intent:draw-graph\"] input[name=\"expression\"]')?.value === 'sin()'",timeout=5000)
            legacy_back={'expression':'sin()','selectionStart':4,'selectionEnd':4}
            semantic_back=editor_snapshot(right,'form[data-intent="intent:draw-graph"] input[name="expression"]')
            evidence.append(_comparison('graph-editor:backspace','graph-editor',legacy_back,semantic_back,
                                        legacy_back==semantic_back))

            editor.locator('button[data-editor-action="clear"]').click()
            right.wait_for_function("() => document.querySelector('form[data-intent=\"intent:draw-graph\"] input[name=\"expression\"]')?.value === ''",timeout=5000)
            legacy_clear={'expression':'','selectionStart':0,'selectionEnd':0}
            semantic_clear=editor_snapshot(right,'form[data-intent="intent:draw-graph"] input[name="expression"]')
            evidence.append(_comparison('graph-editor:clear','graph-editor',legacy_clear,semantic_clear,
                                        legacy_clear==semantic_clear))
            # The semantic candidate must mount the incumbent's real Chat
            # Console, not substitute a single Q&A response. Thread metadata,
            # live calculator context and multiple notebook cells are checked
            # here; live chat service behavior still requires hosted evidence.
            r_expr.fill('x+1')
            _select_mode(right,'help')
            chat=right.evaluate('''() => {
              const api=window.MainComputerChatConsole;
              const store=window.MainComputerChatThreads;
              const before=store?.getActive?.();
              const context=api?.getActiveEmbeddedContext?.();
              const cellBefore=document.querySelectorAll('[data-chat-console-embedded-notebook] textarea').length;
              api?.addCell?.('ai');
              const after=store?.getActive?.();
              return {
                nativeController:typeof api?.mountEmbedded==='function',
                threadId:before?.id||null,
                sameThread:!!before?.id && before.id===after?.id,
                origin:after?.metadata?.origin_app||'',
                linkedTarget:after?.metadata?.linked_targets?.[0]||null,
                context:context||null,
                cellsBefore:cellBefore,
                cellsAfter:document.querySelectorAll('[data-chat-console-embedded-notebook] textarea').length,
                storedCells:after?.cells?.length||0,
                runControl:!!document.querySelector('[data-chat-console-embedded-notebook] button') &&
                  [...document.querySelectorAll('[data-chat-console-embedded-notebook] button')].some(b=>b.textContent?.trim()==='Run')
              };
            }''')
            chat_ok=(chat['nativeController'] and chat['sameThread'] and
                     chat['origin']=='calculator' and chat['linkedTarget']=={
                       'app':'calculator','kind':'calculator-session','id':'calculator',
                       'path':'applications/calculator'} and
                     chat['context'] is not None and chat['context'].get('graph',{}).get('expression')=='x+1' and
                     chat['context'].get('target_kind')=='calculator-session' and
                     'arithmetic' in chat['context'].get('allowed_tools',[]) and
                     chat['cellsBefore']>=1 and chat['cellsAfter']==chat['cellsBefore']+1 and
                     chat['storedCells']>=chat['cellsAfter'] and chat['runControl'])
            evidence.append(_comparison('contextual-chat:controller-thread-context','contextual-chat',
                {'nativeController':'required','threadMetadata':'calculator-session',
                 'liveContext':True,'multipleCells':True},chat,chat_ok,
                note='Tests shared Chat Console controller reuse and session metadata; not live chat-provider parity.'))
            # Observe the real settled dispatch receipts. Embedded Help is a
            # delegated controller binding, not a direct capability invocation.
            observed_receipts = right.evaluate("() => window.__mcelExpanded.app.receipts().map(({intentId,disposition,sequence})=>({intentId,disposition,sequence}))")
        except Exception as exc:
            raise BrowserProbeError(f'{type(exc).__name__}: {exc}', evidence, page_errors) from exc
        finally:
            browser.close()
    return {'engine':'chromium', 'backend':backend, 'cases':evidence, 'pageErrors':page_errors, 'nativeReceipts':observed_receipts,
            'status': 'PASS' if evidence and all(x['status']=='PASS' for x in evidence)
                      and not any(page_errors.values()) else 'INCOMPLETE'}



EXPECTED_CASES=frozenset({
    'arithmetic:2.5 + 3.25','arithmetic:3 m + 40 cm','arithmetic:7 * (3 + 2)',
    'arithmetic:incompatible-units','keypad-entry','keypad-equals','mode-preserves-arithmetic-input',
    'graph:x^2','graph-reset-defaults','graph-reset-redraw','symbolic:evaluate',
    'chat-applies-arithmetic','chat-applies-graph','chat-reviews-symbolic','chat-result-qa-with-full-context',
    'help-prose-never-creates-handoff','help-single-model-terminus','symbolic-clear-output',
    'graph-editor:sin()','graph-editor:x','graph-editor:backspace','graph-editor:clear',
    'contextual-chat:controller-thread-context',
})

# Test coverage of existing expected-value cases, not an application registry.
NATIVE_EFFECT_CASES = {
    'intent:evaluate': ('arithmetic:2.5 + 3.25', 'arithmetic:incompatible-units', 'keypad-entry', 'keypad-equals'),
    'intent:draw-graph': ('graph:x^2', 'graph-reset-defaults', 'graph-reset-redraw'),
    'intent:evaluate-symbolic': ('symbolic:evaluate',),
    'intent:edit-graph-expression': ('graph-editor:sin()', 'graph-editor:x', 'graph-editor:backspace', 'graph-editor:clear'),
    'intent:clear-symbolic': ('symbolic-clear-output',),
    'intent:switch-mode': ('mode-preserves-arithmetic-input',),
    'intent:calculator-chat': ('chat-applies-arithmetic', 'chat-applies-graph', 'chat-reviews-symbolic', 'chat-result-qa-with-full-context', 'help-prose-never-creates-handoff', 'help-single-model-terminus', 'contextual-chat:controller-thread-context'),
}


def native_intent_effects(ir: dict, browser: dict) -> dict:
    """Join observed effects and receipts against the compiled intent inventory."""
    ids = [item['id'] for item in ir['intents']]
    cases = browser.get('cases', [])
    completed = {item.get('intentId') for item in browser.get('nativeReceipts', [])
                 if item.get('disposition') == 'completed' and type(item.get('sequence')) is int
                 and item['sequence'] > 0}
    effects = {}
    for intent_id, required in NATIVE_EFFECT_CASES.items():
        delegated = intent_id == 'intent:calculator-chat'
        passed = all(sum(case.get('id') == case_id and case.get('status') == 'PASS'
                         for case in cases) == 1 for case_id in required)
        effects[intent_id] = {
            'bindingKind': 'embedded-chat-controller' if delegated else 'native-dispatch',
            'cases': list(required), 'completedReceiptObserved': intent_id in completed,
            'passed': passed and (delegated or intent_id in completed),
        }
    return {'intentIds': sorted(ids), 'effects': effects,
            'passed': len(ids) == len(set(ids)) and set(ids) == set(effects)
                      and all(effect['passed'] for effect in effects.values())}


def assess(repo: Path=ROOT, *, browser: bool=True) -> dict:
    report={'schema':'mcel.calculator-canonical-functional.v1','status':'INCOMPLETE',
            'canonicalRoute':'/applications/calculator','promotionAuthorized':False,
            'liveProviderParity':'UNVERIFIED','humanDesignApproval':'UNVERIFIED',
            'browser':{'status':'UNVERIFIED','cases':[]}}
    try:
        ir=compile_expanded(repo)
        if ir['application']['appId']!='calculator':raise ValueError('wrong application identity')
        if browser:
            try:report['browser']=browser_comparison(repo)
            except BrowserProbeError as exc:report['browser']={'status':'INCOMPLETE','reason':str(exc),'cases':exc.cases,'pageErrors':exc.page_errors}
        report['nativeIntentEffects'] = native_intent_effects(ir, report['browser'])
        cases=report['browser']['cases']; ids=[x['id'] for x in cases]
        report['summary']={'browserCases':len(cases),'browserMismatches':sum(x['status']!='PASS' for x in cases),
            'missingCases':sorted(EXPECTED_CASES-set(ids)),'unexpectedCases':sorted(set(ids)-EXPECTED_CASES)}
        if (report['browser']['status']=='PASS' and len(ids)==len(EXPECTED_CASES) and set(ids)==EXPECTED_CASES
            and not report['summary']['browserMismatches']
            and report['nativeIntentEffects']['passed']): report['status']='PASS_ISOLATED'
    except Exception as exc:report['error']=f'{type(exc).__name__}: {exc}'
    return report

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--repo',type=Path,default=ROOT)
    parser.add_argument('--report',type=Path,default=REPORT);parser.add_argument('--no-browser',action='store_true')
    args=parser.parse_args(argv);repo=args.repo.resolve();result=assess(repo,browser=not args.no_browser)
    dest=args.report if args.report.is_absolute() else repo/args.report;dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n',encoding='utf8')
    print('MCEL_CALCULATOR_CANONICAL_FUNCTIONAL',result['status'],result.get('summary'),result.get('error',''),dest,flush=True)
    if result['browser'].get('reason'):print(result['browser']['reason'],flush=True)
    return 0 if result['status']=='PASS_ISOLATED' else 1

if __name__=='__main__':sys.exit(main())
