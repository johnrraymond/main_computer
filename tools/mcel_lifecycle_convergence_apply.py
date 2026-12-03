"""MCA12H1/H2: guarded in-place lifecycle convergence; no full-file replacement."""
from pathlib import Path
import argparse
import os
import tempfile

ROOT = Path(__file__).resolve().parents[1]
EDITS = {'main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js': [('    // Hosts with no '
                                                                                  'independent domain '
                                                                                  'shutdown protocol can '
                                                                                  'delegate page\n'
                                                                                  '    // exit to the same '
                                                                                  'mount owner as explicit '
                                                                                  'disposal. BFCache is not '
                                                                                  'exit.\n'
                                                                                  '    const '
                                                                                  'onPageExit=event=>{if(!event.persisted)unmount();};',
                                                                                  '    // Permanent page '
                                                                                  'exit and explicit unmount '
                                                                                  'share one lifecycle '
                                                                                  'owner.\n'
                                                                                  '    // A persisted '
                                                                                  'pagehide freezes the '
                                                                                  'page; it does not dispose '
                                                                                  'the mount.\n'
                                                                                  '    const disposers=new '
                                                                                  'Set();\n'
                                                                                  '    const '
                                                                                  'onPageExit=event=>{if(!event.persisted)unmount();};\n'
                                                                                  '    function '
                                                                                  'onDispose(callback){\n'
                                                                                  '      '
                                                                                  'assert(mountOwners.get(root)===owner '
                                                                                  '&& '
                                                                                  'owner.status==="mounted","mount-not-active");\n'
                                                                                  '      assert(typeof '
                                                                                  'callback==="function","invalid-disposer");\n'
                                                                                  '      '
                                                                                  'disposers.add(callback);\n'
                                                                                  '      return '
                                                                                  '()=>disposers.delete(callback);\n'
                                                                                  '    }'),
                                                                                 ('      try { '
                                                                                  'api.unmount(); }\n'
                                                                                  '      catch(error) { '
                                                                                  'owner.status="dispose-refused"; '
                                                                                  'throw error; }\n'
                                                                                  '      '
                                                                                  'mountOwners.delete(root);\n'
                                                                                  '    }\n'
                                                                                  '    '
                                                                                  'if(options.disposeOnPageHide===true)global.addEventListener?.("pagehide",onPageExit);\n'
                                                                                  '    return '
                                                                                  'Object.freeze({...api,unmount});',
                                                                                  '      const errors=[];\n'
                                                                                  '      const '
                                                                                  'callbacks=[...disposers];disposers.clear();\n'
                                                                                  '      for(const dispose '
                                                                                  'of '
                                                                                  'callbacks){try{dispose();}catch(error){errors.push(error);}}\n'
                                                                                  '      try { '
                                                                                  'api.unmount(); } '
                                                                                  'catch(error) { '
                                                                                  'errors.push(error); }\n'
                                                                                  '      '
                                                                                  'if(errors.length){owner.status="dispose-refused";throw '
                                                                                  'new '
                                                                                  'AggregateError(errors,"MCEL '
                                                                                  'mount disposal '
                                                                                  'failed");}\n'
                                                                                  '      '
                                                                                  'mountOwners.delete(root);\n'
                                                                                  '    }\n'
                                                                                  '    '
                                                                                  'global.addEventListener?.("pagehide",onPageExit);\n'
                                                                                  '    return '
                                                                                  'Object.freeze({...api,onDispose,unmount});')],
 'main_computer/mcel_semantic_other_apps_host.py': [('    disposeOnPageHide:true,terminalPort:',
                                                     '    terminalPort:')],
 'main_computer/mcel_email_application.py': [("window.addEventListener('pagehide',()=>{disposed=true;port.cancelRead();clearInterval(timer);clearInterval(progressTimer);managed.dispose();app.unmount();},{once:true});",
                                              'app.onDispose(()=>{disposed=true;port.cancelRead();clearInterval(timer);clearInterval(progressTimer);managed.dispose();});')],
 'main_computer/mcel_onlyoffice_application.py': [("window.addEventListener('pagehide',()=>{workspace.programs.invalidate();if(!port.isClosed())app.unmount();},{once:true});",
                                                   'app.onDispose(()=>{workspace.programs.invalidate();});')],
 'main_computer/mcel_wallet_application.py': [('window.addEventListener("pagehide",()=>{closed=true;clearInterval(timer);eth?.removeListener?.("accountsChanged",providerChanged);eth?.removeListener?.("chainChanged",providerChanged);},{once:true});',
                                               'app.onDispose(()=>{closed=true;clearInterval(timer);eth?.removeListener?.("accountsChanged",providerChanged);eth?.removeListener?.("chainChanged",providerChanged);});')],
 'main_computer/mcel_worker_application.py': [('window.addEventListener("pagehide",()=>{{\n'
                                               '    clearInterval(marketplaceMonitor);identityLeaving=true;\n'
                                               '    '
                                               'if(identityRetryTimer!==null)clearTimeout(identityRetryTimer);\n'
                                               '    identityRetryTimer=null;\n'
                                               '  }},{{once:true}});',
                                               'app.onDispose(()=>{{\n'
                                               '    clearInterval(marketplaceMonitor);identityLeaving=true;\n'
                                               '    '
                                               'if(identityRetryTimer!==null)clearTimeout(identityRetryTimer);\n'
                                               '    identityRetryTimer=null;\n'
                                               '  }});')],
 'main_computer/mcel_slh_application.py': [('window.addEventListener("pagehide",()=>observer.disconnect(),{{once:true}});',
                                            'app.onDispose(()=>observer.disconnect());'),
                                           ('  window.addEventListener("resize",checkVisible);\n'
                                            '  checkVisible();',
                                            '  window.addEventListener("resize",checkVisible);\n'
                                            '  '
                                            'app.onDispose(()=>{{window.removeEventListener("scroll",checkVisible);window.removeEventListener("resize",checkVisible);}});\n'
                                            '  checkVisible();'),
                                           ('window.addEventListener("pagehide",()=>{{\n  leaving=true;',
                                            'app.onDispose(()=>{{\n  leaving=true;'),
                                           ('window.addEventListener("online",observeOnReturn);\n'
                                            'window.addEventListener("visibilitychange",()=>{{\n'
                                            '  if(document.visibilityState==="visible" &&\n'
                                            '     identityNotebookAttemptState==="retryable-failure")\n'
                                            '    scheduleIdentityNotebookRetry();\n'
                                            '}});\n'
                                            'window.addEventListener("pagehide",cancelIdentityNotebookRetry,{{once:true}});',
                                            'window.addEventListener("online",observeOnReturn);\n'
                                            'const observeVisibilityReturn=()=>{{\n'
                                            '  if(document.visibilityState==="visible" &&\n'
                                            '     identityNotebookAttemptState==="retryable-failure")\n'
                                            '    scheduleIdentityNotebookRetry();\n'
                                            '}};\n'
                                            'window.addEventListener("visibilitychange",observeVisibilityReturn);\n'
                                            'app.onDispose(()=>{{window.removeEventListener("online",observeOnReturn);window.removeEventListener("visibilitychange",observeVisibilityReturn);cancelIdentityNotebookRetry();}});'),
                                           ('window.addEventListener("pagehide",()=>{{if(healthPoll!==null)window.clearInterval(healthPoll);}});',
                                            'app.onDispose(()=>{{if(healthPoll!==null)window.clearInterval(healthPoll);}});')]}

