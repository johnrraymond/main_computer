/* Exact native linked HTTP primitive: same port after active TCP close. */
#include <sys/socket.h>
#include "bakeoff_primitives.h"
#include "native_scalar_runtime.h"
#include "service_objects.h"
#include <assert.h>
static SORef integer(long long i){return so_num(PY3_SOBJ_INT,i);}
static SORef listener(unsigned port){
    SORef cb=so_new(PY3_SOBJ_CALLBACK);
    SORef a[]={so_text(PY3_SOBJ_STR,"127.0.0.1"),integer(port),cb,cb,integer(16),integer(16),integer(16),integer(65536),integer(2097152),integer(8000),integer(15000),integer(20000)};
    int handled=0,pending=0;SORef r=so_http_dispatch("http_linked_listen",a,12,&handled,&pending);
    assert(handled&&!pending&&r);return r;
}
static void shutdown_listener(SORef s){int h=0,p=0;SORef r=so_http_dispatch("http_shutdown",&s,1,&h,&p);assert(h&&!p&&so_get(r)->kind==PY3_SOBJ_NONE);}
static int timewait(unsigned port){
    FILE *f=fopen("/proc/net/tcp","r");assert(f);char line[512];int found=0;
    while(fgets(line,sizeof line,f)){unsigned address,local,remote,rport,state;
        if(sscanf(line," %*u: %x:%x %x:%x %x",&address,&local,&remote,&rport,&state)==5&&local==port&&state==6){found=1;break;}}
    fclose(f);return found;
}
int main(void){
    SORef s=listener(0);SOWire *w=so_ws_wire(so_get(s));assert(w&&w->listener&&w->http&&w->http->linked);
    unsigned port=w->port;assert(port);
    SOValue *collision=so_get(listener(port));assert(collision&&collision->kind==PY3_SOBJ_ERROR&&!strcmp(collision->tag,"OSError"));
    int fd=socket(AF_INET,SOCK_STREAM,0);assert(fd>=0);
    struct timeval timeout={.tv_sec=2};assert(!setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof timeout));
    struct sockaddr_in a={.sin_family=AF_INET,.sin_port=htons(port),.sin_addr={.s_addr=htonl(INADDR_LOOPBACK)}};
    assert(!connect(fd,(struct sockaddr*)&a,sizeof a));
    int h=0,p=0;SORef child=so_ws_dispatch("ws_accept_poll",&s,1,&h,&p);assert(h&&!p&&child&&so_ws_wire(so_get(child)));
    shutdown_listener(s);char byte;assert(recv(fd,&byte,1,0)==0);close(fd);
    int observed=0;for(int i=0;i<100&&!observed;i++){observed=timewait(port);if(!observed)usleep(10000);}assert(observed);
    SORef again=listener(port);SOWire *new_wire=so_ws_wire(so_get(again));if(!new_wire){fprintf(stderr,"rebind refused: %s\n",so_get(again)->text);return 1;}
    assert(new_wire->port==port&&new_wire->http->linked);
    fd=socket(AF_INET,SOCK_STREAM,0);assert(fd>=0&&!connect(fd,(struct sockaddr*)&a,sizeof a));
    child=so_ws_dispatch("ws_accept_poll",&again,1,&h,&p);assert(h&&!p&&child&&so_ws_wire(so_get(child)));close(fd);
    shutdown_listener(again);puts("NATIVE_HTTP_LISTENER_RESTART_PASS");return 0;
}
