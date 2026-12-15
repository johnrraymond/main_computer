/* Exercise the existing native URL ABI on isolated loopback peers. */
#include "bakeoff_primitives.h"
#include "native_scalar_runtime.h"
#include "service_objects.h"
#include <assert.h>

static SORef text(const char *s){return so_text(PY3_SOBJ_STR,s);}
static SORef call(const char *cmd,SORef *args,size_t n){
    int handled,pending;SORef r=so_url_dispatch(cmd,args,n,&handled,&pending);
    assert(handled);assert(pending||r);return r;
}
int main(int argc,char **argv){
    assert(argc==2);const int statuses[]={301,302,303,307,308};
    for(size_t i=0;i<sizeof(statuses)/sizeof(statuses[0]);i++){
        char url[256];assert(snprintf(url,sizeof url,"%s/api/v1/%d",argv[1],statuses[i])>0);
        SORef headers=so_new(PY3_SOBJ_DICT);
        assert(so_put_name(so_get(headers),"Authorization",text("Bearer SID02D-lab-token")));
        SORef args[]={text(url),so_bytes_new("{}",2),headers,text("POST")};
        SORef request=call("url_request",args,4);
        SORef start[]={request,so_num(PY3_SOBJ_INT,3)};
        SORef ticket=call("url_start",start,2),err=0;
        assert(so_get(ticket)->kind==PY3_SOBJ_INT);
        for(int j=0;j<5000&&!err;j++){err=call("url_poll",&ticket,1);if(!err)usleep(1000);}
        SOValue *e=so_get(err);assert(e&&e->kind==PY3_SOBJ_ERROR&&!strcmp(e->tag,"HTTPError"));
        SORef exc=so_primitive("catch",&err,1);
        SORef code=call("attr:code",&exc,1);assert(so_get(code)->num==statuses[i]);
        SORef header=call("attr:headers",&exc,1);
        SORef get[]={header,text("Location"),so_new(PY3_SOBJ_NONE)};
        SORef location=call("get",get,3);assert(so_is_text(so_get(location)));
        call("url_close",&exc,1);
    }
    for(size_t i=0;i<SO_URL_JOBS;i++)assert(!so_url_jobs[i]);
    puts("SID02D_REDIRECT_WIRE_PASS");return 0;
}
