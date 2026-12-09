const A=require('@automerge/automerge'); const fs=require('fs'); const assert=require('assert');
const [mode,nonce]=process.argv.slice(1); const read=n=>A.load(fs.readFileSync('/data/'+n)); const save=(n,d)=>fs.writeFileSync('/data/'+n,A.save(d));
const check=d=>{assert.equal(d.nonce,nonce); assert.equal(d.left,42); assert.equal(d.right,17); assert.deepEqual([...d.items].sort(),['a','b']);};
if(mode==='seed'){
 save('base',A.from({nonce,left:0,right:0,items:[]}));
}else if(mode==='left'){
 const a=A.change(read('base'),d=>{d.left=42;d.items.push('a');}); assert.equal(a.right,0);save('a',a);
}else if(mode==='right'){
 const b=A.change(read('base'),d=>{d.right=17;d.items.push('b');}); assert.equal(b.left,0);save('b',b);
}else if(mode==='ab'||mode==='ba'){
 const d=A.merge(read(mode[0]),read(mode[1]));check(d);save(mode,d);
 if(mode==='ba'){assert.deepEqual(A.toJS(d),A.toJS(read('ab')));assert.deepEqual(A.getHeads(d).sort(),A.getHeads(read('ab')).sort());}
}else if(mode==='duplicate'){
 const d=read('ab'); const changes=A.getAllChanges(read('a')); const [merged]=A.applyChanges(d,changes);check(merged);
 assert.deepEqual(A.getHeads(d).sort(),A.getHeads(merged).sort()); save('final',merged);check(read('final'));
}else throw Error('mode');
console.log('BC01D_PASS');
