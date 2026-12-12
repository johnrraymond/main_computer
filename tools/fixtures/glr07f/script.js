'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
  const wallet = /^0x[0-9a-f]{40}$/;
  const ensure = (ok, message) => { if (!ok) throw new Error(message); };
  const same = (a,b) => a && b && Object.keys(a).length === Object.keys(b).length && Object.keys(b).every(k => a[k] === b[k]);
  const hex = bytes => Array.from(bytes, b => b.toString(16).padStart(2,'0')).join('');
  const encode = s => new TextEncoder().encode(s);
  async function api(path, method='GET', data, token, raw=false) {
    ensure(path.startsWith('/') && !path.startsWith('//'), 'Invalid API path');
    const headers = {Accept:raw?'*/*':'application/json'};
    if (data !== undefined) headers['Content-Type']='application/json';
    if (token) headers.Authorization='Bearer '+token;
    const res = await fetch('/api/v1'+path,{method,headers,body:data===undefined?undefined:JSON.stringify(data),redirect:'error',credentials:'omit',cache:'no-store'});
    if (!res.ok) throw new Error('Library API '+method+' '+path.split('?')[0]+' returned HTTP '+res.status);
    return raw ? res : res.json();
  }
  let catalogueVersion=0, readerVersion=0;
  async function catalogue() {
    const version=++catalogueVersion;
    $('catalogue-status').textContent='Loading catalogue…';
    try {
      const data=await api('/publications?q='+encodeURIComponent($('query').value)+'&limit=30');
      if(version!==catalogueVersion)return;
      $('catalogue').replaceChildren();
      for(const book of data.items) {
        const row=document.createElement('article'), title=document.createElement('h3'), detail=document.createElement('p'), button=document.createElement('button');
        title.textContent=book.title; detail.textContent=book.author_name+' · '+book.access_mode+' · '+book.description;
        button.textContent='Read '+book.title; button.disabled=book.access_mode!=='free';
        button.addEventListener('click',()=>read(book)); row.append(title,detail,button); $('catalogue').append(row);
      }
      $('catalogue-status').textContent=data.items.length+' publication(s)';
    } catch(e) { if(version===catalogueVersion)$('catalogue-status').textContent=e.message; }
  }
  async function read(book) {
    const version=++readerVersion;
    $('reader-title').textContent=book.title; $('reader-content').textContent=''; $('reader-status').textContent='Loading…';
    try {
      ensure(uuid.test(book.latest_edition_id),'Invalid edition ID');
      const path='/editions/'+book.latest_edition_id+'/assets';
      const assets=await api(path);const content=assets.items.find(a=>a.role==='content');
      ensure(content && content.media_type==='text/plain','Reference reader supports plain text only');
      ensure(Number.isInteger(content.byte_length) && content.byte_length>0 && content.byte_length<=8*1024*1024,'Invalid asset size');
      const response=await api(path+'/content','GET',undefined,undefined,true);
      const bytes=new Uint8Array(await response.arrayBuffer());
      ensure(bytes.length===content.byte_length && hex(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)))===content.sha256,'Asset integrity mismatch');
      if(version!==readerVersion)return;
      $('reader-content').textContent=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
      $('reader-status').textContent='Verified content';
    } catch(e) { if(version===readerVersion)$('reader-status').textContent=e.message; }
  }
  function expectedScope() {
    const deployment_id=$('deployment').value.trim(),network_scope=$('scope').value.trim();
    ensure(uuid.test(deployment_id) && /^ws-(local|remote)-[0-9a-f]{32}$/.test(network_scope),'Enter the verified deployment identity and scope');
    ensure(window.isSecureContext && (location.protocol==='https:' || (location.protocol==='http:' && ['localhost','127.0.0.1','[::1]'].includes(location.hostname))),'Authoring requires HTTPS or loopback');
    return {runtime_id:'great-library',deployment_id,network_scope};
  }
  async function sign(provider,address,message) {
    const accounts=await provider.request({method:'eth_accounts'});
    ensure(accounts[0]?.toLowerCase()===address,'Wallet account changed');
    const signature=await provider.request({method:'personal_sign',params:['0x'+hex(encode(message)),address]});
    ensure(typeof signature==='string' && /^0x[0-9a-fA-F]{130}$/.test(signature),'Invalid signature');
    return signature;
  }
  async function publish(event) {
    event.preventDefault(); if($('publish').disabled)return;
    $('publish').disabled=true; let token, result;
    try {
      const scope=expectedScope();
      ensure(same(await api('/auth/scope'),scope),'Runtime identity mismatch');
      const provider=window.ethereum; ensure(provider && typeof provider.request==='function','No compatible injected wallet');
      const author=$('author').value.trim(), title=$('title').value.trim(),description=$('description').value.trim(),collection=$('collection').value.trim();
      const bytes=encode($('content').value);ensure(author && title && bytes.length>0 && bytes.length<=1024*1024,'Author, title and 1 MiB or less of text required');
      const digest=hex(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)));
      let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
      const asset={role:'content',media_type:'text/plain',sha256:digest,data_base64:btoa(binary)};
      $('author-status').textContent='Requesting wallet authorization…';
      const accounts=await provider.request({method:'eth_requestAccounts'}); const address=accounts[0]?.toLowerCase();ensure(wallet.test(address),'Invalid wallet address');
      const challenge=await api('/auth/challenge','POST',{wallet_address:address});const m=JSON.parse(challenge.message);
      // Expiration is issued and enforced by the server, not the browser clock.
      ensure(uuid.test(challenge.challenge_id) && /^[0-9a-f]{64}$/.test(m.nonce) && Number.isSafeInteger(m.expires_at) && m.expires_at>0 && same(m,{schema:'mcwp.great-library.auth.v1',purpose:'authenticate-great-library',...scope,wallet_address:address,challenge_id:challenge.challenge_id,nonce:m.nonce,expires_at:challenge.expires_at}),'Authentication challenge mismatch');
      const auth=await api('/auth/verify','POST',{challenge_id:challenge.challenge_id,signature:await sign(provider,address,challenge.message)});
      ensure(typeof auth.access_token==='string' && auth.wallet_address===address && auth.token_type==='Bearer','Session identity mismatch'); token=auth.access_token;
      ensure(same(await api('/auth/scope'),scope),'Runtime identity changed');
      const pid=crypto.randomUUID(),eid=crypto.randomUUID();
      await api('/authors/me','PUT',{display_name:author},token);
      await api('/publications','POST',{publication_id:pid,title,description,collection},token);
      const draft=await api('/publications/'+pid+'/editions','POST',{edition_id:eid,access_mode:'free',assets:[asset]},token);
      const manifest=JSON.parse(draft.message);const {assets,...fields}=manifest;
      ensure(draft.edition_id===eid && draft.edition_number===1 && draft.access_mode==='free' && draft.published_at===null && same(fields,{schema:'mcwp.great-library.edition.v1',purpose:'publish-great-library-edition',...scope,wallet_address:address,publication_id:pid,edition_id:eid,edition_number:1,title,description,collection,access_mode:'free'}) && Array.isArray(assets) && assets.length===1 && same(assets[0],{role:'content',media_type:'text/plain',sha256:digest,byte_length:bytes.length}),'Publication manifest mismatch');
      ensure(same(await api('/auth/scope'),scope),'Runtime identity changed');
      $('author-status').textContent='Review and sign the publication manifest…';
      const signed=await api('/editions/'+eid+'/publish','POST',{signature:await sign(provider,address,draft.message)},token);
      ensure(signed.edition_id===eid && signed.published_at && signed.message===draft.message,'Publication receipt mismatch');
      result='Published '+title; $('query').value=''; await catalogue();
    } catch(e) { result='Publication not confirmed: '+e.message; }
    finally {
      if(token) { try{ensure((await api('/auth/logout','POST',undefined,token)).revoked===true,'Session revocation not confirmed');}catch(e){result+='; session revocation not confirmed';} }
      $('author-status').textContent=result; $('publish').disabled=false;
    }
  }
  $('search-form').addEventListener('submit',e=>{e.preventDefault();catalogue();});
  $('author-form').addEventListener('submit',publish);
  catalogue();
})();
