#include "bakeoff_primitives.h"
#include "native_scalar_runtime.h"
#include "service_objects.h"
#include <assert.h>
static SORef st(const char *s){return so_text(PY3_SOBJ_STR,s);}
static SORef num(long long n){return so_num(PY3_SOBJ_INT,n);}
static SORef nil(void){return so_new(PY3_SOBJ_NONE);}
static SORef yes(int v){return so_num(PY3_SOBJ_BOOL,v);}
static SORef call(const char *cmd,SORef *a,size_t n){int h=0,p=0;SORef r=so_url_dispatch(cmd,a,n,&h,&p);assert(h);if(!p)assert(r);return r;}
static SORef one(const char *cmd,SORef a){return call(cmd,&a,1);}
static SORef two(const char *cmd,SORef a,SORef b){SORef args[]={a,b};return call(cmd,args,2);}
static void kind(SORef r,enum SOKind k){assert(so_get(r)&&so_get(r)->kind==k);}
static void error(SORef r,const char *tag){kind(r,PY3_SOBJ_ERROR);assert(!strcmp(so_get(r)->tag,tag));}
static void eqtext(SORef r,const char *s){kind(r,PY3_SOBJ_STR);assert(!strcmp(so_get(r)->text,s));}
static void eqbytes(SORef r,const char *s,size_t n){kind(r,PY3_SOBJ_BYTES);assert(so_get(r)->num==(long long)n&&!memcmp(so_get(r)->text,s,n));}
static SORef client(const char *host,int port,int tls,SORef ctx){SORef a[]={st(host),num(port),num(2),yes(tls),ctx};return call("http_client_new",a,5);}
static SORef request(SORef c,const char *method,const char *path,SORef body,SORef headers){SORef a[]={c,st(method),st(path),body,headers,yes(0)};return call("http_client_request",a,6);}
static SORef complete(SORef c){for(int i=0;i<6000;i++){SORef r=one("http_client_poll",c);if(r)return r;usleep(1000);}assert(0);return 0;}
static SORef send_get(SORef c,const char *path){SORef h=so_new(PY3_SOBJ_DICT);SORef r=request(c,"GET",path,nil(),h);if(so_get(r)->kind==PY3_SOBJ_ERROR)return r;SORef done=complete(c);if(so_get(done)->kind==PY3_SOBJ_ERROR)return done;return one("http_client_response",c);}
static SORef header(SORef r,const char *k){SORef a[]={r,st(k),nil()};return call("http_client_getheader",a,3);}
static SORef tcp(const char *cmd,SORef *a,size_t n){int h=0,p=0;SORef r=so_tcp_dispatch(cmd,a,n,&h,&p);assert(h);if(!p)assert(r);return r;}
static SORef wait_tcp(const char *cmd,SORef *a,size_t n){for(int i=0;i<6000;i++){SORef r=tcp(cmd,a,n);if(r)return r;usleep(1000);}assert(0);return 0;}
static SORef wait_url(const char *cmd,SORef a){for(int i=0;i<6000;i++){SORef r=one(cmd,a);if(r)return r;usleep(1000);}assert(0);return 0;}
static SORef wrap(int port,SORef ctx,const char *host){SORef addr=so_new(PY3_SOBJ_TUPLE);assert(so_add(so_get(addr),0,st("127.0.0.1")));assert(so_add(so_get(addr),0,num(port)));SORef raw=tcp("tcp_start",(SORef[]){addr,num(2)},2);kind(raw,PY3_SOBJ_TCP_SOCKET);assert(wait_tcp("tcp_connect_poll",&raw,1)==raw);SORef tls=call("tls_wrap_socket",(SORef[]){ctx,raw,st(host),yes(1)},4);kind(tls,PY3_SOBJ_TCP_SOCKET);assert(!so_get(raw)->transport);kind(tcp("tcp_close",&raw,1),PY3_SOBJ_NONE);return wait_url("tls_wrap_poll",tls);}
static SORef raw_get(SORef tls,const char *path){char req[256];int n=snprintf(req,sizeof req,"GET %s HTTP/1.1\r\nHost: localhost\r\n\r\n",path);assert(n>0&&n<(int)sizeof req);kind(wait_tcp("tcp_sendall_poll",(SORef[]){tls,so_bytes_new(req,n)},2),PY3_SOBJ_NONE);SORef r=two("http_response_new",tls,nil());kind(r,PY3_SOBJ_OBJECT);kind(two("url_read",r,num(-1)),PY3_SOBJ_ERROR);assert(one("http_response_begin",r)==r);kind(wait_url("http_response_poll",r),PY3_SOBJ_NONE);return r;}
int main(void){
 int port=atoi(getenv("HTTP_PORT")),tlsport=atoi(getenv("TLS_PORT")),badport=atoi(getenv("BAD_TLS_PORT"));
 SORef c=client("127.0.0.1",port,0,nil());kind(c,PY3_SOBJ_OBJECT);
 error(one("http_client_response",c),"HTTPException");
 SORef headers=so_new(PY3_SOBJ_DICT);char host[80];snprintf(host,sizeof host,"127.0.0.1:%d",port);
 assert(so_put_name(so_get(headers),"Host",st(host)));assert(so_put_name(so_get(headers),"Content-Type",st("application/octet-stream")));
 assert(request(c,"POST","/echo",so_bytes_new("a\0b",3),headers)==c);
 error(request(c,"GET","/",nil(),headers),"HTTPException");kind(complete(c),PY3_SOBJ_NONE);
 SORef r=one("http_client_response",c);kind(r,PY3_SOBJ_OBJECT);assert(so_get(so_named(so_get(r),"status"))->num==201);
 SORef peer=header(r,"X-Peer");kind(peer,PY3_SOBJ_STR);eqtext(header(r,"x-tag"),"one, two");kind(header(r,"missing"),PY3_SOBJ_NONE);
 eqbytes(two("url_read",r,num(1)),"a",1);eqbytes(two("url_read",r,num(-1)),"\0b",2);
 SORef r2=send_get(c,"/error");kind(r2,PY3_SOBJ_OBJECT);assert(so_get(so_named(so_get(r2),"status"))->num==403);eqbytes(two("url_read",r2,num(-1)),"denied",6);eqtext(header(r2,"X-Peer"),so_get(peer)->text);
 SORef r3=send_get(c,"/chunk");eqbytes(two("url_read",r3,num(-1)),"abcde",5);
 kind(one("http_client_close",c),PY3_SOBJ_NONE);assert(!so_get(c)->http_easy);
 SORef valid=client("localhost",tlsport,1,nil());kind(valid,PY3_SOBJ_OBJECT);SORef tls=send_get(valid,"/ok");eqbytes(two("url_read",tls,num(-1)),"ok",2);one("http_client_close",valid);
 SORef explicit=client("localhost",tlsport,1,nil());assert(one("http_client_connect",explicit)==explicit);kind(complete(explicit),PY3_SOBJ_NONE);
 SORef sock=so_named(so_get(explicit),"sock"),der=two("http_client_peer",sock,yes(1));kind(der,PY3_SOBJ_BYTES);assert(so_get(der)->num>100);
 FILE *certfile=fopen(getenv("SSL_CERT_FILE"),"rb");assert(certfile);char pem[8192];size_t plen=fread(pem,1,sizeof pem-1,certfile);assert(feof(certfile));fclose(certfile);pem[plen]=0;
 SORef expected_pem=st(pem),expected_der=so_primitive("tls_pem_der",&expected_pem,1);kind(expected_der,PY3_SOBJ_BYTES);eqbytes(der,so_get(expected_der)->text,so_get(expected_der)->num);
 SORef e1=send_get(explicit,"/error");eqbytes(two("url_read",e1,num(-1)),"denied",6);assert(so_get(so_named(so_get(e1),"status"))->num==403);
 SORef e2=send_get(explicit,"/ok");eqtext(header(e2,"X-Peer"),so_get(header(e1,"X-Peer"))->text);
 SORef e3=send_get(explicit,"/chunk");eqbytes(two("url_read",e3,num(-1)),"abcde",5);
 SORef ch=so_new(PY3_SOBJ_DICT);assert(so_put_name(so_get(ch),"Connection",st("close")));assert(request(explicit,"POST","/echo",so_bytes_new("x\0y",3),ch)==explicit);kind(complete(explicit),PY3_SOBJ_NONE);
 SORef e4=one("http_client_response",explicit);eqbytes(two("url_read",e4,num(-1)),"x\0y",3);error(two("http_client_peer",sock,yes(1)),"OSError");error(send_get(explicit,"/ok"),"HTTPException");
 one("http_client_close",explicit);
 SORef wrong=client("127.0.0.1",tlsport,1,nil());error(send_get(wrong,"/ok"),"URLError");one("http_client_close",wrong);assert(one("http_client_connect",wrong)==wrong);error(complete(wrong),"URLError");error(send_get(wrong,"/ok"),"HTTPException");one("http_client_close",wrong);
 SORef untrusted=client("localhost",badport,1,nil());error(send_get(untrusted,"/ok"),"URLError");one("http_client_close",untrusted);
 setenv("MAIN_COMPUTER_HUB_REQUIRE_PRIVATE_HTTPS_ROUTES","1",1);error(send_get(c,"/ok"),"URLError");unsetenv("MAIN_COMPUTER_HUB_REQUIRE_PRIVATE_HTTPS_ROUTES");
 assert(so_put_name(so_get(headers),"Host",st("different.example")));error(request(c,"GET","/",nil(),headers),"ValueError");
 SORef ctx=so_tls_context(16,0);error(client("localhost",tlsport,1,ctx),"NotImplementedError");
 /* Explicit inspection mode; application authenticates the peer. */
 SORef policy_args[]={ctx,yes(0)};kind(so_primitive("attrset:check_hostname",policy_args,2),PY3_SOBJ_NONE);
 policy_args[1]=num(0);kind(so_primitive("attrset:verify_mode",policy_args,2),PY3_SOBJ_NONE);
 SORef inspect=client("localhost",tlsport,1,ctx);kind(inspect,PY3_SOBJ_OBJECT);
 error(send_get(inspect,"/ok"),"HTTPException");
 assert(one("http_client_connect",inspect)==inspect);kind(complete(inspect),PY3_SOBJ_NONE);
 error(send_get(inspect,"/ok"),"HTTPException");
 SORef inspect_sock=so_named(so_get(inspect),"sock"),observed=two("http_client_peer",inspect_sock,yes(1));
 eqbytes(observed,so_get(expected_der)->text,so_get(expected_der)->num);
 SORef pin_ok=so_primitive("eq",(SORef[]){observed,expected_der},2);assert(so_get(pin_ok)->num);
 eqbytes(two("url_read",send_get(inspect,"/ok"),num(-1)),"ok",2);
 one("http_client_close",inspect);error(send_get(inspect,"/ok"),"HTTPException");
 SORef mismatch=client("localhost",badport,1,ctx);assert(one("http_client_connect",mismatch)==mismatch);kind(complete(mismatch),PY3_SOBJ_NONE);
 SORef bad_sock=so_named(so_get(mismatch),"sock"),bad_der=two("http_client_peer",bad_sock,yes(1));kind(bad_der,PY3_SOBJ_BYTES);
 SORef pin_bad=so_primitive("eq",(SORef[]){bad_der,expected_der},2);assert(!so_get(pin_bad)->num);
 one("http_client_close",mismatch);error(send_get(mismatch,"/ok"),"HTTPException");
 SORef verified_ctx=so_tls_context(16,1);kind(verified_ctx,PY3_SOBJ_TLS_CONTEXT);
 SORef wrapped=wrap(tlsport,verified_ctx,"localhost");kind(wrapped,PY3_SOBJ_TCP_SOCKET);
 eqbytes(two("http_client_peer",wrapped,yes(1)),so_get(expected_der)->text,so_get(expected_der)->num);
 SORef raw1=raw_get(wrapped,"/error");assert(so_get(so_named(so_get(raw1),"status"))->num==403);eqbytes(two("url_read",raw1,num(-1)),"denied",6);
 SORef raw2=raw_get(wrapped,"/ok");eqtext(header(raw2,"X-Peer"),so_get(header(raw1,"X-Peer"))->text);eqbytes(two("url_read",raw2,num(-1)),"ok",2);
 SORef raw3=raw_get(wrapped,"/chunk");eqbytes(two("url_read",raw3,num(-1)),"abcde",5);kind(tcp("tcp_close",&wrapped,1),PY3_SOBJ_NONE);
 error(wrap(tlsport,verified_ctx,"127.0.0.1"),"SSLError");error(wrap(badport,verified_ctx,"localhost"),"SSLError");
 SORef pinned=wrap(tlsport,ctx,"localhost");kind(pinned,PY3_SOBJ_TCP_SOCKET);kind(tcp("tcp_sendall_poll",(SORef[]){pinned,so_bytes_new("x",1)},2),PY3_SOBJ_ERROR);
 eqbytes(two("http_client_peer",pinned,yes(1)),so_get(expected_der)->text,so_get(expected_der)->num);eqbytes(two("url_read",raw_get(pinned,"/ok"),num(-1)),"ok",2);kind(tcp("tcp_close",&pinned,1),PY3_SOBJ_NONE);
 SORef root=so_new(PY3_SOBJ_FRAME);assert(so_collect_quiescent(root));for(size_t i=0;i<SO_URL_JOBS;i++)assert(!so_url_jobs[i]);assert(!so_pending_waits);
 puts("HTTP_CLIENT_NATIVE_PASS");return 0;
}
