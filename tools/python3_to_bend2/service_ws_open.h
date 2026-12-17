/* Bounded outbound WebSocket opening. The resolver/connector owns no arena
 * objects; only the scheduler transfers a successfully connected descriptor.
 * The original DNS name is retained for verified TLS and HTTP Host. */
#ifndef PY3_SERVICE_WS_OPEN_H
#define PY3_SERVICE_WS_OPEN_H
#include <netdb.h>
#define SO_WS_OPEN_JOBS 8u
#define SO_WS_OPEN_CANDIDATES 32u
/* DNS may outlive the caller's deadline. Keep its slot until the detached
 * worker finishes, so a stalled resolver cannot spawn unlimited workers. */
typedef struct {
    char host[254], service[6];
    long long deadline;
    unsigned long long token;
    int fd, error;
    atomic_int done;
} SOWsOpenJob;
static SOWsOpenJob *so_ws_open_jobs[SO_WS_OPEN_JOBS];
static unsigned long long so_ws_open_sequence;
static void so_ws_open_job_free(SOWsOpenJob *j){if(j->fd>=0)close(j->fd);free(j);}
static void so_ws_open_reap(long long now){
    for(unsigned i=0;i<SO_WS_OPEN_JOBS;i++){
        SOWsOpenJob *j=so_ws_open_jobs[i];
        if(j&&now>=j->deadline&&atomic_load_explicit(&j->done,memory_order_acquire)){
            so_ws_open_jobs[i]=NULL;so_ws_open_job_free(j);
        }
    }
}
static void *so_ws_open_worker(void *arg){
    SOWsOpenJob *j=arg;
    struct addrinfo hints={.ai_family=AF_INET,.ai_socktype=SOCK_STREAM,.ai_protocol=IPPROTO_TCP,.ai_flags=AI_NUMERICSERV},*addresses=NULL;
    int rc=getaddrinfo(j->host,j->service,&hints,&addresses);
    if(rc){j->error=EHOSTUNREACH;goto done;}
    unsigned count=0;
    j->error=EHOSTUNREACH;
    for(struct addrinfo *a=addresses;a&&count++<SO_WS_OPEN_CANDIDATES;a=a->ai_next){
        if(so_ws_clock()>=j->deadline)break;
        int fd=socket(a->ai_family,SOCK_STREAM|SOCK_NONBLOCK|SOCK_CLOEXEC,a->ai_protocol);
        if(fd<0){j->error=errno;continue;}
        rc=connect(fd,a->ai_addr,a->ai_addrlen);
        if(rc<0&&(errno==EINPROGRESS||errno==EINTR)){
            for(;;){
                long long left=j->deadline-so_ws_clock();if(left<=0){errno=ETIMEDOUT;rc=-1;break;}
                struct pollfd p={.fd=fd,.events=POLLOUT};rc=poll(&p,1,(int)left);
                if(rc<0&&errno==EINTR)continue;
                if(rc==0){errno=ETIMEDOUT;rc=-1;break;}
                if(rc<0)break;
                int e=0;socklen_t len=sizeof e;if(getsockopt(fd,SOL_SOCKET,SO_ERROR,&e,&len)<0)e=errno;
                if(e){errno=e;rc=-1;}else rc=0;break;
            }
        }
        if(rc==0&&so_ws_clock()<j->deadline){j->fd=fd;j->error=0;break;}
        j->error=rc==0?ETIMEDOUT:errno;close(fd);
    }
    freeaddrinfo(addresses);
 done:
    if(so_ws_clock()>=j->deadline){if(j->fd>=0){close(j->fd);j->fd=-1;}j->error=ETIMEDOUT;}
    atomic_store_explicit(&j->done,1,memory_order_release);return NULL;
}
static int so_ws_open_field(SOValue *v,const char *k,long long x){SORef r=so_num(PY3_SOBJ_INT,x);return r&&so_put_name(v,k,r);}
static long long so_ws_open_int(SOValue *v,const char *k){SOValue *n=so_get(so_named(v,k));return n?n->num:0;}
static SORef so_ws_open_fail(SOValue *state,SORef result){
    SOWire *w=so_ws_wire(so_get(so_named(state,"wire")));if(w)so_ws_close_fd(w);
    state->num=4;return result;
}
static int so_ws_open_error(SORef r){SOValue *v=so_get(r);return !v||v->kind==PY3_SOBJ_ERROR;}
static SORef so_ws_open_start(SORef *a){
    SOValue *uri=so_get(a[0]),*queue=so_get(a[3]),*compression=so_get(a[4]);long long ms,size;
    if(!so_is_text(uri)||so_text_size(uri)!=strlen(uri->text)||strlen(uri->text)>2304||!so_tcp_timeout(so_get(a[1]),&ms,0)||!ms||!so_http_integer(a[2],1,SO_WS_LIMIT,&size)||!queue||queue->kind!=PY3_SOBJ_INT||queue->num!=4||!compression||compression->kind!=PY3_SOBJ_NONE)
        return so_err("ValueError","native WebSocket opening requires bounded timeout/size, max_queue=4 and compression=None");
    const char *p=uri->text;int secure=!strncmp(p,"wss://",6);
    if(secure)p+=6;else if(!strncmp(p,"ws://",5))p+=5;else return so_err("ValueError","invalid WebSocket scheme");
    size_t hostlen=strcspn(p,":/?#");char host[254],path[2048];
    if(!hostlen||hostlen>=sizeof host)return so_err("ValueError","invalid WebSocket hostname");
    memcpy(host,p,hostlen);host[hostlen]=0;p+=hostlen;
    if(strspn(host,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")!=hostlen)return so_err("ValueError","unsupported WebSocket hostname");
    unsigned port=secure?443:80;
    if(*p==':'){
        p++;size_t n=strspn(p,"0123456789");if(!n||n>5)return so_err("ValueError","invalid WebSocket port");
        port=0;for(size_t i=0;i<n;i++)port=port*10+(unsigned)(p[i]-'0');p+=n;if(!port||port>65535)return so_err("ValueError","invalid WebSocket port");
    }
    if(!secure&&strcmp(host,"127.0.0.1")&&strcmp(host,"localhost"))return so_err("ValueError","plaintext WebSocket limited to loopback");
    if(*p&&*p!='/'&&*p!='?')return so_err("ValueError","invalid WebSocket request target");
    int k=snprintf(path,sizeof path,"%s%s",*p=='/'?"":"/",p);
    if(k<=0||(size_t)k>=sizeof path)return so_err("ValueError","WebSocket request target too long");
    for(const unsigned char *s=(const unsigned char*)path;*s;s++)if(*s<=32||*s>=127||*s=='#')return so_err("ValueError","invalid WebSocket request target");
    long long now=so_ws_clock();if(now<0)return so_err("OSError","opening clock unavailable");
    so_ws_open_reap(now);
    unsigned slot=0;while(slot<SO_WS_OPEN_JOBS&&so_ws_open_jobs[slot])slot++;
    if(slot==SO_WS_OPEN_JOBS||so_ws_open_sequence>=INT_MAX/SO_WS_OPEN_JOBS)return so_err("OSError","outbound WebSocket opening capacity exhausted");
    /* Outstanding openings and connected outbound sockets share a cap. */
    unsigned live=0;for(unsigned i=0;i<SO_WS_OPEN_JOBS;i++)if(so_ws_open_jobs[i])live++;
    for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOWire *w=so_ws_wire(so_values[i]);if(w&&w->outbound&&w->fd>=0)live++;}
    if(live>=32)return so_err("OSError","outbound TCP capacity exhausted");
    SORef ticket=so_url_obj("native.ws.open");SOValue *state=so_get(ticket);if(!state)return 0;
    unsigned long long token=(++so_ws_open_sequence)*SO_WS_OPEN_JOBS+slot;
    if(!so_url_field(ticket,"host",host)||!so_url_field(ticket,"path",path)||!so_ws_open_field(state,"port",port)||!so_ws_open_field(state,"size",size)||!so_ws_open_field(state,"secure",secure)||!so_ws_open_field(state,"deadline",now+ms)||!so_ws_open_field(state,"token",(long long)token))return 0;
    SOWsOpenJob *job=calloc(1,sizeof *job);if(!job)return 0;
    job->fd=-1;job->deadline=now+ms;job->token=token;atomic_init(&job->done,0);
    snprintf(job->host,sizeof job->host,"%s",!secure?"127.0.0.1":host);snprintf(job->service,sizeof job->service,"%u",port);
    pthread_t th;pthread_attr_t attr;if(pthread_attr_init(&attr)){free(job);return so_err("OSError","resolver worker unavailable");}
    int rc=pthread_attr_setdetachstate(&attr,PTHREAD_CREATE_DETACHED);if(!rc)rc=pthread_create(&th,&attr,so_ws_open_worker,job);pthread_attr_destroy(&attr);
    if(rc){free(job);return so_err("OSError","resolver worker unavailable");}
    so_ws_open_jobs[slot]=job;return ticket;
}
static SORef so_ws_open_poll(SOValue *state,int *pending){
    if(!so_url_tag(state,"native.ws.open")||state->num>=4)return so_err("RuntimeError","invalid WebSocket opening ticket");
    if(state->num==3)return so_named(state,"wire");
    long long deadline=so_ws_open_int(state,"deadline"),now=so_ws_clock();
    so_ws_open_reap(now);
    if(now<0||now>=deadline)return so_ws_open_fail(state,so_err("TimeoutError","WebSocket opening timed out"));
    SOValue *host=so_get(so_named(state,"host")),*path=so_get(so_named(state,"path"));
    int secure=so_ws_open_int(state,"secure")!=0;
    if(state->num==0){
        unsigned long long token=(unsigned long long)so_ws_open_int(state,"token");unsigned slot=token%SO_WS_OPEN_JOBS;
        SOWsOpenJob *j=so_ws_open_jobs[slot];if(!j||j->token!=token)return so_ws_open_fail(state,so_err("OSError","opening worker unavailable"));
        if(!atomic_load_explicit(&j->done,memory_order_acquire)){*pending=1;return 0;}
        int fd=j->fd,error=j->error;j->fd=-1;so_ws_open_jobs[slot]=NULL;so_ws_open_job_free(j);
        if(fd<0)return so_ws_open_fail(state,so_err(error==ETIMEDOUT?"TimeoutError":error==ECONNREFUSED?"ConnectionRefusedError":"OSError","WebSocket DNS or TCP connection failed"));
        SORef raw=so_ws_handle(fd,0,65536,(unsigned)so_ws_open_int(state,"port"));SOValue *v=so_get(raw);SOWire *w=so_ws_wire(v);
        if(!w)return so_ws_open_fail(state,raw);
        v->kind=PY3_SOBJ_TCP_SOCKET;w->outbound=1;so_ws_live--;w->http=so_http_new();
        if(!w->http){so_ws_close_fd(w);return so_ws_open_fail(state,so_err("OSError","TCP state allocation failed"));}
        w->http->raw_client=1;w->http->timeout_ms=deadline-now;w->deadline=deadline;
        if(!secure)snprintf(w->host,sizeof w->host,"%s",host->text);
        if(!so_put_name(state,"wire",raw)){so_ws_close_fd(w);return so_ws_open_fail(state,0);}
        if(secure){
            SORef ctx=so_tls_context(16,1);if(so_ws_open_error(ctx))return so_ws_open_fail(state,ctx);
            SORef suppress=so_num(PY3_SOBJ_BOOL,0);if(!suppress)return so_ws_open_fail(state,0);
            SORef tls=so_tls_wrap_socket(so_get(ctx),v,host,so_get(suppress));if(so_ws_open_error(tls))return so_ws_open_fail(state,tls);
            SOWire *tw=so_ws_wire(so_get(tls));tw->deadline=deadline;
            if(!so_put_name(state,"wire",tls)){so_ws_close_fd(tw);return so_ws_open_fail(state,0);}
            state->num=1;
        }else state->num=2;
    }
    if(state->num==1){
        SORef r=so_tls_wrap_poll(so_get(so_named(state,"wire")),pending);if(*pending)return 0;
        if(so_ws_open_error(r))return so_ws_open_fail(state,r);state->num=2;
    }
    if(state->num==2){
        SOValue *v=so_get(so_named(state,"wire"));SOWire *w=so_ws_wire(v);
        if(v->kind==PY3_SOBJ_TCP_SOCKET){
            long long left=deadline-so_ws_clock();if(left<=0)return so_ws_open_fail(state,so_err("TimeoutError","WebSocket opening timed out"));
            w->http->timeout_ms=left;
            SORef sec=so_num(PY3_SOBJ_BOOL,secure),size=so_named(state,"size");if(!sec)return so_ws_open_fail(state,0);
            SORef r=so_ws_client_begin(v,host,path,so_get(size),so_get(sec));if(so_ws_open_error(r))return so_ws_open_fail(state,r);
            w=so_ws_wire(so_get(r));w->deadline=deadline;w->extended=1;w->close_ms=10000;w->ping_ms=20000;w->ping_due=so_ws_clock()+w->ping_ms;
            if(!so_put_name(state,"wire",r)){so_ws_close_fd(w);return so_ws_open_fail(state,0);}v=so_get(r);
        }
        SORef r=so_ws_client_poll(v,pending);if(*pending)return 0;
        if(so_ws_open_error(r))return so_ws_open_fail(state,r);state->num=3;return r;
    }
    return so_ws_open_fail(state,so_err("RuntimeError","invalid WebSocket opening state"));
}
static SORef so_ws_open_dispatch(const char *cmd,SORef *args,size_t n,int *handled,int *pending){
    *handled=1;*pending=0;
    if(!strcmp(cmd,"ws_open_start")&&n==5)return so_ws_open_start(args);
    if(!strcmp(cmd,"ws_open_poll")&&n==1)return so_ws_open_poll(so_get(args[0]),pending);
    *handled=0;return 0;
}
#endif
