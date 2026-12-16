/* HTTP/1.x mode over the existing nonblocking service socket transport.
 * This is a bounded wire ABI, not a replacement for application HTTP policy.
 * All operations run under the arena guard; pending operations yield in Bend.
 */
#ifndef PY3_SERVICE_HTTP_H
#define PY3_SERVICE_HTTP_H
#include <poll.h>
#define SO_HTTP_HEADER_MAX 65536u
#define SO_HTTP_BODY_MAX (2u*1024u*1024u)
#define SO_HTTP_CONN_MAX 320u
#define SO_HTTP_FIELDS_MAX 100u
struct SOHTTP {
    SORef owner;
    unsigned max_connections,max_headers,max_peer,header_limit,body_limit;
    unsigned websocket,authenticated;
    long long header_ms,body_ms,idle_ms,timeout_ms,body_due,read_due,write_due,auth_due;
    unsigned phase, linked, peer_port; /* 0 waiting headers, 1 active, 2 upgraded */
    char peer[INET_ADDRSTRLEN];
    size_t remaining, response_length, response_sent, out_count,out_cap,out_off;
    unsigned char *out;
    int read_active,write_active;
    int deferred_admission,raw_read_active,raw_send_active,raw_client,connect_pending;
    int raw_server,raw_stopping,raw_serving,raw_served;
    long long raw_read_due,raw_send_due;
    size_t raw_send_off;
    SORef raw_send_ref;
    unsigned status,upgrade_header,upgrade_connection,upgrade_accept;
    int close,request10,response_started,response_ended,response_close,has_length,body_allowed,expect,interim_sent;
};
static inline void so_http_free(SOHTTP *h){if(h){free(h->out);so_bytes-=h->out_cap+sizeof(*h);free(h);}}
static inline SOHTTP *so_http_new(void){if(sizeof(SOHTTP)>SO_MAX_HEAP_BYTES-so_bytes)return NULL;SOHTTP *h=calloc(1,sizeof *h);if(h)so_bytes+=sizeof *h;return h;}
static inline int so_http_integer(SORef r,long long lo,long long hi,long long *out){SOValue *v=so_get(r);if(!v||v->kind!=PY3_SOBJ_INT||v->num<lo||v->num>hi)return 0;*out=v->num;return 1;}
static inline SORef so_http_nil(void){return so_new(PY3_SOBJ_NONE);}
static inline const char *so_http_reason(unsigned code){switch(code){case 100:return "Continue";case 101:return "Switching Protocols";case 200:return "OK";case 201:return "Created";case 202:return "Accepted";case 204:return "No Content";case 400:return "Bad Request";case 401:return "Unauthorized";case 403:return "Forbidden";case 404:return "Not Found";case 405:return "Method Not Allowed";case 408:return "Request Timeout";case 409:return "Conflict";case 413:return "Request Entity Too Large";case 426:return "Upgrade Required";case 429:return "Too Many Requests";case 431:return "Request Header Fields Too Large";case 500:return "Internal Server Error";case 501:return "Not Implemented";case 502:return "Bad Gateway";case 503:return "Service Unavailable";default:return "";}}
static inline int so_http_token_char(unsigned char c){return isalnum(c)||strchr("!#$%&'*+-.^_`|~",c)!=NULL;}
static inline int so_http_decimal(const char *s,size_t cap,size_t *n){if(!*s)return 0;size_t k=0;for(;*s;s++){unsigned d=(unsigned)(*s-'0');if(d>9||k>cap/10||(k==cap/10&&d>cap%10))return 0;k=k*10+d;}*n=k;return 1;}
static inline int so_http_append(SOHTTP *h,const void *p,size_t n){if(n>SO_HTTP_HEADER_MAX-h->out_count||!so_ws_grow(&h->out,&h->out_cap,h->out_count+n,SO_HTTP_HEADER_MAX))return 0;memcpy(h->out+h->out_count,p,n);h->out_count+=n;return 1;}
static inline int so_http_send(SOWire *w,const void *data,size_t n,size_t *off){if(w->fd<0|| (w->tls&&!w->tls_handshake))return -1;if(*off==n)return 1;ssize_t k=w->tls?so_tls_socket_io(w->tls,2,(unsigned char *)data+*off,n-*off):send(w->fd,(const unsigned char *)data+*off,n-*off,MSG_DONTWAIT|MSG_NOSIGNAL);if(k<0&&(errno==EAGAIN||errno==EWOULDBLOCK||errno==EINTR))return 0;if(k<=0)return -1;*off+=(size_t)k;return *off==n;}
static inline void so_http_reject(SOWire *w,unsigned status){char buf[180];int n=snprintf(buf,sizeof buf,"HTTP/1.1 %u %s\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",status,so_http_reason(status));if(w->fd>=0&&n>0&&(size_t)n<sizeof buf){size_t off=0;(void)so_http_send(w,buf,(size_t)n,&off);shutdown(w->fd,SHUT_WR);}so_ws_close_fd(w);}
static inline void so_http_counts(SORef owner,const char *peer,unsigned *total,unsigned *headers,unsigned *peers){*total=*headers=*peers=0;for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOValue *v=so_values[i];SOWire *w=so_ws_wire(v);if(!w||w->listener||w->fd<0||!w->http||w->http->owner!=owner)continue;(*total)++;if(!w->http->phase&&!w->http->raw_server)(*headers)++;if(peer&&!strcmp(peer,w->http->peer))(*peers)++;}}
static inline SORef so_http_listen(SORef *a,size_t n,int reuse_address){
    /* host,port,callback,connection cap,header cap,peer cap,header bytes,
       body bytes,header ms,body ms,idle ms. Limits can only tighten. */
    long long v[8];const long long hi[]={320,32,320,65536,2097152,8000,15000,20000};
    if(n!=11)return so_err("TypeError","invalid HTTP listener signature");
    for(size_t i=0;i<8;i++)if(!so_http_integer(a[3+i],1,hi[i],v+i))return so_err("ValueError","HTTP resource ceiling exceeded");
    if(!so_get(a[2])||so_get(a[2])->kind!=PY3_SOBJ_CALLBACK)return so_err("TypeError","HTTP callback required");
    SORef p[]={a[0],a[1],so_num(PY3_SOBJ_INT,SO_HTTP_BODY_MAX),a[2],a[2],so_num(PY3_SOBJ_INT,4),so_num(PY3_SOBJ_INT,8),so_http_nil(),so_num(PY3_SOBJ_INT,1)};
    SORef r=so_ws_listen_with_reuse(p,9,reuse_address);SOWire *w=so_ws_wire(so_get(r));if(!w)return r;
    SOHTTP *h=so_http_new();if(!h){so_ws_close_fd(w);return so_err("OSError","HTTP listener allocation failed");}
    w->http=h;h->max_connections=v[0];h->max_headers=v[1];h->max_peer=v[2];h->header_limit=v[3];h->body_limit=v[4];h->header_ms=v[5];h->body_ms=v[6];h->idle_ms=v[7];h->timeout_ms=-1;return r;
}
static inline SORef so_http_accept(SORef owner,SOWire *server,int *pending){
    SOHTTP *h=server->http;struct sockaddr_in peer;socklen_t len=sizeof peer;
    int fd=accept(server->fd,(struct sockaddr*)&peer,&len);if(fd<0){if(errno==EAGAIN||errno==EWOULDBLOCK||errno==EINTR){*pending=1;return 0;}return so_err("OSError","HTTP accept failed");}
    if(fcntl(fd,F_SETFL,O_NONBLOCK)||fcntl(fd,F_SETFD,FD_CLOEXEC)){close(fd);return so_err("OSError","HTTP socket setup failed");}
    char ip[INET_ADDRSTRLEN];if(peer.sin_family!=AF_INET||!inet_ntop(AF_INET,&peer.sin_addr,ip,sizeof ip)){close(fd);return so_err("OSError","HTTP peer unavailable");}
    unsigned total,headers,peers;so_http_counts(owner,ip,&total,&headers,&peers);
    if(total>=h->max_connections||(!h->raw_server&&headers>=h->max_headers)||peers>=h->max_peer){if(h->raw_server)close(fd);else {SOWire rejected={.fd=fd,.listener=1};so_http_reject(&rejected,503);}*pending=1;return 0;}
    SORef r=so_ws_handle(fd,0,server->max_size,server->port);SOValue *x=so_get(r),*parent=so_get(owner);if(!x)return 0;
    SOWire *w=so_ws_wire(x);SOHTTP *child=so_http_new();if(!child){so_ws_close_fd(w);return so_err("OSError","HTTP connection allocation failed");}
    w->http=child;w->extended=server->extended;w->close_ms=server->close_ms;w->deadline=so_ws_clock()+h->header_ms;
    child->owner=owner;child->linked=h->linked;child->raw_server=h->raw_server;child->peer_port=ntohs(peer.sin_port);child->header_limit=h->header_limit;child->body_limit=h->body_limit;child->header_ms=h->header_ms;child->body_ms=h->body_ms;child->idle_ms=h->idle_ms;child->timeout_ms=-1;strcpy(child->peer,ip);
    if(!so_add(x,0,parent->items[0].v)||!so_add(x,0,parent->items[1].v)||!so_add(x,0,owner)){so_ws_close_fd(w);return 0;}return r;
}
/* Each recv has a hard allocation ceiling. Bytes past the parsed header or
 * body are retained in the same SOWire buffer (including upgrade frames). */
