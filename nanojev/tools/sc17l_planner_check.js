'use strict';
const Q=require('./sc17l_coalition_check.js'),J=require('./sc17l_synthesis.js'),K=require('./sc17k_synthesis.js');
for(const seed of [62027163,62027164,62027165])for(const pact of [false,true]){let {s,cap,sources}=Q.make(seed,pact);let p=J.plan(s,2,'synthesis',12);console.log(JSON.stringify({seed,pact,cap,sources,state:s,plan:p}));}
