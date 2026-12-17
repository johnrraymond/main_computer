'use strict';
const readline=require('node:readline');
const {dispatch}=require('./sc29j7_encounter.js');
const rl=readline.createInterface({input:process.stdin,crlfDelay:Infinity});
rl.on('line',line=>{try{console.log(JSON.stringify({ok:true,result:dispatch(JSON.parse(line))}));}catch(e){console.log(JSON.stringify({ok:false,error:e.stack}));}});