static inline int so_http_fill(SOWire *w,size_t limit){if(w->fd<0)return -1;if(w->count>=limit)return 0;if(w->count==w->cap&&!so_ws_grow(&w->buf,&w->cap,w->count+1,limit))return -1;size_t room=w->cap-w->count;if(room>limit-w->count)room=limit-w->count;if(w->tls&&!w->tls_handshake)return -1;ssize_t k=w->tls?so_tls_socket_io(w->tls,1,w->buf+w->count,room):recv(w->fd,w->buf+w->count,room,MSG_DONTWAIT);if(k>0){w->count+=(size_t)k;return 1;}return k<0&&(errno==EAGAIN||errno==EWOULDBLOCK||errno==EINTR)?0:-1;}
static inline SORef so_http_error(SOWire *w,int code,const char *why){so_http_reject(w,(unsigned)code);return so_err("ConnectionError",why);}
static inline SORef so_http_request(SOWire *w,int *pending){
    SOHTTP *h=w->http;if(w->fd<0||h->phase)return so_err("ConnectionError","HTTP header state unavailable");
    if(so_ws_clock()>=w->deadline)return so_http_error(w,408,"HTTP header deadline");
    int state=so_http_fill(w,h->header_limit);size_t e=0;for(size_t i=3;i<w->count;i++)if(!memcmp(w->buf+i-3,"\r\n\r\n",4)){e=i+1;break;}
    if(e>h->header_limit)return so_http_error(w,431,"HTTP headers too large");
    if(!e){if(w->count>=h->header_limit)return so_http_error(w,431,"HTTP headers too large");if(state<0){so_ws_close_fd(w);return so_err("ConnectionError","HTTP peer closed");}*pending=1;return 0;}
    for(size_t i=0;i<e;i++)if((w->buf[i]<32&&w->buf[i]!='\r'&&w->buf[i]!='\n'&&w->buf[i]!='\t')||w->buf[i]>=127)return so_http_error(w,400,"HTTP header outside ASCII domain");
    char *copy=strndup((char*)w->buf,e);if(!copy)return 0;char *line=strstr(copy,"\r\n"),*method=copy,*path=NULL,*ver=NULL;unsigned status=400;SORef result=0;
    if(!line)goto reject;*line=0;path=strchr(method,' ');if(!path)goto reject;*path++=0;ver=strchr(path,' ');if(!ver)goto reject;*ver++=0;
    if(!*method||!*path||*path!='/'||strlen(path)>=sizeof(w->path)|| (strcmp(ver,"HTTP/1.1")&&strcmp(ver,"HTTP/1.0")))goto reject;
    for(char *p=method;*p;p++)if(!so_http_token_char((unsigned char)*p))goto reject;for(char *p=path;*p;p++)if((unsigned char)*p<=32)goto reject;
    h->request10=!strcmp(ver,"HTTP/1.0");h->close=h->request10;h->remaining=0;h->expect=0;w->key[0]=0;
    SORef headers=so_new(PY3_SOBJ_LIST);if(!headers)goto alloc;unsigned fields=0,hosts=0,lengths=0,keys=0,versions=0,upgrades=0;int connection_upgrade=0;char *p=line+2;
    while(*p){line=strstr(p,"\r\n");if(!line)goto reject;*line=0;if(!*p)break;if(++fields>SO_HTTP_FIELDS_MAX){status=431;goto reject;}char *v=strchr(p,':');if(!v||v==p)goto reject;*v++=0;for(char *q=p;*q;q++)if(!so_http_token_char((unsigned char)*q))goto reject;while(*v==' '||*v=='\t')v++;char *end=v+strlen(v);while(end>v&&(end[-1]==' '||end[-1]=='\t'))*--end=0;for(char *q=v;*q;q++)if((unsigned char)*q<32&&*q!='\t')goto reject;
        if(!strcasecmp(p,"Host")){if(hosts++||!*v)goto reject;}
        if(!strcasecmp(p,"Content-Length")){if(lengths++)goto reject;for(char *q=v;*q;q++)if(!isdigit((unsigned char)*q))goto reject;if(!*v)goto reject;if(!so_http_decimal(v,h->body_limit,&h->remaining)){status=413;goto reject;}}
        if(!strcasecmp(p,"Transfer-Encoding"))goto reject;
        if(!strcasecmp(p,"Connection")){if(so_ws_token(v,"close"))h->close=1;if(so_ws_token(v,"upgrade"))connection_upgrade=1;}
        if(!strcasecmp(p,"Expect")){if(strcasecmp(v,"100-continue")||h->request10)goto reject;h->expect=1;}
        if(!strcasecmp(p,"Upgrade")){if(upgrades++||!so_ws_token(v,"websocket"))goto reject;}
        if(!strcasecmp(p,"Sec-WebSocket-Key")){if(keys++||!so_ws_key(v))goto reject;strcpy(w->key,v);}
        if(!strcasecmp(p,"Sec-WebSocket-Version")){if(versions++||strcmp(v,"13"))goto reject;}
        SORef pair=so_new(PY3_SOBJ_TUPLE);if(!pair||!so_add(so_get(pair),0,so_text(PY3_SOBJ_STR,p))||!so_add(so_get(pair),0,so_text(PY3_SOBJ_STR,v))||!so_add(so_get(headers),0,pair))goto alloc;p=line+2;
    }
    if(!h->request10&&hosts!=1)goto reject;
    if(!(upgrades&&keys&&versions&&connection_upgrade&&!h->request10&&!strcmp(method,"GET")&&!h->remaining&&!h->expect))w->key[0]=0;
    result=so_new(PY3_SOBJ_OBJECT);if(!result||!so_put_name(so_get(result),"path",so_text(PY3_SOBJ_STR,path))||!so_put_name(so_get(result),"method",so_text(PY3_SOBJ_STR,method))||!so_put_name(so_get(result),"version",so_text(PY3_SOBJ_STR,ver))||!so_put_name(so_get(result),"headers",headers)||!so_put_name(so_get(result),"length",so_num(PY3_SOBJ_INT,h->remaining))||!so_put_name(so_get(result),"close",so_num(PY3_SOBJ_BOOL,h->close))||!so_put_name(so_get(result),"expect",so_num(PY3_SOBJ_BOOL,h->expect)))goto alloc;
    if(so_ws_clock()>=w->deadline){free(copy);return so_http_error(w,408,"HTTP header deadline");}
    strcpy(w->path,path);memmove(w->buf,w->buf+e,w->count-e);w->count-=e;h->phase=1;h->timeout_ms=h->idle_ms;h->body_due=so_ws_clock()+h->body_ms;h->body_allowed=strcmp(method,"HEAD")!=0;free(copy);return result;
reject:free(copy);return so_http_error(w,status,"invalid HTTP request");
alloc:free(copy);so_ws_close_fd(w);return so_err("OSError","HTTP allocation failed");
}
static inline SORef so_http_headers(SOValue *list,SOValue *name,SORef fallback,int all){if(!list||list->kind!=PY3_SOBJ_LIST||!so_is_text(name))return so_err("TypeError","invalid HTTP headers");SORef r=all?so_new(PY3_SOBJ_LIST):fallback;if(!r)return 0;for(size_t i=0;i<list->count;i++){SOValue *pair=so_get(list->items[i].v);if(!pair||pair->kind!=PY3_SOBJ_TUPLE||pair->count!=2)return so_err("TypeError","invalid HTTP header pair");SOValue *key=so_get(pair->items[0].v);if(!so_is_text(key))return 0;if(!strcasecmp(key->text,name->text)){if(!all)return pair->items[1].v;if(!so_add(so_get(r),0,pair->items[1].v))return 0;}}return all&&!so_get(r)->count?fallback:r;}
static inline SORef so_http_read(SOWire *w,size_t n,int *pending){SOHTTP *h=w->http;if(w->fd<0)return so_err("ConnectionError","HTTP socket closed");if(!h->phase||n>SO_HTTP_BODY_MAX||(h->phase!=2&&n>h->remaining))return so_err("ValueError","read outside HTTP body");if(n==0)return so_bytes_new("",0);long long now=so_ws_clock();if(!h->read_active){h->read_active=1;h->read_due=h->timeout_ms<0?-1:now+h->timeout_ms;}if((h->phase==1&&now>=h->body_due)||(h->phase==2&&!h->authenticated&&now>=h->auth_due)||(h->read_due>=0&&now>=h->read_due)){so_ws_close_fd(w);return so_err("TimeoutError","HTTP body deadline");}if(w->count<n){int state=so_http_fill(w,n);if(w->count<n){if(state<0){so_ws_close_fd(w);return so_err("ConnectionError","incomplete HTTP body");}*pending=1;return 0;}}
    SORef r=so_bytes_new(w->buf,n);if(!r)return 0;memmove(w->buf,w->buf+n,w->count-n);w->count-=n;if(h->phase==1)h->remaining-=n;h->read_active=0;return r;}
