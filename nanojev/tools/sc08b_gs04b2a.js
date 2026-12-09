/* Exact GS04B authored prefix, with observable-history frame endpoints for AB4. */
'use strict';
const B=require('./sc08b_gs04b.js');
function prefix(state,actor){
  const final=B.dispatch({op:'prefix',state,actor});
  const ids=final.acted;const frames=[];
  for(let j=0;j<ids.length;j++){
    const id=ids[j];if(Math.floor(id/6)!==Math.floor(actor/6))continue;
    const before=B.dispatch({op:'prefix',state,actor:id});
    const after=j+1<ids.length?B.dispatch({op:'prefix',state,actor:ids[j+1]}):final;
    frames.push({actor:id,before,after});
  }
  return {state:final,frames};
}
if(require.main===module){try{const r=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(prefix(r.state,r.actor)));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={prefix};
