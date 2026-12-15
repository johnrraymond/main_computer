'use strict';
// Resident transport only: delegate to the exact historical native authorities.
const readline=require('node:readline');
const game=require('./sc14b_network_trade.js');
const security=require('./space_captain_security.js');
const synthesis=require('./sc17l_synthesis.js');
const origins=require('./sc29a_origins.js');
function dispatch(r){
  if((r.op==='start'&&r.scenario==='origins')||r.state?.origins) return origins.dispatch(r);
  if(r.op==='start'||r.op==='opponent'||r.op==='view'||r.op==='synthesis') {
    if(r.op==='synthesis')return synthesis.dispatch({...r,op:'plan',mode:'synthesis',bound:12});
    return synthesis.dispatch(r);
  }
  if(r.op==='forecast')return security.run({...r,op:'plan',variant:'current'});
  return game.run({...r,variant:'current'});
}
const rl=readline.createInterface({input:process.stdin,crlfDelay:Infinity});
rl.on('line',line=>{try{console.log(JSON.stringify({ok:true,result:dispatch(JSON.parse(line))}));}catch(e){console.log(JSON.stringify({ok:false,error:e.stack}));}});