static inline int so_http_websocket_admit(SOWire *w){
    SOHTTP *h=w->http;unsigned websockets=0,unauthenticated=0;
    for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOWire *other=so_ws_wire(so_values[i]);if(other&&other->fd>=0&&!other->listener&&other->http&&other->http->owner==h->owner&&other->http->websocket){websockets++;unauthenticated+=!other->http->authenticated;}}
    if(websockets>=256||unauthenticated>=16)return 0;h->websocket=1;h->auth_due=so_ws_clock()+8000;return 1;
}
/* Successful queue insertion and ownership handoff share the arena lock.
 * Only the original linked socket wrapper can be handed off. The queue
 * and worker continuation retain it through existing GC edges. */
static inline void so_http_queue_handoff(SORef wrapper){
    SOValue *v=so_get(wrapper);if(!v||v->kind!=PY3_SOBJ_OBJECT)return;
    SOValue *wire=so_get(so_named(v,"wire"));SOWire *w=so_ws_wire(wire);
    if(w&&!w->listener&&w->http&&w->http->linked&&so_named(wire,"__so_http_socket")==wrapper&&w->fd>=0&&!w->task_active&&!w->http->phase)w->http->deferred_admission=1;
}
static inline SORef so_http_raw_recv(SOWire *w,SORef size,int *pending){
    SOHTTP *h=w->http;long long count;if(!so_http_integer(size,0,65536,&count))return so_err("ValueError","raw recv size outside reviewed bound");
    if(w->fd<0)return so_err("OSError","socket closed");if(w->tls&&(!w->tls_handshake||(w->tls_inspect&&!w->tls_observed)))return so_err("SSLError","TLS peer inspection required before data");if(!count)return so_bytes_new("",0);
    if(!h->raw_client&&!(h->raw_server&&w->task_active)&&(h->phase||!h->linked||!h->deferred_admission))return so_err("RuntimeError","raw recv requires deferred admission ownership");
    long long now=so_ws_clock();if(!h->raw_read_active){h->raw_read_active=1;h->raw_read_due=h->timeout_ms<0?-1:now+h->timeout_ms;}
    unsigned char buf[65536];ssize_t k=w->tls?so_tls_socket_io(w->tls,1,buf,(size_t)count):recv(w->fd,buf,(size_t)count,MSG_DONTWAIT);
    if(k>=0){h->raw_read_active=0;return so_bytes_new(buf,(size_t)k);}
    int e=errno;if(e==EINTR){h->raw_read_active=0;return so_err("InterruptedError","recv interrupted");}
    if(e!=EAGAIN&&e!=EWOULDBLOCK){h->raw_read_active=0;return so_err("OSError","recv failed");}
    if(!h->timeout_ms){h->raw_read_active=0;return so_err("BlockingIOError","recv would block");}
    if(h->raw_read_due>=0&&now>=h->raw_read_due){h->raw_read_active=0;return so_err("TimeoutError","recv timed out");}
    *pending=1;return 0;
}
static inline SORef so_http_raw_sendall(SOWire *w,SOValue *data,int *pending){
    SOHTTP *h=w->http;if(w->fd<0)return so_err("OSError","socket closed");
    if(w->tls&&(!w->tls_handshake||(w->tls_inspect&&!w->tls_observed)))return so_err("SSLError","TLS peer inspection required before data");
    if(!h->raw_client&&!(h->raw_server&&w->task_active)&&(!h->linked||h->phase||!h->deferred_admission))return so_err("RuntimeError","raw send requires deferred admission ownership");
    if(!data||data->kind!=PY3_SOBJ_BYTES||data->num>65536)return so_err("TypeError","raw send requires bounded immutable bytes");
    long long now=so_ws_clock();if(!h->raw_send_active){h->raw_send_active=1;h->raw_send_off=0;h->raw_send_ref=data->identity;h->raw_send_due=h->timeout_ms<0?-1:now+h->timeout_ms;}
    if(h->raw_send_ref!=data->identity)return so_err("RuntimeError","concurrent sendall not admitted");
    int rc=so_http_send(w,data->text,(size_t)data->num,&h->raw_send_off);
    if(rc==0&&h->timeout_ms&&(h->raw_send_due<0||now<h->raw_send_due)){*pending=1;return 0;}
    h->raw_send_active=0;h->raw_send_off=0;h->raw_send_ref=0;
    if(rc>0)return so_http_nil();if(rc<0)return so_err("OSError","sendall failed");
    return !h->timeout_ms?so_err("BlockingIOError","sendall would block"):so_err("TimeoutError","sendall timed out");
}
/* The generated header wrapper's public methods also work through aliases.
 * Preserve duplicate rows; never reinterpret arbitrary objects as mappings. */
