"""Guarded CE4 rebase against 20261204-134425; preserves shared operational layout."""
from pathlib import Path
import argparse, hashlib, os, tempfile
ROOT=Path(__file__).resolve().parents[1]
OPTIONAL=set()
STAGES={'main_computer/viewport_routes_editor.py': {'final': '20226e619bbe0c694705edb5c37ec093f190fead24bd9bc37c2d49439d2995d9', 'inputs': {'0482766d27d5776ac32832b5d1785c6a84b942acd117959303f351c525ec0d8e': [(58, 59, '                entries = self._editor_directory_entries(repo, directory, limit=limit)\n', '                entries = self._editor_directory_entries(\n                    repo, directory, limit=limit, probe_children=body.get("probe_children") is not False\n                )\n'), (565, 566, '    def _editor_directory_entries(self, repo: Path, directory: Path, *, limit: int) -> list[dict[str, Any]]:\n', '    def _editor_directory_entries(self, repo: Path, directory: Path, *, limit: int, probe_children: bool = True) -> list[dict[str, Any]]:\n'), (579, 580, '                    "has_children": child.is_dir() and any(\n', '                    **({"has_children": child.is_dir() and any(\n'), (581, 582, '                    ),\n', '                    )} if probe_children else {}),\n')]}}, 'main_computer/web/applications/scripts/mcel-code-editor-workspace.js': {'final': 'ce8de8136ab8b7047788be1e1963700bd206665b3a54a4f02ad3a4534a9dacea', 'inputs': {'fb6eb29155e0bbb737466453ff9907fafd5513c9d21108e38537ecb1187d796e': [(85, 86, "    const r=await resolve(repo),response=await global.fetch('/api/applications/editor/files',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({repo_scope:r.repo,path:'',limit:1000})});\n", "    const r=await resolve(repo),response=await global.fetch('/api/applications/editor/files',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({repo_scope:r.repo,path:'',limit:1000,probe_children:false})});\n"), (232, 232, '', "        const inventory=await app.execute('intent:list-files');if(inventory.disposition!=='completed')throw Error('Repository inventory unavailable');\n"), (233, 234, "        const inventory=await app.execute('intent:list-files');if(inventory.disposition!=='completed')throw Error('Repository inventory unavailable');\n", '')]}}, 'main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js': {'final': '152b15a749f48614fdc9248dcee6b49c9a32abbbc8a4d4cbdcf125c580d16c4f', 'inputs': {'5936873832702437595ee97aa89e15cf4460151b76d01b0781f4318e149f4a7f': [(1512, 1512, '', '      for(const tree of nativeTrees)if(intent.id===tree.rootListingIntent||intent.id===tree.intent.id){\n        tree.listingError=["failed","refused-before-attempt"].includes(disposition)?String(reason||disposition):"";\n      }\n'), (1654, 1654, '', '      let nativeListing=null;\n'), (1870, 1870, '', '        nativeListing=nativeTrees.find(tree=>id===tree.rootListingIntent||id===tree.intent.id)||null;\n        if(nativeListing){nativeListing.pendingListing=colorOperationToken;nativeListing.listingError="";updateNativeTreeStatus(nativeListing);}\n'), (1993, 1993, '', '          let structureChanged=!tree.paths.has(entered)||JSON.stringify(previous)!==JSON.stringify(value);\n'), (1997, 1998, '              if(cached===path || cached.startsWith(path+"/"))tree.paths.delete(cached);\n', '              if(cached===path || cached.startsWith(path+"/")){tree.paths.delete(cached);structureChanged=true;}\n'), (1999, 2000, '          tree.paths.set(entered,clone(value));tree.current=entered;\n', '          if(structureChanged||!tree.native)tree.paths.set(entered,clone(value));\n          tree.current=entered;\n'), (2003, 2004, '            tree.collapsed.delete(path);\n', '            if(tree.collapsed.delete(path))structureChanged=true;\n          if(tree.native&&structureChanged)tree.structureVersion++;\n'), (2150, 2150, '', '        if(!disposed&&nativeListing?.pendingListing===colorOperationToken){\n          nativeListing.pendingListing=null;updateNativeTreeStatus(nativeListing);\n        }\n'), (3474, 3474, '', '      const signature=JSON.stringify([session.activePath,!!session.savePending,[...session.tabs].map(([path,tab])=>[path,!!tab.dirty,!!tab.conflict])]);\n      if(session.tabRenderSignature===signature)return;\n      session.tabRenderSignature=signature;\n'), (3596, 3596, '', '    function updateNativeTreeStatus(tree){\n      const admitted=editorWorkspace?.repositorySelected!==false&&editorWorkspace?.sessionReady?.()!==false;\n      const message=!admitted?"Select a repository to list project files.":tree.pendingListing||tree.refreshing?"Loading project files…":tree.listingError?"Directory unavailable: "+tree.listingError:!tree.paths.has("")?"Project files have not been loaded.":"";\n      if(tree.status.textContent!==message)tree.status.textContent=message;\n    }\n    function updateNativeTreeSelection(tree,selected){\n      if(tree.renderedSelection===selected)return;\n      const previous=tree.renderedRows?.get(tree.renderedSelection),next=tree.renderedRows?.get(selected);\n      if(previous)previous.setAttribute("aria-selected","false");\n      if(next)next.setAttribute("aria-selected","true");\n      tree.renderedSelection=selected;\n    }\n'), (3615, 3616, '      const visited=new Set();\n', '      const visited=new Set(),renderedRows=new Map();\n'), (3655, 3655, '', '          if(native)renderedRows.set(id,row);\n'), (3659, 3659, '', '            if(native)tree.structureVersion++;\n'), (3739, 3739, '', '        tree.renderedVersion=tree.structureVersion;tree.renderedRows=renderedRows;tree.renderedSelection=selected;\n'), (4234, 4239, '        const last=[...receipts].reverse().find(r=>r.intentId===tree.rootListingIntent || r.intentId===tree.intent.id);\n        const failed=last && ["failed","refused-before-attempt"].includes(last.disposition);\n        if(!tree.refreshing)tree.status.textContent=failed?"Directory unavailable: "+(last.reason||last.disposition):"";\n        if(Array.isArray(list) && tree.paths.size){updateFolderTree(n,holder,tree);return;}\n        holder.replaceChildren(elt("p",{role:"status"},failed?"Refresh to retry.":"Loading project files…"));\n', '        updateNativeTreeStatus(tree);\n        const select=n.selectionIntent&&c.intents.get(ref(n.selectionIntent));\n        const selected=select?read(ref(select.collectionSelection.target)):"";\n        if(tree.paths.has("")){\n          if(tree.renderedVersion!==tree.structureVersion||!holder.querySelector("[data-mcel-folder-tree]"))updateFolderTree(n,holder,tree);\n          else updateNativeTreeSelection(tree,selected);\n        }else if(holder.childNodes.length)holder.replaceChildren();\n'), (4660, 4661, '        directory.native=true;directory.status=status;\n', '        // The native tree owns its flat row, selection and disclosure presentation.\n        // Chrome may style the containing region and toolbar, not the dynamic rows.\n        host.setAttribute("data-mcel-unchromable","true");\n        directory.native=true;directory.status=status;directory.structureVersion=0;directory.renderedVersion=-1;\n        directory.pendingListing=null;directory.listingError="";\n'), (4667, 4667, '', '        if(editorWorkspace?.repositorySelected===false)refreshButton.disabled=collapse.disabled=true;\n'), (4668, 4669, '          if(disposed || directory.refreshing)return;\n', '          if(disposed || directory.refreshing || editorWorkspace?.repositorySelected===false || editorWorkspace?.sessionReady?.()===false)return;\n'), (4670, 4671, '          status.textContent="Loading…";\n', '          updateNativeTreeStatus(directory);\n'), (4681, 4684, '            status.textContent="";\n          }catch(error){status.textContent="Directory unavailable: "+String(error.message||error);}\n          finally{directory.refreshing=false;refreshButton.disabled=false;collapse.disabled=false;}\n', '            directory.listingError="";\n          }catch(error){directory.listingError=String(error.message||error);}\n          finally{directory.refreshing=false;refreshButton.disabled=false;collapse.disabled=false;updateNativeTreeStatus(directory);}\n'), (4687, 4689, '          for(const path of directory.paths.keys())if(path)directory.collapsed.add(path);\n          updateFolderTree(node,host,directory);persistEditorFolders(directory);\n', '          let changed=false;for(const path of directory.paths.keys())if(path&&!directory.collapsed.has(path)){directory.collapsed.add(path);changed=true;}\n          if(changed){directory.structureVersion++;updateFolderTree(node,host,directory);persistEditorFolders(directory);}\n'), (5024, 5026, "      const listing=await execute('intent:list-files',{},'workspace-restore');if(listing.disposition!=='completed')return false;\n      let parent='';for(const part of path.split('/').slice(0,-1)){parent+=(parent?'/':'')+part;const r=await execute('intent:browse-directory',{path:parent},'workspace-restore');if(r.disposition!=='completed')return false;}\n", "      const tree=nativeTrees[0];if(!tree)return false;\n      if(!tree.paths.has('')){const listing=await execute('intent:list-files',{},'workspace-restore');if(listing.disposition!=='completed')return false;}\n      let parent='';for(const part of path.split('/').slice(0,-1)){\n        parent+=(parent?'/':'')+part;\n        if(!tree.paths.has(parent)){const r=await execute('intent:browse-directory',{path:parent},'workspace-restore');if(r.disposition!=='completed')return false;}\n      }\n      // The port still requires current exact-parent evidence. Re-observe only\n      // that parent if it is not the active listing, not every ancestor.\n      if(tree.current!==parent){const r=parent?await execute('intent:browse-directory',{path:parent},'workspace-restore'):await execute('intent:list-files',{},'workspace-restore');if(r.disposition!=='completed')return false;}\n"), (5045, 5047, "          for(const path of [...requested].sort((a,b)=>a.split('/').length-b.split('/').length)){\n            if(disposed)return false;if(!tree.paths.has(path)){const r=await execute(tree.intent.id,{[tree.pathParameter]:path},'workspace-restore');if(r.disposition!=='completed')continue;}\n", '          // Never enumerate remembered folders. Only apply the saved visibility\n          // preference to branches already observed for explicitly restored files.\n          let changed=false;\n          for(const path of tree.paths.keys())if(path){\n            if(requested.has(path)){if(tree.collapsed.delete(path))changed=true;}\n            else if(!tree.collapsed.has(path)){tree.collapsed.add(path);changed=true;}\n'), (5048, 5050, '          for(const path of tree.paths.keys())if(path){if(requested.has(path))tree.collapsed.delete(path);else tree.collapsed.add(path);}\n          notify();return true;\n', '          if(changed){tree.structureVersion++;notify();}return true;\n')]}}, 'main_computer/web/applications/scripts/mcel-semantic-read-ports.js': {'final': '13dc62bc3b4b710e1bfd18bd3ee72862fd9c69e206f47e9a6706a2e4bae9e6c0', 'inputs': {'c59348f5415d92b0e806a067804c01730eaa2bdd1eb170bcd700ecf662952763': [(857, 858, '          const payload=await post("/api/applications/editor/files",{...editorScope,path:"",limit:500});\n', '          const payload=await post("/api/applications/editor/files",{...editorScope,path:"",limit:500,probe_children:false});\n'), (873, 874, '          const payload=await post("/api/applications/editor/files",{...editorScope,path:a.path,limit:500});\n', '          const payload=await post("/api/applications/editor/files",{...editorScope,path:a.path,limit:500,probe_children:false});\n')]}}}

