"""Shared record paint: real Chrome Law and workbench CSS, isolated DOM fixture."""
from pathlib import Path
import shutil
from playwright.sync_api import sync_playwright

WEB = Path(__file__).resolve().parents[1] / 'main_computer/web/applications'


def test_vulcan_record_selection_paint_and_reversal():
    with sync_playwright() as pw:
        executable = shutil.which('chromium') or shutil.which('google-chrome')
        browser = pw.chromium.launch(headless=True, **(
            {'executable_path': executable, 'args': ['--no-sandbox']} if executable else {}))
        try:
            page = browser.new_page()
            page.set_content('''<body class="mcel-workbench-page">
              <main id="root" data-mcel-presentation="expert">
                <section data-mcel-purpose="navigation" data-collection>
                  <div id="nav" data-record-key="nav" aria-selected="true">Inbox</div>
                </section>
                <section data-mcel-purpose="workspace">
                  <div data-collection data-mcel-structured-list data-mcel-row-layout="email"
                    style="--mcel-list-columns:2">
                    <div id="mail" data-record-key="mail" data-mcel-record-row role="option" aria-selected="true">
                      <div data-mcel-row-identity><span data-record-field="sender" data-field-label="Sender">Sender</span>
                        <span data-record-field="subject" data-field-label="Subject">Subject</span></div>
                      <div data-mcel-row-description><span data-record-field="preview" data-field-label="Preview">Preview</span></div>
                      <div data-mcel-row-metadata><span data-record-field="date" data-field-label="Date">Date</span></div>
                    </div>
                    <div id="process" data-record-key="process" aria-selected="false">
                      <span data-record-field="name" data-field-label="Name">Python</span>
                      <span data-record-field="pid" data-field-label="PID">123</span>
                    </div>
                    <div id="radio" data-record-key="radio" data-mcel-radio-choice aria-selected="true">
                      <input type="radio"><span data-record-field="choice">Choice</span>
                    </div>
                  </div>
                  <div id="table" data-mcel-compact-table>
                    <div id="table-row" data-mcel-record-row aria-selected="true">
                      <span data-record-field="name">Docker</span></div>
                  </div>
                </section>
              </main>
              <main data-mcel-presentation="expert"><div id="outside" data-mcel-record-row aria-selected="true">Other root</div></main>
            </body>''')
            page.add_style_tag(path=str(WEB / 'styles/mcel-semantic-workbench.css'))
            page.add_script_tag(path=str(WEB / 'scripts/mcel-semantic-chrome-presentation-law.js'))
            page.evaluate('''() => {
              const root=document.querySelector('#root');
              // Stub only target discovery: production apply/clear and CSS run unchanged.
              window.params={root,ir:{application:{appId:'record-probe'}},
                bridge:{observeRuntimePresentationTargets:()=>({status:'source-bound',targets:[]})}};
              window.bg=id=>getComputedStyle(document.getElementById(id)).backgroundColor;
              window.snapshot=()=>Object.fromEntries(['mail','process','radio','table-row','outside'].map(id=>[id,bg(id)]));
            }''')
            before = page.evaluate('snapshot()')
            assert before['mail'] == 'rgb(37, 68, 81)'
            assert before['table-row'] == 'rgb(37, 68, 81)'
            assert page.evaluate("McelSemanticChromePresentationLaw.apply({...params,profile:'chrome-vulcan'}).status") == 'applied'
            selected = 'rgb(236, 236, 238)'
            ink = 'rgb(32, 33, 35)'
            assert page.evaluate("bg('mail')") == selected
            assert page.evaluate("bg('table-row')") == selected
            assert page.evaluate("bg('nav')") == selected
            assert page.evaluate("bg('process')") == before['process']
            assert page.evaluate("bg('radio')") == before['radio']
            assert page.evaluate("bg('outside')") == before['outside']
            assert page.evaluate('''() => [...document.querySelectorAll('#mail [data-record-field],#process [data-record-field]')].map(e=>getComputedStyle(e).color)''') == [ink]*6
            assert page.evaluate("getComputedStyle(document.querySelector('#mail [data-record-field]'),'::before').color") == 'rgb(96, 99, 106)'
            page.locator('#mail').hover()
            assert page.evaluate("bg('mail')") == selected
            page.evaluate('''() => {
              document.querySelector('#mail').setAttribute('aria-selected','false');
              document.querySelector('#process').setAttribute('aria-selected','true');
            }''')
            assert page.evaluate("bg('mail')") == before['process']
            assert page.evaluate("bg('process')") == selected
            page.evaluate('''() => {
              const row=document.querySelector('#mail').cloneNode(true);
              row.id='late';row.setAttribute('aria-selected','true');
              document.querySelector('#mail').after(row);
            }''')
            assert page.evaluate("bg('late')") == selected
            page.evaluate("McelSemanticChromePresentationLaw.apply({...params,profile:'chrome-strict-hierarchy'})")
            assert page.evaluate("bg('process')") == before['mail']
            assert page.evaluate("bg('late')") == before['mail']
            assert page.evaluate("bg('outside')") == before['outside']
        finally:
            browser.close()