static inline int so_http_header_wrapper(SOValue *v){
    static const char suffix[]="._Py3HTTPHeaders";
    if(!v||v->kind!=PY3_SOBJ_OBJECT||!v->tag)return 0;
    size_t len=strlen(v->tag),k=sizeof(suffix)-1;
    return len>k&&!strcmp(v->tag+len-k,suffix);
}
static inline SORef so_http_header_object_dispatch(const char *cmd,SORef *a,size_t n,int *handled){
    *handled=0;
    int items=!strcmp(cmd,"items"),get=!strcmp(cmd,"get"),all=!strcmp(cmd,"get_all")||!strcmp(cmd,"url_get_all");
    if(!items&&!get&&!all)return 0;
    SOValue *x=n?so_get(a[0]):NULL;
    if(!so_http_header_wrapper(x))return 0;
    *handled=1;
    if((items&&n!=1)||(!items&&n!=2&&n!=3))return so_err("TypeError","invalid HTTP header method arguments");
    SOValue *rows=so_get(so_named(x,"rows"));
    if(!rows||rows->kind!=PY3_SOBJ_LIST)return so_err("TypeError","invalid HTTP header rows");
    for(size_t i=0;i<rows->count;i++){
        SOValue *pair=so_get(rows->items[i].v);
        if(!pair||pair->kind!=PY3_SOBJ_TUPLE||pair->count!=2||
           !so_is_text(so_get(pair->items[0].v))||!so_is_text(so_get(pair->items[1].v)))
            return so_err("TypeError","invalid HTTP header pair");
    }
    if(items){
        /* Same semantics as _native_items(): fresh list, same tuples. */
        SORef result=so_new(PY3_SOBJ_LIST);SOValue *copy=so_get(result);
        if(!copy)return 0;
        for(size_t i=0;i<rows->count;i++)if(!so_add(copy,0,rows->items[i].v))return 0;
        return result;
    }
    SOValue *name=so_get(a[1]);
    if(!so_is_text(name))return so_err("TypeError","invalid HTTP header name");
    SORef fallback=n==3?a[2]:so_new(PY3_SOBJ_NONE);
    return fallback?so_http_headers(rows,name,fallback,all):0;
}
/* Numeric IPv4 TCP clients use the shared SOWire ownership, bounded raw
 * send/recv and scheduler polling. No DNS, proxy, or TLS downgrade. */
static inline int so_tcp_timeout(SOValue *v,long long *out,int allow_none){
    if(allow_none&&v&&v->kind==PY3_SOBJ_NONE){*out=-1;return 1;}
    double r,im;if(!so_real_parts(v,&r,&im)||im||!isfinite(r)||r<0||r>120)return 0;
    *out=(long long)ceil(r*1000);return 1;
}
static inline SORef so_tcp_start(SOValue *address,SOValue *timeout){
    long long ms,port;if(!address||address->kind!=PY3_SOBJ_TUPLE||address->count!=2||!so_tcp_timeout(timeout,&ms,0)||!ms||!so_http_integer(address->items[1].v,1,65535,&port))return so_err("ValueError","TCP requires (IPv4 host, port) and explicit timeout in (0,120]");
    SOValue *host=so_get(address->items[0].v);struct sockaddr_in peer={.sin_family=AF_INET,.sin_port=htons((unsigned short)port)};
    if(!so_is_text(host))return so_err("TypeError","TCP host must be text");
    if(!strcmp(host->text,"localhost"))peer.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
    else if(inet_pton(AF_INET,host->text,&peer.sin_addr)!=1)return so_err("ValueError","DNS and IPv6 not admitted by native TCP client");
    unsigned live=0;for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOValue *v=so_values[i];if(v&&(v->kind==PY3_SOBJ_TCP_SOCKET||v->kind==PY3_SOBJ_WS_CONNECTION)){SOWire *w=so_ws_wire(v);if(w&&w->outbound&&w->fd>=0)live++;}}if(live>=32)return so_err("OSError","outbound TCP capacity exhausted");
    int fd=socket(AF_INET,SOCK_STREAM|SOCK_NONBLOCK|SOCK_CLOEXEC,0);if(fd<0)return so_err("OSError","socket creation failed");
    int rc=connect(fd,(struct sockaddr*)&peer,sizeof peer);if(rc<0&&errno!=EINPROGRESS&&errno!=EINTR){int e=errno;close(fd);return so_err(e==ECONNREFUSED?"ConnectionRefusedError":"OSError","TCP connect failed");}
    SORef ref=so_ws_handle(fd,0,65536,(unsigned)port);SOValue *v=so_get(ref);SOWire *w=so_ws_wire(v);if(!w)return ref;
    v->kind=PY3_SOBJ_TCP_SOCKET;w->outbound=1;so_ws_live--;w->http=so_http_new();if(!w->http){so_ws_close_fd(w);return so_err("OSError","TCP socket state allocation failed");}
    snprintf(w->host,sizeof w->host,"%s",host->text);w->http->raw_client=1;w->http->connect_pending=rc<0;w->http->timeout_ms=ms;w->deadline=so_ws_clock()+ms;return ref;
}
static inline SORef so_tcp_dispatch(const char *cmd,SORef *a,size_t n,int *handled,int *pending){
    *handled=1;*pending=0;SOValue *x=n?so_get(a[0]):NULL,*y=n>1?so_get(a[1]):NULL;int tcp=x&&x->kind==PY3_SOBJ_TCP_SOCKET;
    if(!strcmp(cmd,"tcp_is")&&n==1)return so_num(PY3_SOBJ_BOOL,tcp);
    if(!strcmp(cmd,"tcp_start")&&n==2)return so_tcp_start(x,y);
    if(strncmp(cmd,"tcp_",4)){*handled=0;return 0;}
    SOWire *w=tcp?so_ws_wire(x):NULL;SOHTTP *h=w?w->http:NULL;
    if(tcp&&!w&&!strcmp(cmd,"tcp_close")&&n==1)return so_http_nil();
    if(!h||!h->raw_client)return so_err("TypeError","TCP socket required");
    if(w->tls_response_pending)return so_err("RuntimeError","HTTP response owns the socket until begin completes");
    if(!strcmp(cmd,"tcp_close")&&n==1){so_ws_close_fd(w);h->raw_send_active=h->raw_read_active=h->connect_pending=0;h->raw_send_ref=0;return so_http_nil();}
    if(!strcmp(cmd,"tcp_connect_poll")&&n==1){if(w->fd<0)return so_err("OSError","socket closed");if(!h->connect_pending)return a[0];
        struct pollfd p={.fd=w->fd,.events=POLLOUT};int rc=poll(&p,1,0);if(rc>0){int e=0;socklen_t len=sizeof e;if(getsockopt(w->fd,SOL_SOCKET,SO_ERROR,&e,&len)<0)e=errno;if(e){so_ws_close_fd(w);return so_err(e==ECONNREFUSED?"ConnectionRefusedError":"OSError","TCP connect failed");}h->connect_pending=0;return a[0];}
        if(rc<0&&errno!=EINTR){so_ws_close_fd(w);return so_err("OSError","TCP connect poll failed");}if(so_ws_clock()>=w->deadline){so_ws_close_fd(w);return so_err("TimeoutError","TCP connect timed out");}*pending=1;return 0;}
    if(h->connect_pending)return so_err("RuntimeError","TCP connection is pending");
    if(!strcmp(cmd,"tcp_settimeout")&&n==2){long long ms;if(!so_tcp_timeout(y,&ms,1))return so_err("ValueError","TCP timeout outside reviewed domain");h->timeout_ms=ms;return so_http_nil();}
    if(!strcmp(cmd,"tcp_gettimeout")&&n==1)return h->timeout_ms<0?so_http_nil():so_real_new(PY3_SOBJ_FLOAT,h->timeout_ms/1000.0,0);
    if(!strcmp(cmd,"tcp_sendall_poll")&&n==2)return so_http_raw_sendall(w,y,pending);
    if(!strcmp(cmd,"tcp_recv_poll")&&n==2)return so_http_raw_recv(w,a[1],pending);
    if(!strcmp(cmd,"tcp_shutdown")&&n==2){long long how;if(!so_http_integer(a[1],0,2,&how))return so_err("ValueError","invalid shutdown direction");if(w->fd<0||shutdown(w->fd,(int)how))return so_err("OSError","TCP shutdown failed");return so_http_nil();}
    if(!strcmp(cmd,"tcp_getsockname")&&n==1){struct sockaddr_in local;socklen_t len=sizeof local;char addr[INET_ADDRSTRLEN];if(w->fd<0||getsockname(w->fd,(struct sockaddr*)&local,&len)||!inet_ntop(AF_INET,&local.sin_addr,addr,sizeof addr))return so_err("OSError","TCP address unavailable");SORef r=so_new(PY3_SOBJ_TUPLE);SOValue *t=so_get(r);return t&&so_add(t,0,so_text(PY3_SOBJ_STR,addr))&&so_add(t,0,so_num(PY3_SOBJ_INT,ntohs(local.sin_port)))?r:0;}
    return so_err("AttributeError","unknown TCP operation");
}
/* Internal WSGI bridge. It intentionally does not yet expose the public
 * wsgiref constructor or callable start_response contract. The caller owns
 * the reader and error stream; socket metadata never comes from HTTP headers. */