def prepare(root):
    pending = {}
    for rel, edits in EDITS.items():
        path = root / rel
        raw = path.read_bytes()
        text = raw.decode('utf-8')
        # Preserve native newline convention and any UTF-8 BOM.
        newline = '\r\n' if '\r\n' in text else '\n'
        normalized = text.replace('\r\n','\n')
        result = normalized
        for old, new in edits:
            old_count, new_count = result.count(old), result.count(new)
            if old_count == 1 and new_count == 0:
                result = result.replace(old, new, 1)
            elif old_count == 0 and new_count == 1:
                continue
            else:
                raise RuntimeError(f'{rel}: unexpected anchor counts old={old_count} new={new_count}; no changes applied')
        if result != normalized:
            if newline == '\r\n': result = result.replace('\n','\r\n')
            pending[path] = (raw, result.encode('utf-8'))
    return pending

def apply(root, check=False):
    pending = prepare(root)
    print(f'MCA12H preflight PASS files_to_change={len(pending)}')
    if check: return len(pending)
    staged = []
    applied = []
    try:
        for path, (old, new) in pending.items():
            fd, tmp = tempfile.mkstemp(prefix='.mca12h-',dir=path.parent)
            staged.append((path, Path(tmp), old))
            with os.fdopen(fd,'wb') as handle: handle.write(new)
        for path, _, old in staged:
            if path.read_bytes() != old: raise RuntimeError(f'{path}: changed during preflight')
        for path, tmp, old in staged:
            os.replace(tmp,path);applied.append((path,old))
            print('MCA12H applied',path.relative_to(root))
    except Exception:
        for path,old in reversed(applied): path.write_bytes(old)
        raise
    finally:
        for _,tmp,_ in staged: tmp.unlink(missing_ok=True)
    print('MCA12H APPLIED')
    return len(pending)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    apply(ROOT,args.check)

if __name__=='__main__': main()
