/* Compose the external editor and file picker into MCEL-authored regions. */
(function(global){'use strict';
  function selectionCSV(result){
    const m=/^([A-Z]{1,3})([1-9][0-9]*)(?::([A-Z]{1,3})([1-9][0-9]*))?$/.exec(result.range);
    if(!m||!Array.isArray(result.cells))throw Error('INVALID_EXPORT_RANGE');
    const col=s=>[...s].reduce((n,c)=>n*26+c.charCodeAt(0)-64,0);
    const width=col(m[3]||m[1])-col(m[1])+1,height=Number(m[4]||m[2])-Number(m[2])+1;
    if(width<1||height<1||width*height>4096||result.cells.length!==width*height)throw Error('EXPORT_RANGE_LIMIT');
    const encode=v=>{let s=v===null?'':String(v);if(typeof v==='string'&&/^[\s\u0000-\u001f]*[=+@-]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"';};
    const lines=[];for(let r=0;r<height;r++)lines.push(result.cells.slice(r*width,(r+1)*width).map(c=>encode(c.value)).join(','));
    return lines.join('\r\n')+'\r\n';
  }
  function mount(root,importWorkbook,app,navigation={}){
    const region=name=>root.querySelector('[data-mcel-region="interface-region:onlyoffice.'+name+'"]');
    const header=region('header'),library=region('library'),editor=region('editor'),advanced=region('advanced'),activity=region('activity');
    if(!header||!library||!editor||!advanced||!activity)throw Error('ONLYOFFICE regions unavailable');
    const layout=root.firstElementChild;if(!layout)throw Error('MCEL layout unavailable');layout.classList.add('mcel-onlyoffice-layout');
    // Preserve the shared hint-driven layout and its scroll owners. Only mount
    // the external editor and supporting controls into their authored regions.
    const host=document.createElement('div');host.id='onlyoffice-editor-host';host.className='mcel-onlyoffice-editor-host';host.setAttribute('aria-label','Isolated spreadsheet editor');editor.append(host);
    const hint=document.createElement('p');hint.textContent='Click a workbook to open it.';host.append(hint);
    const picker=document.createElement('input');picker.type='file';picker.id='onlyoffice-upload-file';picker.accept='.xlsx,.xls,.csv,.tsv';picker.setAttribute('aria-label','Choose spreadsheet file to upload');
    picker.hidden=true;
    const importButton=document.createElement('button');importButton.type='button';importButton.textContent='Import';
    header.append(importButton,picker);
    importButton.addEventListener('click',()=>{picker.value='';picker.click();});
    const notice=document.createElement('output');notice.id='onlyoffice-status';notice.setAttribute('aria-live','polite');activity.prepend(notice);
    host.addEventListener('mcel:onlyoffice-error',event=>notice.textContent=String(event.detail));
    picker.addEventListener('change',async()=>{
      if(!picker.files.length||importButton.disabled)return;
      importButton.disabled=true;
      try{const receipt=await importWorkbook();if(receipt.disposition!=='completed')notice.textContent='Import failed: '+String(receipt.reason||receipt.disposition);}
      catch(error){notice.textContent='Import failed: '+String(error.message||error);}
      finally{picker.value='';importButton.disabled=false;}
    });
    const csvButton=document.createElement('button');csvButton.type='button';csvButton.textContent='Export selected range (CSV)';header.append(csvButton);
    csvButton.onclick=async()=>{csvButton.disabled=true;try{
      const read=async(operation,query)=>{const receipt=await app.execute('intent:read-workbook',{operation,query:JSON.stringify(query)});if(receipt.disposition!=='completed')throw Error(receipt.reason||receipt.disposition);return JSON.parse(app.readState('state:workbook-capability-result'));};
      const selection=await read('getSelection',{}),data=await read('getRange',selection.result);
      if(selection.workbook!==data.workbook||selection.editorToken!==data.editorToken)throw Error('WORKBOOK_CHANGED');
      const csv=selectionCSV(data.result),url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='selection.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);notice.textContent='Selected range exported; formula-like text escaped for CSV safety.';
    }catch(error){notice.textContent='CSV export failed: '+String(error.message||error);}finally{csvButton.disabled=false;}};
    const toggle=document.createElement('button');toggle.type='button';toggle.textContent='Advanced';toggle.setAttribute('aria-expanded','false');header.append(toggle);advanced.hidden=true;
    const programs=global.McelOnlyOfficePrograms.mount(advanced,notice,app,navigation);
    toggle.addEventListener('click',()=>{advanced.hidden=!advanced.hidden;toggle.setAttribute('aria-expanded',String(!advanced.hidden));if(!advanced.hidden)void programs.opened();});
    const name=library.querySelector('[data-mcel-node="surface-node:onlyoffice.new-workbook"] input');if(!name)throw Error('Workbook name input unavailable');
    return {host,picker,notice,name,programs};
  }
  global.McelOnlyOfficeWorkspace=Object.freeze({mount,selectionCSV});
})(window);
