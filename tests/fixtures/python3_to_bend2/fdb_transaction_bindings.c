#include <sys/socket.h>
#include "bakeoff_primitives.h"
#include "native_scalar_runtime.h"
#include "service_objects.h"
#include <assert.h>
static int options,commits,retries,destroyed,error,ready;
static int option(void *p,int code,const uint8_t *v,int n){assert(p==(void*)1&&n==8);if(code==500){assert(v[0]==0x20&&v[1]==0x4e);options|=1;}else{assert(code==501&&v[0]==30);options|=2;}return 0;}
static void *commit(void *p){assert(p==(void*)1&&options==3);commits++;error=commits==1?1020:0;ready=0;return (void*)2;}
static void *retry(void *p,int code){assert(p==(void*)1&&code==1020);retries++;error=0;ready=0;return (void*)2;}
static int is_ready(void *p){assert(p==(void*)2);return ready++;}
static int future_error(void *p){assert(p==(void*)2);return error;}
static void destroy(void *p){assert(p==(void*)2);destroyed++;}
static SORef call(const char *cmd,SORef *args,size_t n){int handled=0,pending=0;SORef r=so_fdb_dispatch(cmd,args,n,&handled,&pending);assert(handled&&r&&!pending);return r;}
static SORef poll(SORef f){int handled=0,pending=0;assert(!so_fdb_dispatch("fdb_future_poll",&f,1,&handled,&pending)&&handled&&pending);return call("fdb_future_poll",&f,1);}
int main(void){
 so_fdb.option=option;so_fdb.commit=commit;so_fdb.on_error=retry;so_fdb.ready=is_ready;so_fdb.future_error=future_error;so_fdb.future_destroy=destroy;
 SORef module=call("fdb_module",NULL,0);assert(call("fdb_module",NULL,0)==module);assert(so_get(call("fdb_require_module",&module,1))->kind==PY3_SOBJ_NONE);
 SORef invalid=so_new(PY3_SOBJ_NONE);assert(so_get(call("fdb_require_module",&invalid,1))->kind==PY3_SOBJ_ERROR);
 SORef tuple=call("attr:tuple",&module,1);assert(so_get(tuple)->kind==PY3_SOBJ_FDB_TUPLE_MODULE);
 SORef tr=so_fdb_resource(PY3_SOBJ_FDB_TRANSACTION,(void*)1,0,0);assert(call("attr:options",&tr,1)==tr);
 SORef timeout=call("attr:set_timeout",&tr,1),limit=call("attr:set_retry_limit",&tr,1);assert(so_get(call("callable",&timeout,1))->num==1);
 SORef a[]={timeout,so_num(PY3_SOBJ_INT,20000)};assert(so_get(call("fdb_bound_call",a,2))->kind==PY3_SOBJ_NONE);a[0]=limit;a[1]=so_num(PY3_SOBJ_INT,30);call("fdb_bound_call",a,2);
 SORef f=call("fdb_commit",&tr,1),e=poll(f);assert(so_get(call("is_fdb_error",&e,1))->num==1&&so_get(call("fdb_error_code",&e,1))->num==1020);
 SORef app=so_err("ValueError","not an FDB error");assert(so_get(call("is_fdb_error",&app,1))->num==0);
 a[0]=tr;a[1]=call("fdb_error_code",&e,1);assert(so_get(poll(call("fdb_on_error",a,2)))->kind==PY3_SOBJ_NONE);
 assert(so_get(poll(call("fdb_commit",&tr,1)))->kind==PY3_SOBJ_NONE);assert(options==3&&commits==2&&retries==1&&destroyed==3);
 SORef root=so_new(PY3_SOBJ_FRAME),t1=so_new_task_context(root),t2=so_new_task_context(root),local=so_new(PY3_SOBJ_TASK_LOCAL),one=so_num(PY3_SOBJ_INT,1),two=so_num(PY3_SOBJ_INT,2);
 SORef b[]={t1,local,one};assert(so_task_local_attr("attrset:transaction",b,3));b[0]=t2;b[2]=two;assert(so_task_local_attr("attrset:transaction",b,3));assert(so_task_local_attr("attr:transaction",b,2)==two);b[0]=t1;assert(so_task_local_attr("attr:transaction",b,2)==one);
 SORef inner=so_new(PY3_SOBJ_FRAME);so_get(inner)->num=t1;b[0]=inner;assert(so_task_local_attr("attr:transaction",b,2)==one);b[0]=root;assert(so_get(so_task_local_attr("attr:transaction",b,2))->kind==PY3_SOBJ_ERROR);
 /* Keep task-local values while tracing only task frames and local token. */
 so_get(tr)->fdb_handle=NULL;SORef roots[]={t1,t2,local,inner};assert(so_collect_roots_quiescent(roots,4));b[0]=t1;assert(so_task_local_attr("attr:transaction",b,2)==one);b[0]=t2;assert(so_task_local_attr("attr:transaction",b,2)==two);
 return 0;
}
