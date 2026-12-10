'use strict';
const N=require('./sc14b_network_trade.js'),M=require('./sc13a_expanded_game.js'),crypto=require('crypto');
const hash=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
function run(r){if(r.op==='flow'){M.validate(r.state);return {stateHash:hash(r.state),flow:N.flow(r.state,r.polity,r.variant)};}const out=N.run(r);if(out.state)out.afterHash=hash(out.state);return out;}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(require('fs').readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={run};