static inline SORef so_http_wsgi_path(const char *p,size_t n){
    SOBuf b={0};SORef r=0;
    for(size_t i=0;i<n;i++){
        unsigned char ch=(unsigned char)p[i];
        if(ch=='%'&&i+2<n){int a=so_hex(p[i+1]),z=so_hex(p[i+2]);if(a>=0&&z>=0){ch=(unsigned char)(a*16+z);i+=2;}}
        if(!ch){r=so_err("ValueError","NUL in WSGI path");goto done;}
        if(ch<128){if(!so_bc(&b,(char)ch))goto done;}
        else if(!so_bc(&b,(char)(0xc0|(ch>>6)))||!so_bc(&b,(char)(0x80|(ch&63))))goto done;
    }
    r=so_text_span(b.p?b.p:"",b.n);
 done:free(b.p);return r;
}
static inline SORef so_http_wsgi_environ(SOValue *connection,SOWire *w,SORef *a){
    SOHTTP *h=w->http;SOValue *request=so_get(a[1]),*multi=so_get(a[4]);
    if(w->fd<0||h->phase!=1||!request||request->kind!=PY3_SOBJ_OBJECT||
       so_named(connection,"__so_active_http_request")!=a[1]||!so_get(a[2])||!so_get(a[3])||!multi||multi->kind!=PY3_SOBJ_BOOL)
        return so_err("TypeError","active WSGI request and streams required");
    SOValue *method=so_get(so_named(request,"method")),*version=so_get(so_named(request,"version")),*path=so_get(so_named(request,"path")),*headers=so_get(so_named(request,"headers"));
    if(!so_is_text(method)||!so_is_text(version)||!so_is_text(path)||strcmp(path->text,w->path)||!headers||headers->kind!=PY3_SOBJ_LIST)return so_err("ValueError","invalid WSGI request metadata");
    struct sockaddr_in local;socklen_t size=sizeof local;char host[INET_ADDRSTRLEN],port[8];
    if(getsockname(w->fd,(struct sockaddr*)&local,&size)||local.sin_family!=AF_INET||!inet_ntop(AF_INET,&local.sin_addr,host,sizeof host))return so_err("OSError","WSGI local socket address unavailable");
    snprintf(port,sizeof port,"%u",(unsigned)ntohs(local.sin_port));
    const char *query=strchr(path->text,'?');size_t path_len=query?(size_t)(query-path->text):strlen(path->text);
    SORef decoded=so_http_wsgi_path(path->text,path_len);SOValue *dv=so_get(decoded);if(!dv||dv->kind==PY3_SOBJ_ERROR)return decoded;
    SORef r=so_new(PY3_SOBJ_DICT);SOValue *d=so_get(r);if(!d)return 0;
    #define WENV(k,v) do{if(!so_put_name(d,k,v))return 0;}while(0)
    #define WTEXT(k,v) WENV(k,so_text(PY3_SOBJ_STR,v))
    WENV("REQUEST_METHOD",method->identity);WENV("SERVER_PROTOCOL",version->identity);
    WTEXT("SCRIPT_NAME","");WENV("PATH_INFO",decoded);WTEXT("QUERY_STRING",query?query+1:"");
    WTEXT("REMOTE_ADDR",h->peer);WTEXT("SERVER_NAME",host);WTEXT("SERVER_PORT",port);
    WTEXT("CONTENT_TYPE","");WTEXT("CONTENT_LENGTH","");
    SORef ver=so_new(PY3_SOBJ_TUPLE);if(!ver||!so_add(so_get(ver),0,so_num(PY3_SOBJ_INT,1))||!so_add(so_get(ver),0,so_num(PY3_SOBJ_INT,0)))return 0;
    WENV("wsgi.version",ver);WTEXT("wsgi.url_scheme",w->tls?"https":"http");
    WENV("wsgi.input",a[2]);WENV("wsgi.errors",a[3]);WENV("wsgi.multithread",a[4]);
    WENV("wsgi.multiprocess",so_num(PY3_SOBJ_BOOL,0));WENV("wsgi.run_once",so_num(PY3_SOBJ_BOOL,0));
    unsigned content_types=0,content_lengths=0;
    for(size_t i=0;i<headers->count;i++){
        SOValue *pair=so_get(headers->items[i].v);if(!pair||pair->kind!=PY3_SOBJ_TUPLE||pair->count!=2)return so_err("ValueError","invalid WSGI header pair");
        SOValue *name=so_get(pair->items[0].v),*value=so_get(pair->items[1].v);
        if(!so_is_text(name)||!so_is_text(value))return so_err("TypeError","invalid WSGI header");
        if(!strcasecmp(name->text,"Content-Type")){if(content_types++)return so_err("ValueError","duplicate WSGI content type");WENV("CONTENT_TYPE",value->identity);continue;}
        if(!strcasecmp(name->text,"Content-Length")){if(content_lengths++)return so_err("ValueError","duplicate WSGI content length");WENV("CONTENT_LENGTH",value->identity);continue;}
        /* Underscore aliases are ambiguous after CGI header normalization.
         * Reject them rather than collapsing distinct authentication fields. */
        if(strchr(name->text,'_')||!strcasecmp(name->text,"Proxy"))return so_err("ValueError","ambiguous WSGI header name");
        char key[SO_HTTP_HEADER_MAX+6];size_t n=strlen(name->text);if(n+6>sizeof key)return so_err("ValueError","WSGI header name too large");
        memcpy(key,"HTTP_",5);for(size_t j=0;j<n;j++)key[5+j]=name->text[j]=='-'?'_':(char)toupper((unsigned char)name->text[j]);key[5+n]=0;
        SORef previous=so_named(d,key);if(!previous){WENV(key,value->identity);continue;}
        if(!strcmp(key,"HTTP_AUTHORIZATION"))return so_err("ValueError","duplicate WSGI authorization header");
        SOValue *old=so_get(previous);SOBuf joined={0};
        int ok=so_bs(&joined,old->text)&&so_bc(&joined,',')&&so_bs(&joined,value->text);
        SORef combined=ok?so_text_span(joined.p,joined.n):0;free(joined.p);if(!combined)return 0;WENV(key,combined);
    }
    #undef WTEXT
    #undef WENV
    return r;
}
static inline SORef so_http_dispatch(const char *,SORef *,size_t,int *,int *);
static inline SORef so_http_wsgi_stage_response(SORef *a,size_t n,int *handled,int *pending,int validate_only){
    (void)n;SOValue *status=so_get(a[1]),*headers=so_get(a[2]);SOWire *w=so_ws_wire(so_get(a[0]));
    if(!w||!w->http||w->fd<0||w->http->phase!=1||w->http->response_started||!so_is_text(status)||!headers||headers->kind!=PY3_SOBJ_LIST)return so_err("TypeError","invalid WSGI response arguments");
    const char *s=status->text;size_t len=strlen(s);
    if(len<5||s[0]<'2'||s[0]>'5'||s[1]<'0'||s[1]>'9'||s[2]<'0'||s[2]>'9'||s[3]!=' ')return so_err("ValueError","invalid WSGI status");
    for(const char *p=s+4;*p;p++)if((unsigned char)*p<32||(unsigned char)*p>=127)return so_err("ValueError","invalid WSGI reason phrase");
    unsigned lengths=0;size_t length=0;
    for(size_t i=0;i<headers->count;i++){
        SOValue *pair=so_get(headers->items[i].v);if(!pair||pair->kind!=PY3_SOBJ_TUPLE||pair->count!=2)return so_err("TypeError","WSGI header tuple required");
        SOValue *key=so_get(pair->items[0].v),*value=so_get(pair->items[1].v);
        if(!so_is_text(key)||!so_is_text(value)||!*key->text)return so_err("TypeError","WSGI header text required");
        for(const char *p=key->text;*p;p++)if(!so_http_token_char((unsigned char)*p))return so_err("ValueError","invalid WSGI header name");
        for(const char *p=value->text;*p;p++)if((unsigned char)*p<32||(unsigned char)*p>=127)return so_err("ValueError","invalid WSGI header value");
        const char *hop[]={"connection","keep-alive","proxy-authenticate","proxy-authorization","te","trailer","transfer-encoding","upgrade"};
        for(size_t j=0;j<sizeof hop/sizeof *hop;j++)if(!strcasecmp(key->text,hop[j]))return so_err("ValueError","WSGI hop-by-hop response header");
        if(!strcasecmp(key->text,"Content-Length")&&(lengths++||!so_http_decimal(value->text,SO_HTTP_BODY_MAX,&length)))return so_err("ValueError","invalid WSGI content length");
    }
    if(validate_only)return so_http_nil();
    /* One request per WSGI connection: advertise the same close policy. */
    w->http->close=1;
    SORef code=so_num(PY3_SOBJ_INT,(s[0]-'0')*100+(s[1]-'0')*10+s[2]-'0'),reason=so_text(PY3_SOBJ_STR,s+4);
    SORef args[]={a[0],code,reason};SORef r=so_http_dispatch("http_response",args,3,handled,pending);
    if(!r||so_get(r)->kind==PY3_SOBJ_ERROR){so_ws_close_fd(w);return r;}
    for(size_t i=0;i<headers->count;i++){
        SOValue *pair=so_get(headers->items[i].v);args[1]=pair->items[0].v;args[2]=pair->items[1].v;
        r=so_http_dispatch("http_response_header",args,3,handled,pending);
        if(!r||so_get(r)->kind==PY3_SOBJ_ERROR){so_ws_close_fd(w);return r;}
    }
    return r;
}
static inline SORef so_http_dispatch(const char *cmd,SORef *a,size_t n,int *handled,int *pending){
    *handled=1;*pending=0;SOValue *x=n?so_get(a[0]):NULL,*y=n>1?so_get(a[1]):NULL,*z=n>2?so_get(a[2]):NULL;SOWire *w=so_ws_wire(x);SOHTTP *h=w?w->http:NULL;
    if(x&&x->kind==PY3_SOBJ_TCP_SOCKET){*handled=0;return 0;}
    #define HTTP(s) (!strcmp(cmd,s))
    if(HTTP("http_wsgi_application")&&n==1)return x&&x->kind==PY3_SOBJ_CALLBACK?so_http_nil():so_err("TypeError","linked WSGI application callback required");
    if(HTTP("http_listen"))return so_http_listen(a,n,1);
    if(HTTP("http_linked_listen")||HTTP("http_linked_listen_exclusive")||HTTP("http_linked_listen_policy")||HTTP("http_raw_listen_policy")){
        int raw=HTTP("http_raw_listen_policy"),policy=raw||HTTP("http_linked_listen_policy");
        if(raw&&(!x||!so_is_text(x)||strcmp(x->text,"127.0.0.1")))return so_err("ValueError","raw server supports IPv4 loopback only");
        if(n!=(policy?13u:12u)||!so_get(a[2])||so_get(a[2])->kind!=PY3_SOBJ_CALLBACK)return so_err("TypeError","HTTP admission callback required");
        SORef args[11]={a[0],a[1],a[3],a[4],a[5],a[6],a[7],a[8],a[9],a[10],a[11]};
        SOValue *reuse=policy?so_get(a[12]):NULL;
        if(policy&&(!reuse||reuse->kind!=PY3_SOBJ_BOOL))return so_err("TypeError","HTTP reuse-address policy must be bool");
        SORef r=so_http_listen(args,11,policy?(int)reuse->num:HTTP("http_linked_listen"));SOValue *server=so_get(r);SOWire *wire=so_ws_wire(server);
        if(wire){wire->http->linked=1;wire->http->raw_server=raw;server->items[0].v=a[2];}return r;
    }
    if(HTTP("http_date")&&n==0){
        static const char *days[]={"Sun","Mon","Tue","Wed","Thu","Fri","Sat"};
        static const char *months[]={"Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"};
        time_t now=time(NULL);struct tm tm;char date[64];
        if(now==(time_t)-1||!gmtime_r(&now,&tm)||tm.tm_wday<0||tm.tm_wday>6||tm.tm_mon<0||tm.tm_mon>11)return so_err("OSError","UTC clock unavailable");
        int count=snprintf(date,sizeof date,"%s, %02d %s %04d %02d:%02d:%02d GMT",days[tm.tm_wday],tm.tm_mday,months[tm.tm_mon],tm.tm_year+1900,tm.tm_hour,tm.tm_min,tm.tm_sec);
        return count>0&&(size_t)count<sizeof date?so_text(PY3_SOBJ_STR,date):0;
    }
    if(HTTP("http_raw_mode")&&n==1)return so_num(PY3_SOBJ_BOOL,h&&h->raw_server);
    if(h&&h->raw_server&&w->listener&&n==1){
        if(HTTP("http_raw_serve_begin")){if(h->raw_serving||w->fd<0)return so_err("RuntimeError","raw listener unavailable");h->raw_serving=1;if(h->raw_served)h->raw_stopping=0;return so_http_nil();}
        if(HTTP("http_raw_serve_done")){h->raw_serving=0;h->raw_served=1;return so_http_nil();}
        if(HTTP("http_raw_shutdown_poll")){h->raw_stopping=1;if(h->raw_serving||(!h->raw_served&&w->fd>=0)){*pending=1;return 0;}return so_http_nil();}
        if(HTTP("http_raw_server_close")){h->raw_stopping=1;so_ws_close_fd(w);return so_http_nil();}
    }
    if(HTTP("http_linked_mode")&&n==1)return so_num(PY3_SOBJ_BOOL,h&&h->linked);
    if(HTTP("http_mode")&&n==1)return so_num(PY3_SOBJ_BOOL,h!=NULL);
    if((HTTP("http_header_get")||HTTP("http_header_all"))&&n==3)return so_http_headers(x,y,a[2],HTTP("http_header_all"));
    if(strncmp(cmd,"http_",5)){*handled=0;return 0;}
    if(HTTP("http_shutdown")&&n==1&&h&&w->listener){
        for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOWire *child=so_ws_wire(so_values[i]);if(child&&!child->listener&&child->http&&child->http->owner==a[0])so_ws_close_fd(child);}so_ws_close_fd(w);return so_http_nil();
    }
    if(!h||w->listener)return so_err("TypeError","HTTP connection required");
    if(h->raw_server&&HTTP("http_socket_local")&&n==1){struct sockaddr_in local;socklen_t len=sizeof local;char addr[INET_ADDRSTRLEN];if(w->fd<0||getsockname(w->fd,(struct sockaddr*)&local,&len)||local.sin_family!=AF_INET||!inet_ntop(AF_INET,&local.sin_addr,addr,sizeof addr))return so_err("OSError","socket address unavailable");SORef r=so_new(PY3_SOBJ_TUPLE);SOValue *t=so_get(r);return t&&so_add(t,0,so_text(PY3_SOBJ_STR,addr))&&so_add(t,0,so_num(PY3_SOBJ_INT,ntohs(local.sin_port)))?r:0;}
    if(h->raw_server&&HTTP("http_socket_peer")&&n==1){if(w->fd<0)return so_err("OSError","socket closed");SORef r=so_new(PY3_SOBJ_TUPLE);SOValue *t=so_get(r);return t&&so_add(t,0,so_text(PY3_SOBJ_STR,h->peer))&&so_add(t,0,so_num(PY3_SOBJ_INT,h->peer_port))?r:0;}
    if(HTTP("http_peer")&&n==1&&h->linked){SORef r=so_new(PY3_SOBJ_TUPLE);SOValue *t=so_get(r);return t&&so_add(t,0,so_text(PY3_SOBJ_STR,h->peer))&&so_add(t,0,so_num(PY3_SOBJ_INT,h->peer_port))?r:0;}
    if(HTTP("http_socket_bind")&&n==2&&h->linked){if(!y||y->kind!=PY3_SOBJ_OBJECT||so_named(x,"__so_http_socket"))return so_err("TypeError","HTTP socket identity already assigned");return so_put_name(x,"__so_http_socket",a[1])?so_http_nil():0;}
    if(HTTP("http_socket_object")&&n==1&&h->linked){SORef r=so_named(x,"__so_http_socket");return r?r:so_err("RuntimeError","HTTP socket identity missing");}
    if(HTTP("http_socket_close")&&n==1&&h->linked){so_ws_close_fd(w);return so_http_nil();}
    if(HTTP("http_socket_shutdown")&&n==2&&h->linked){long long how;if(!so_http_integer(a[1],0,2,&how))return so_err("ValueError","invalid shutdown direction");if(w->fd<0||shutdown(w->fd,(int)how))return so_err("OSError","HTTP socket shutdown failed");return so_http_nil();}
    /* An override must spawn, close, or complete a queue handoff. */
    if(HTTP("http_admission_finish")&&n==1&&h->linked){if(!w->task_active&&w->fd>=0&&!h->deferred_admission){so_ws_close_fd(w);return so_err("RuntimeError","deferred HTTP admission ownership not linked");}return so_http_nil();}
    if(HTTP("http_socket_recv_poll")&&n==2)return so_http_raw_recv(w,a[1],pending);
    if(HTTP("http_socket_sendall_poll")&&n==2)return so_http_raw_sendall(w,y,pending);
    if(HTTP("http_timeout_get")&&n==1)return h->timeout_ms<0?so_http_nil():so_real_new(PY3_SOBJ_FLOAT,h->timeout_ms/1000.0,0);
    if(HTTP("http_timeout_set")&&n==2){double r,im;if(!y)return so_err("TypeError","invalid HTTP socket timeout");if(y->kind==PY3_SOBJ_NONE)h->timeout_ms=-1;else {if(!so_real_parts(y,&r,&im)||im||!isfinite(r)||r<0||r>86400)return so_err("ValueError","invalid HTTP socket timeout");h->timeout_ms=(long long)ceil(r*1000);}return so_http_nil();}
    if(HTTP("http_ws_authenticated")&&n==1){if(h->phase!=2||!h->websocket||so_ws_clock()>=h->auth_due){so_ws_close_fd(w);return so_err("ConnectionError","WebSocket authentication deadline");}h->authenticated=1;return so_http_nil();}
    if(HTTP("http_request_poll")&&n==1){
        SORef request=so_http_request(w,pending);SOValue *rv=so_get(request);
        if(rv&&rv->kind==PY3_SOBJ_OBJECT&&!so_put_name(x,"__so_active_http_request",request)){so_ws_close_fd(w);return 0;}
        return request;
    }
    if(HTTP("http_wsgi_environ")&&n==5)return so_http_wsgi_environ(x,w,a);
    if((HTTP("http_wsgi_stage_response")||HTTP("http_wsgi_validate_response"))&&n==3){
        return so_http_wsgi_stage_response(a,n,handled,pending,HTTP("http_wsgi_validate_response"));
    }
    if(HTTP("http_wsgi_read_poll")&&n==2){
        long long size;if(w->fd<0||h->phase!=1||!so_http_integer(a[1],LLONG_MIN,LLONG_MAX,&size))return so_err("ValueError","invalid WSGI input read");
        size_t count=(size<0||(unsigned long long)size>h->remaining)?h->remaining:(size_t)size;
        return so_http_read(w,count,pending);
    }
    if(HTTP("http_wsgi_write_poll")&&n==2){
        if(w->fd<0||h->phase!=1||!h->response_ended||!y||y->kind!=PY3_SOBJ_BYTES)return so_err("TypeError","invalid WSGI body write");
        if(!y->num||(!h->body_allowed&&h->status!=204&&h->status!=304))return so_http_nil();
        SORef result=so_http_dispatch("http_write_poll",a,2,handled,pending);
        return result&&so_get(result)->kind!=PY3_SOBJ_ERROR?so_http_nil():result;
    }
    if(HTTP("http_wsgi_abort")&&n==2){
        long long status;if(!so_http_integer(a[1],400,500,&status)||(status!=400&&status!=500))return so_err("ValueError","WSGI error status outside bound");
        /* Never inject a second response after header transmission begins. */
        if(w->fd>=0&&h->phase==1&&!h->response_ended)so_http_reject(w,(unsigned)status);
        else so_ws_close_fd(w);
        return so_http_nil();
    }
    if(HTTP("http_wsgi_finish")&&n==1){
        if(w->fd<0||h->phase!=1||!h->response_ended)return so_err("RuntimeError","WSGI response not started");
        if(h->body_allowed&&h->has_length&&h->response_sent!=h->response_length){so_ws_close_fd(w);return so_err("ValueError","WSGI response length mismatch");}
        SORef args[]={a[0],so_num(PY3_SOBJ_BOOL,1)};return so_http_dispatch("http_finish",args,2,handled,pending);
    }
    if(HTTP("http_read_poll")&&n==2){long long size;if(!so_http_integer(a[1],0,SO_HTTP_BODY_MAX,&size))return so_err("ValueError","HTTP read size outside bound");return so_http_read(w,(size_t)size,pending);}
    if(w->fd<0)return so_err("ConnectionError","HTTP socket closed");
    if(HTTP("http_continue_poll")&&n==1){static const char response[]="HTTP/1.1 100 Continue\r\n\r\n";if(!h->expect||h->interim_sent||h->response_started)return so_err("RuntimeError","invalid interim response");if(so_ws_clock()>=h->body_due){so_ws_close_fd(w);return so_err("TimeoutError","HTTP continue deadline");}int rc=so_http_send(w,response,sizeof(response)-1,&h->out_off);if(rc<0){so_ws_close_fd(w);return so_err("ConnectionError","HTTP continue failed");}if(!rc){*pending=1;return 0;}h->out_off=0;h->interim_sent=1;return so_http_nil();}
    if(HTTP("http_response")&&n==3){long long status;if(!so_http_integer(a[1],101,599,&status)||(status>101&&status<200)||!so_is_text(z)||h->response_started||h->phase!=1)return so_err("ValueError","invalid HTTP response");const char *reason=*z->text?z->text:so_http_reason((unsigned)status);for(const char *p=reason;*p;p++)if((unsigned char)*p<32||(unsigned char)*p>=127)return so_err("ValueError","invalid reason phrase");char buf[512];int k=snprintf(buf,sizeof buf,"HTTP/1.1 %lld %s\r\n",status,reason);if(k<0||(size_t)k>=sizeof buf||!so_http_append(h,buf,(size_t)k))return so_err("ValueError","HTTP response too large");h->response_started=1;h->status=(unsigned)status;if(status==101||status==204||status==304)h->body_allowed=0;return so_http_nil();}
    if(HTTP("http_response_header")&&n==3){if(!h->response_started||h->response_ended||!so_is_text(y)||!so_is_text(z)||!*y->text)return so_err("ValueError","invalid HTTP response header");for(const char *p=y->text;*p;p++)if(!so_http_token_char((unsigned char)*p))return so_err("ValueError","invalid header name");for(const char *p=z->text;*p;p++)if(((unsigned char)*p<32&&*p!='\t')||(unsigned char)*p>=127)return so_err("ValueError","invalid header value");if(!strcasecmp(y->text,"Transfer-Encoding"))return so_err("ValueError","chunked responses not admitted");if(h->status==101){if(!strcasecmp(y->text,"Content-Length"))return so_err("ValueError","upgrade must not include a body");if(!strcasecmp(y->text,"Upgrade")){if(h->upgrade_header||strcasecmp(z->text,"websocket"))return so_err("ValueError","invalid upgrade header");h->upgrade_header=1;}if(!strcasecmp(y->text,"Sec-WebSocket-Accept")){char expected[29];if(h->upgrade_accept||!so_ws_accept_key(w,expected)||strcmp(z->text,expected))return so_err("ValueError","invalid WebSocket accept key");h->upgrade_accept=1;}}if(!strcasecmp(y->text,"Content-Length")){if(h->has_length||!so_http_decimal(z->text,SO_HTTP_BODY_MAX,&h->response_length))return so_err("ValueError","invalid response length");h->has_length=1;}if(!strcasecmp(y->text,"Connection")){if(h->status==101){if(h->upgrade_connection||strcasecmp(z->text,"Upgrade"))return so_err("ValueError","invalid upgrade connection header");h->upgrade_connection=1;}else if(!strcasecmp(z->text,"close"))h->response_close=1;else if(strcasecmp(z->text,"keep-alive")||h->close)return so_err("ValueError","unsupported response connection header");}
        if(!so_http_append(h,y->text,strlen(y->text))||!so_http_append(h,": ",2)||!so_http_append(h,z->text,strlen(z->text))||!so_http_append(h,"\r\n",2))return so_err("ValueError","HTTP response headers too large");return so_http_nil();}
    if(HTTP("http_end_headers_poll")&&n==1){if(!h->response_started)return so_err("RuntimeError","missing response status");if(!h->response_ended){if(h->status==101){if(w->tls)return so_http_error(w,400,"TLS WebSocket upgrade not admitted");if(!w->key[0]||h->remaining||!h->upgrade_header||!h->upgrade_connection||!h->upgrade_accept)return so_http_error(w,400,"invalid WebSocket handshake response");if(!so_http_websocket_admit(w))return so_http_error(w,503,"WebSocket admission exceeded");}if(!h->has_length&&h->body_allowed)h->close=1;if(h->status!=101&&h->close&&!h->response_close&&!so_http_append(h,"Connection: close\r\n",19))return 0;if(!so_http_append(h,"\r\n",2))return 0;h->response_ended=1;h->body_due=so_ws_clock()+h->body_ms;}
        if(so_ws_clock()>=h->body_due){so_ws_close_fd(w);return so_err("TimeoutError","HTTP response deadline");}int rc=so_http_send(w,h->out,h->out_count,&h->out_off);if(rc<0){so_ws_close_fd(w);return so_err("ConnectionError","HTTP header write failed");}if(!rc){*pending=1;return 0;}h->out_count=h->out_off=0;if(h->status==101){h->phase=2;w->upgraded=1;}return so_http_nil();}
    if(HTTP("http_write_poll")&&n==2&&h->phase==2){if(!y||y->kind!=PY3_SOBJ_BYTES||(size_t)y->num>SO_HTTP_BODY_MAX+14u)return so_err("ValueError","invalid raw WebSocket write");long long now=so_ws_clock();if(!h->write_active){h->write_active=1;h->write_due=now+(h->timeout_ms<0?60000:h->timeout_ms);}if(now>=h->write_due||(!h->authenticated&&now>=h->auth_due)){so_ws_close_fd(w);return so_err("TimeoutError","raw WebSocket write deadline");}int rc=so_http_send(w,y->text,(size_t)y->num,&h->out_off);if(rc<0){so_ws_close_fd(w);return so_err("ConnectionError","raw WebSocket write failed");}if(!rc){*pending=1;return 0;}h->out_off=0;h->write_active=0;return so_num(PY3_SOBJ_INT,y->num);}
    if(HTTP("http_write_poll")&&n==2){if(!y||y->kind!=PY3_SOBJ_BYTES||!h->response_ended||h->out_count||!h->body_allowed||(size_t)y->num>SO_HTTP_BODY_MAX-h->response_sent||(h->has_length&&(size_t)y->num>h->response_length-h->response_sent))return so_err("ValueError","HTTP response body outside bound");if(so_ws_clock()>=h->body_due){so_ws_close_fd(w);return so_err("TimeoutError","HTTP write deadline");}int rc=so_http_send(w,y->text,(size_t)y->num,&h->out_off);if(rc<0){so_ws_close_fd(w);return so_err("ConnectionError","HTTP write failed");}if(!rc){*pending=1;return 0;}h->out_off=0;h->response_sent+=(size_t)y->num;return so_num(PY3_SOBJ_INT,y->num);}
    if(HTTP("http_finish")&&n==2){if(!y||y->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","HTTP close decision required");if(!so_put_name(x,"__so_active_http_request",so_http_nil()))return 0;int keep=h->phase==1&&!y->num&&!h->close&&!h->response_close&&!h->remaining&&h->response_ended&&!h->out_count&&(!h->body_allowed||(h->has_length&&h->response_sent==h->response_length));if(keep){SOWire *owner=so_ws_wire(so_get(h->owner));unsigned total,headers,peers;so_http_counts(h->owner,NULL,&total,&headers,&peers);keep=owner&&owner->fd>=0&&headers<owner->http->max_headers;}if(!keep){so_ws_close_fd(w);return so_num(PY3_SOBJ_BOOL,0);}h->phase=0;h->response_started=h->response_ended=h->response_close=h->has_length=h->interim_sent=0;h->status=h->upgrade_header=h->upgrade_connection=h->upgrade_accept=0;h->response_length=h->response_sent=h->out_count=h->out_off=0;w->deadline=so_ws_clock()+(h->idle_ms<h->header_ms?h->idle_ms:h->header_ms);return so_num(PY3_SOBJ_BOOL,1);}
    if(HTTP("http_upgrade")&&n==1){
        if(h->phase!=1||h->remaining||h->response_started||!w->key[0]){so_ws_close_fd(w);return so_err("ConnectionError","invalid HTTP WebSocket upgrade");}
        if(!so_http_websocket_admit(w))return so_http_error(w,503,"WebSocket admission exceeded");
        if(!so_ws_upgrade(w)){so_ws_close_fd(w);return so_err("ConnectionError","HTTP WebSocket upgrade failed");}
        h->phase=2;h->websocket=1;h->auth_due=so_ws_clock()+8000;return so_http_nil();
    }
    return so_err("AttributeError","unknown HTTP wire operation");
    #undef HTTP
}
#endif
