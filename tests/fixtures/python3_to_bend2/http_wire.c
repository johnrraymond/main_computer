#include <sys/socket.h>
#include "bakeoff_primitives.h"
#include "native_scalar_runtime.h"
#include "service_objects.h"
#include <assert.h>
static SORef integer(long long i){return so_num(PY3_SOBJ_INT,i);}
static SORef str(const char *s){return so_text(PY3_SOBJ_STR,s);}
static SORef call(const char *cmd,SORef *a,size_t n){for(int i=0;i<1000;i++){int handled=0,pending=0;SORef r=so_http_dispatch(cmd,a,n,&handled,&pending);assert(handled);if(r){assert(!pending);return r;}assert(pending);usleep(1000);}fprintf(stderr,"timed out %s\n",cmd);assert(0);return 0;}
static SORef one(const char *cmd,SORef a){return call(cmd,&a,1);}
static SORef two(const char *cmd,SORef a,SORef b){SORef v[]={a,b};return call(cmd,v,2);}
static SORef three(const char *cmd,SORef a,SORef b,SORef c){SORef v[]={a,b,c};return call(cmd,v,3);}
static SORef listener(int max,int headers,int peers,int headbytes,int bodybytes,int headms,int bodyms){SORef cb=so_new(PY3_SOBJ_CALLBACK);SORef a[]={str("127.0.0.1"),integer(0),cb,integer(max),integer(headers),integer(peers),integer(headbytes),integer(bodybytes),integer(headms),integer(bodyms),integer(1000)};SORef s=call("http_listen",a,11);assert(so_get(s)->kind==PY3_SOBJ_WS_SERVER);return s;}
static int connect_peer(SORef server){SOWire *w=so_ws_wire(so_get(server));int fd=socket(AF_INET,SOCK_STREAM,0);assert(fd>=0);struct sockaddr_in a={.sin_family=AF_INET,.sin_port=htons(w->port),.sin_addr={.s_addr=htonl(INADDR_LOOPBACK)}};assert(!connect(fd,(struct sockaddr*)&a,sizeof a));struct timeval t={.tv_sec=1};assert(!setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&t,sizeof t));return fd;}
static void sendall(int fd,const void *buf,size_t n){size_t sent=0;while(sent<n){ssize_t k=send(fd,(const char*)buf+sent,n-sent,MSG_NOSIGNAL);assert(k>0);sent+=k;}}
static void sendtext(int fd,const char *s){sendall(fd,s,strlen(s));}
static SORef accept_one(SORef server,int refused){int h,p;SORef r=so_ws_dispatch("ws_accept_poll",&server,1,&h,&p);assert(h);if(refused){assert(p&&!r);return 0;}assert(!p&&r&&so_get(r)->kind==PY3_SOBJ_WS_CONNECTION);return r;}
static SORef poll_request(SORef c){for(int i=0;i<100;i++){int h,p;SORef r=so_http_dispatch("http_request_poll",&c,1,&h,&p);assert(h);if(r){assert(!p);return r;}assert(p);usleep(1000);}assert(0);return 0;}
static void expect_pending(const char *cmd,SORef *a,size_t n){int h,p;assert(!so_http_dispatch(cmd,a,n,&h,&p)&&h&&p);}
static void recv_until(int fd,char *buf,size_t cap,const char *needle){size_t n=0;buf[0]=0;while(!strstr(buf,needle)){ssize_t k=recv(fd,buf+n,cap-n-1,0);if(k<=0)fprintf(stderr,"recv failed needle=%s got=%s errno=%d\n",needle,buf,errno);assert(k>0);n+=k;buf[n]=0;assert(n<cap-1);}}
static void response(SORef c,const char *data){assert(so_get(three("http_response",c,integer(200),str("")))->kind==PY3_SOBJ_NONE);char len[32];snprintf(len,sizeof len,"%zu",strlen(data));assert(so_get(three("http_response_header",c,str("Content-Length"),str(len)))->kind==PY3_SOBJ_NONE);assert(so_get(one("http_end_headers_poll",c))->kind==PY3_SOBJ_NONE);assert(so_get(two("http_write_poll",c,so_bytes_new(data,strlen(data))))->num==(long long)strlen(data));}
int main(void){
 SORef s=listener(2,1,2,1024,128,100,100);int p=connect_peer(s);SORef c=accept_one(s,0);sendtext(p,"POST /echo HTTP/1.1\r\nHost: localhost\r\nContent-Len");expect_pending("http_request_poll",&c,1);
 int refused=connect_peer(s);accept_one(s,1);char buf[1024];recv_until(refused,buf,sizeof buf,"503 Service Unavailable");close(refused);
 sendtext(p,"gth: 5\r\nX-Tag: one\r\nX-Tag: two\r\nExpect: 100-continue\r\n\r\n");SORef req=poll_request(c);SOValue *r=so_get(req);assert(r->kind==PY3_SOBJ_OBJECT&&!strcmp(so_get(so_named(r,"method"))->text,"POST")&&!strcmp(so_get(so_named(r,"path"))->text,"/echo"));SORef headers=so_named(r,"headers");assert(so_get(three("http_header_all",headers,str("x-TAG"),so_http_nil()))->count==2);assert(!strcmp(so_get(three("http_header_get",headers,str("content-length"),str("0")))->text,"5"));
 assert(so_get(one("http_continue_poll",c))->kind==PY3_SOBJ_NONE);recv_until(p,buf,sizeof buf,"100 Continue\r\n\r\n");sendtext(p,"ab");SORef readargs[]={c,integer(5)};expect_pending("http_read_poll",readargs,2);sendall(p,"c\0d",3);SORef data=two("http_read_poll",c,integer(5));assert(so_get(data)->num==5&&!memcmp(so_get(data)->text,"abc\0d",5));
 assert(so_get(three("http_response",c,integer(200),str("")))->kind==PY3_SOBJ_NONE);assert(so_get(three("http_response_header",c,str("Bad"),str("a\r\nb")))->kind==PY3_SOBJ_ERROR);assert(so_get(three("http_response_header",c,str("Content-Length"),str("5")))->kind==PY3_SOBJ_NONE);assert(so_get(one("http_end_headers_poll",c))->kind==PY3_SOBJ_NONE);assert(so_get(two("http_write_poll",c,data))->num==5);
 assert(so_get(two("http_finish",c,so_num(PY3_SOBJ_BOOL,0)))->num==1);size_t used=0;buf[0]=0;while(!strstr(buf,"\r\n\r\n")){assert(used<sizeof buf-1&&recv(p,buf+used,1,0)==1);buf[++used]=0;}assert(strstr(buf,"Content-Length: 5\r\n"));unsigned char echoed[5];assert(recv(p,echoed,5,MSG_WAITALL)==5&&!memcmp(echoed,"abc\0d",5));
 sendtext(p,"GET /next HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n");r=so_get(poll_request(c));assert(!strcmp(so_get(so_named(r,"path"))->text,"/next"));response(c,"done");assert(so_get(two("http_finish",c,so_num(PY3_SOBJ_BOOL,0)))->num==0);recv_until(p,buf,sizeof buf,"done");close(p);
 const char *bad[]={"POST / HTTP/1.1\r\nHost: localhost\r\nContent-Length: 1\r\nContent-Length: 1\r\n\r\n","POST / HTTP/1.1\r\nHost: localhost\r\nTransfer-Encoding: chunked\r\n\r\n","POST / HTTP/1.1\r\nHost: localhost\r\nContent-Length: 129\r\n\r\n"};
 for(int i=0;i<3;i++){p=connect_peer(s);c=accept_one(s,0);sendtext(p,bad[i]);assert(so_get(poll_request(c))->kind==PY3_SOBJ_ERROR);recv_until(p,buf,sizeof buf,i==2?"413":"400");close(p);}
 p=connect_peer(s);c=accept_one(s,0);char big[1200];memset(big,'a',sizeof big);sendall(p,big,sizeof big);assert(so_get(poll_request(c))->kind==PY3_SOBJ_ERROR);recv_until(p,buf,sizeof buf,"431");close(p);
 p=connect_peer(s);c=accept_one(s,0);sendtext(p,"GET / HTTP/1.1\r\n");usleep(120000);assert(so_get(poll_request(c))->kind==PY3_SOBJ_ERROR);recv_until(p,buf,sizeof buf,"408");close(p);
 p=connect_peer(s);c=accept_one(s,0);sendtext(p,"POST / HTTP/1.1\r\nHost: localhost\r\nContent-Length: 3\r\n\r\na");assert(so_get(poll_request(c))->kind==PY3_SOBJ_OBJECT);usleep(120000);assert(so_get(two("http_read_poll",c,integer(3)))->kind==PY3_SOBJ_ERROR);close(p);
 p=connect_peer(s);c=accept_one(s,0);sendtext(p,"GET /ws HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n");unsigned char frame[]={0x81,0x82,1,2,3,4,'h'^1,'i'^2};sendall(p,frame,sizeof frame);assert(so_get(poll_request(c))->kind==PY3_SOBJ_OBJECT);assert(so_get(three("http_response",c,integer(101),str("Switching Protocols")))->kind==PY3_SOBJ_NONE);
 assert(so_get(three("http_response_header",c,str("Upgrade"),str("websocket")))->kind==PY3_SOBJ_NONE);
 assert(so_get(three("http_response_header",c,str("Connection"),str("Upgrade")))->kind==PY3_SOBJ_NONE);
 assert(so_get(three("http_response_header",c,str("Sec-WebSocket-Accept"),str("wrong")))->kind==PY3_SOBJ_ERROR);
 assert(so_get(three("http_response_header",c,str("Sec-WebSocket-Accept"),str("s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")))->kind==PY3_SOBJ_NONE);
 assert(so_get(one("http_end_headers_poll",c))->kind==PY3_SOBJ_NONE);recv_until(p,buf,sizeof buf,"s3pPLMBiTxaQ9kYGzzhZRbK+xOo=");assert(so_get(one("http_ws_authenticated",c))->kind==PY3_SOBJ_NONE);data=two("http_read_poll",c,integer(sizeof frame));assert(so_get(data)->num==sizeof frame&&!memcmp(so_get(data)->text,frame,sizeof frame));unsigned char answer[]={0x81,2,'o','k'};assert(so_get(two("http_write_poll",c,so_bytes_new(answer,sizeof answer)))->num==sizeof answer);unsigned char got[4];assert(recv(p,got,sizeof got,MSG_WAITALL)==4&&!memcmp(got,answer,4));
 assert(so_get(one("http_shutdown",s))->kind==PY3_SOBJ_NONE);assert(so_ws_wire(so_get(s))->fd==-1&&so_ws_wire(so_get(c))->fd==-1);close(p);
 SORef root=so_new(PY3_SOBJ_FRAME);assert(so_collect_quiescent(root));assert(so_ws_live==0&&so_live_objects==1);puts("HTTP_WIRE_NATIVE_PASS");return 0;
}