def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def prepare(root):
    pending = {}
    for rel, stage in STAGES.items():
        path = root / rel
        if not path.exists() and rel in OPTIONAL:
            print("MCA12H3E2 CE TREE RESPONSIVENESS OPTIONAL_NOT_INSTALLED", rel)
            continue
        if not path.is_file() or path.is_symlink():
            raise RuntimeError(f"{rel}: missing or unsafe source")
        raw = path.read_bytes()
        original = raw.decode("utf-8")
        text = original.replace("\r\n", "\n")
        fingerprint = digest(text)
        if fingerprint == stage["final"]:
            continue
        edits = stage["inputs"].get(fingerprint)
        if edits is None:
            raise RuntimeError(f"{rel}: unexpected source fingerprint {fingerprint}; expected one of {list(stage['inputs'])} or {stage['final']}; no guarded edits applied")
        lines = text.splitlines(keepends=True)
        for start, end, before, after in reversed(edits):
            if "".join(lines[start:end]) != before:
                raise RuntimeError(f"{rel}: edit anchor mismatch")
            lines[start:end] = after.splitlines(keepends=True)
        changed = "".join(lines)
        if digest(changed) != stage["final"]:
            raise RuntimeError(f"{rel}: result fingerprint mismatch")
        if "\r\n" in original:
            changed = changed.replace("\n", "\r\n")
        pending[path] = (raw, changed.encode("utf-8"))
    return pending


def apply(root=ROOT, check=False):
    pending = prepare(root)
    print(f"MCA12H3E2 CE TREE RESPONSIVENESS preflight PASS files_to_change={len(pending)}")
    if check:
        return len(pending)
    staged, applied = [], []
    try:
        for path, (original, replacement) in pending.items():
            fd, name = tempfile.mkstemp(prefix=".mca12h3e2-ce4-", dir=path.parent)
            tmp = Path(name)
            staged.append((path, tmp, original))
            with os.fdopen(fd, "wb") as handle:
                handle.write(replacement)
            os.chmod(tmp, path.stat().st_mode & 0o777)
        for path, _, original in staged:
            if path.read_bytes() != original:
                raise RuntimeError(f"{path}: changed during preflight")
        for path, tmp, original in staged:
            os.replace(tmp, path)
            applied.append((path, original))
    except Exception:
        for path, original in reversed(applied):
            path.write_bytes(original)
        raise
    finally:
        for _, tmp, _ in staged:
            tmp.unlink(missing_ok=True)
    print("MCA12H3E2 CE TREE RESPONSIVENESS APPLIED")
    return len(pending)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    apply(ROOT, parser.parse_args().check)
