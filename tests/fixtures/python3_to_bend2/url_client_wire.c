#include "bakeoff_primitives.h"
#include "native_scalar_runtime.h"
#include "service_objects.h"
#include <assert.h>
static SORef st(const char *s){assert(s);return so_text(PY3_SOBJ_STR,s);}
static SORef num(long long x){return so_num(PY3_SOBJ_INT,x);}
static SORef call(const char *cmd,SORef *a,size_t n){int h,p;SORef r=so_url_dispatch(cmd,a,n,&h,&p);assert(h);if(!p)assert(r);return r;}
static SORef one(const char *cmd,SORef a){return call(cmd,&a,1);}
static SORef two(const char *cmd,SORef a,SORef b){SORef args[]={a,b};return call(cmd,args,2);}
static SORef url(const char *env,const char *path){char out[256];assert(snprintf(out,sizeof out,"%s%s",getenv(env),path)>0);return st(out);}
static SORef open_url(SORef request,double timeout){SORef ticket=two("url_start",request,so_real_new(PY3_SOBJ_FLOAT,timeout,0));if(so_get(ticket)->kind==PY3_SOBJ_ERROR)return ticket;for(int i=0;i<5000;i++){SORef r=one("url_poll",ticket);if(r)return r;usleep(1000);}assert(0);return 0;}
static void eqtext(SORef r,const char *s){assert(so_get(r)&&so_get(r)->kind==PY3_SOBJ_STR&&!strcmp(so_get(r)->text,s));}
static void eqbytes(SORef r,const char *s,size_t n){SOValue *v=so_get(r);if(!(v&&v->kind==PY3_SOBJ_BYTES&&v->num==(long long)n&&!memcmp(v->text,s,n)))fprintf(stderr,"expected bytes len=%zu actual kind=%d len=%lld text=%s\n",n,v?(int)v->kind:-1,v?v->num:-1,v&&v->text?v->text:"");assert(v&&v->kind==PY3_SOBJ_BYTES&&v->num==(long long)n&&!memcmp(v->text,s,n));}
static void err(SORef r,const char *tag){SOValue *v=so_get(r);assert(v&&v->kind==PY3_SOBJ_ERROR&&!strcmp(v->tag,tag));}
int main(void){
 SORef parts=one("url_parse",st("https://Example.COM:444/a;b?x=1#f"));SOValue *p=so_get(parts);eqtext(so_named(p,"hostname"),"example.com");assert(so_get(so_named(p,"port"))->num==444);eqtext(so_named(p,"params"),"b");eqtext(so_named(p,"path"),"/a");
 SORef q=two("url_query",st("x=a+b&x=%2F&empty"),so_num(PY3_SOBJ_BOOL,0));SOValue *l=so_get(so_named(so_get(q),"x"));assert(l&&l->count==2);eqtext(l->items[0].v,"a b");eqtext(l->items[1].v,"/");
 eqtext(two("url_quote_plus",st("a b/+"),st("")),"a+b%2F%2B");
 SORef headers=so_new(PY3_SOBJ_DICT);assert(so_put_name(so_get(headers),"X-B03",st("yes")));assert(so_put_name(so_get(headers),"Content-Type",st("application/octet-stream")));SORef a[]={url("B03_HTTP_BASE","/echo"),so_bytes_new("a\0bc",4),headers,st("POST")};SORef request=call("url_request",a,4);
 SORef resp=open_url(request,3);assert(so_url_response_value(so_get(resp)));assert(so_get(so_named(so_get(resp),"status"))->num==200);eqbytes(two("url_read",resp,num(2)),"a\0",2);eqbytes(two("url_read",resp,num(-1)),"bc",2);eqbytes(two("url_read",resp,num(-1)),"",0);one("url_close",resp);
 SORef e=open_url(url("B03_HTTP_BASE","/error"),3);err(e,"HTTPError");SORef ex=so_primitive("catch",&e,1);assert(so_get(one("attr:code",ex))->num==403);eqbytes(two("url_read",ex,num(-1)),"denied",6);
 SORef tls=open_url(url("B03_TLS_BASE","/ok"),3);if(so_get(tls)->kind==PY3_SOBJ_ERROR)fprintf(stderr,"TLS failed %s\n",so_get(tls)->text);eqbytes(two("url_read",tls,num(-1)),"tls-ok",6);
 err(open_url(url("B03_TLS_WRONG_HOST","/ok"),3),"URLError");err(open_url(url("B03_TLS_UNTRUSTED","/ok"),3),"URLError");err(open_url(url("B03_HTTP_BASE","/slow"),.1),"URLError");
 setenv("MAIN_COMPUTER_HUB_REQUIRE_PRIVATE_HTTPS_ROUTES","1",1);err(open_url(url("B03_HTTP_BASE","/ok"),3),"URLError");unsetenv("MAIN_COMPUTER_HUB_REQUIRE_PRIVATE_HTTPS_ROUTES");setenv("MAIN_COMPUTER_HUB_PRIVATE_HTTPS_ROUTES","{\"localhost\":\"10.0.0.2\"}",1);err(open_url(url("B03_TLS_BASE","/ok"),3),"URLError");unsetenv("MAIN_COMPUTER_HUB_PRIVATE_HTTPS_ROUTES");
 SORef root=so_new(PY3_SOBJ_FRAME);assert(so_collect_quiescent(root));for(size_t i=0;i<SO_URL_JOBS;i++)assert(!so_url_jobs[i]);puts("B03_OUTBOUND_URL_PASS");return 0;
}
