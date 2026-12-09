function init(ctx, logger, nk, params) { return {state:{allowed:params.allowed.split(','),value:0},tickRate:5,label:'bcfixture'}; }
function joinAttempt(ctx,logger,nk,dispatcher,tick,state,presence,metadata) { return {state:state,accept:state.allowed.indexOf(presence.userId)>=0,rejectMessage:'fixture unauthorized'}; }
function join(ctx,logger,nk,dispatcher,tick,state,presences) { dispatcher.broadcastMessage(1,JSON.stringify({value:state.value}),presences); return {state:state}; }
function leave(ctx,logger,nk,dispatcher,tick,state,presences) { return {state:state}; }
function loop(ctx,logger,nk,dispatcher,tick,state,messages) { for(var i=0;i<messages.length;i++){var m=messages[i]; if(m.opCode===1){state.value+=1;} else if(m.opCode===2){ /* prohibited client operation */ } } if(messages.length){dispatcher.broadcastMessage(1,JSON.stringify({value:state.value}));} return {state:state}; }
function terminate(ctx,logger,nk,dispatcher,tick,state,graceSeconds){return {state:state};}
function signal(ctx,logger,nk,dispatcher,tick,state,data){return {state:state,data:JSON.stringify({value:state.value})};}
function create(ctx,logger,nk,payload){var p=JSON.parse(payload);return JSON.stringify({matchId:nk.matchCreate('bcfixture',{allowed:ctx.userId+','+p.other})});}
function InitModule(ctx, logger, nk, initializer){initializer.registerMatch('bcfixture',{matchInit:init,matchJoinAttempt:joinAttempt,matchJoin:join,matchLeave:leave,matchLoop:loop,matchTerminate:terminate,matchSignal:signal}); initializer.registerRpc('bcfixture_create',create);}
