const Y=require('yjs'), fs=require('fs'), assert=require('assert');
const [mode,nonce]=process.argv.slice(1);
if(mode==='write') {
 const a=new Y.Doc(), b=new Y.Doc(); a.getMap('m').set('initial',nonce); Y.applyUpdate(b,Y.encodeStateAsUpdate(a));
 a.getMap('m').set('a',6); b.getMap('m').set('b',7);
 fs.writeFileSync('/data/a',Y.encodeStateAsUpdate(a)); fs.writeFileSync('/data/b',Y.encodeStateAsUpdate(b));
} else {
 const d=new Y.Doc(); for(const name of mode) Y.applyUpdate(d,fs.readFileSync('/data/'+name));
 const m=d.getMap('m'); assert.strictEqual(m.get('initial'),nonce); assert.strictEqual(m.get('a'),6); assert.strictEqual(m.get('b'),7);
 // Replaying a duplicate must not alter the merged state.
 const before=Y.encodeStateVector(d); Y.applyUpdate(d,fs.readFileSync('/data/a')); assert.deepStrictEqual(Y.encodeStateVector(d),before);
}
console.log('BC01D_PASS');
