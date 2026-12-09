#include <sys/socket.h>
#include "bakeoff_primitives.h"
#include "native_scalar_runtime.h"
#include "service_objects.h"
#include <assert.h>
static int page, calls, destroyed, scenario, limits[8];
static int mock_ready(void *f){return 1;}
static int mock_error(void *f){return scenario==2 && page==2 ? 1020 : 0;}
static void mock_destroy(void *f){assert(f==(void*)2);destroyed++;}
static int mock_kv(void *f,const SOFdbKV **kv,int *count,int *more){
 static const SOFdbKV first[]={{(const uint8_t*)"a",1,(const uint8_t*)"1",1},{(const uint8_t*)"b\0",2,(const uint8_t*)"2",1}};
 static const SOFdbKV second[]={{(const uint8_t*)"c",1,(const uint8_t*)"3",1}};
 assert(f==(void*)2);
 if(scenario==3){*count=0;*more=1;*kv=NULL;return 0;}
 if(page==1){*kv=first;*count=2;*more=1;}else{*kv=second;*count=1;*more=scenario==1;}
 return 0;
}
static void *mock_range(void *tr,const uint8_t *begin,int bn,int equal,int bo,const uint8_t *end,int en,int ee,int eo,int limit,int bytes,int mode,int iteration,int snapshot,int reverse){
 assert(tr==(void*)1 && bo==1 && en==1 && end[0]=='z' && ee==0 && eo==1 && bytes==0 && mode==-1 && !snapshot && !reverse);
 assert(iteration==page+1); if(page==0){assert(bn==1 && begin[0]=='a' && equal==0);}else{assert(bn==2 && begin[0]=='b' && begin[1]==0 && equal==1);}
 limits[calls++]=limit;page++;return (void*)2;
}
static SORef start(int limit){
 SORef tr=so_new(PY3_SOBJ_FDB_TRANSACTION);so_get(tr)->fdb_handle=(void*)1;so_get(tr)->fdb_options=3;
 SORef args[]={tr,so_bytes_new("a",1),so_bytes_new("z",1),so_num(PY3_SOBJ_INT,limit)};int handled=0,pending=0;
 SORef r=so_fdb_dispatch("fdb_range",args,4,&handled,&pending);assert(handled && !pending && so_get(r)->kind==PY3_SOBJ_FDB_FUTURE);return r;
}
static SORef poll(SORef f,int *pending){int handled=0;SORef r=so_fdb_dispatch("fdb_future_poll",&f,1,&handled,pending);assert(handled);return r;}
int main(void){
 so_fdb.ready=mock_ready;so_fdb.future_error=mock_error;so_fdb.kv=mock_kv;so_fdb.future_destroy=mock_destroy;so_fdb.range=mock_range;
 int pending;SORef f=start(3);assert(!poll(f,&pending)&&pending);SORef r=poll(f,&pending);assert(r&&!pending && so_get(r)->kind==PY3_SOBJ_LIST && so_get(r)->count==3);assert(poll(f,&pending)==r);assert(calls==2&&destroyed==2&&limits[0]==3&&limits[1]==1);
 page=calls=destroyed=0;f=start(0);assert(!poll(f,&pending)&&pending);r=poll(f,&pending);assert(r&&!pending&&so_get(r)->count==3&&limits[0]==0&&limits[1]==0);
 page=calls=destroyed=0;scenario=1;f=start(3);assert(!poll(f,&pending)&&pending);r=poll(f,&pending);assert(r&&!pending&&so_get(r)->count==3&&calls==2);
 page=calls=destroyed=0;scenario=2;f=start(3);assert(!poll(f,&pending)&&pending);r=poll(f,&pending);assert(r&&!pending&&so_get(r)->kind==PY3_SOBJ_ERROR&&so_get(r)->num==1020);assert(poll(f,&pending)==r);
 page=calls=destroyed=0;scenario=3;f=start(3);r=poll(f,&pending);assert(r&&!pending&&so_get(r)->kind==PY3_SOBJ_ERROR&&calls==1);
 return 0;
}
