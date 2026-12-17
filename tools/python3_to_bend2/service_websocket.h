/* Native RFC6455 server transport. Application policy remains in Bend.
 * The extended listener has a scheduler-driven receive/control pump, bounded
 * inbound queue, heartbeat, and explicit closing deadline. This implementation
 * is not a production-equivalence or continuous-runtime GC certificate. */
#ifndef PY3_SERVICE_WEBSOCKET_H
#define PY3_SERVICE_WEBSOCKET_H
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <strings.h>
#include <sys/uio.h>
#define SO_WS_LIMIT (2u*1024u*1024u+8192u)
#define SO_WS_HTTP_BODY_LIMIT 8192u
#define SO_WS_HEADERS 8192u
#define SO_WS_CONNECTIONS 32u
typedef struct SOHTTP SOHTTP;
static inline void so_http_free(SOHTTP *h);
static inline void so_tls_socket_free(void *ssl);
static inline ssize_t so_tls_socket_io(void *ssl, int mode, void *buf, size_t n);
typedef struct {SOHTTP *http;void *tls;int tls_handshake,tls_inspect,tls_observed,tls_response_pending;int fd,listener,upgraded,close_code,task_active;unsigned tasks;unsigned port,max_size;long long deadline,open_timeout_ms;size_t count,cap,frag_count,frag_cap;unsigned frag_op;unsigned char *buf,*frag;SORef sending;char path[2048],key[25],host[INET_ADDRSTRLEN];
    int outbound,extended,pump_running,closing,received_close,sent_close,received_first;
    int client_role,client_opening;size_t client_request_off,client_request_len;
    unsigned char *client_send;size_t client_send_len;unsigned control_close_code;
    char tls_peer_name[254];
    long long ping_ms,ping_due,pong_deadline,close_ms,close_due;
    unsigned ping_serial;unsigned char ping_payload[4],control[131];size_t control_len,control_off;
    unsigned close_wanted,control_op;unsigned char close_payload[125];size_t close_len;
    SORef queued[4],read_error;unsigned qhead,qcount;} SOWire;
/* Retain the source SSLContext as a named arena edge. */
static inline int so_tls_server_context_ready(SOValue *ctx);
static inline int so_tls_ws_attach(SOValue *ctx,SOWire *wire);
static unsigned so_ws_live=0;
static inline long long so_ws_clock(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))return -1;return (long long)t.tv_sec*1000+t.tv_nsec/1000000;}
static inline void so_ws_close_fd(SOWire *w){if(w&&w->fd>=0){if(w->tls){so_tls_socket_free(w->tls);w->tls=NULL;}w->tls_handshake=w->tls_inspect=w->tls_observed=0;close(w->fd);w->fd=-1;if(!w->listener&&!w->outbound&&so_ws_live)so_ws_live--;
    free(w->buf);free(w->frag);free(w->client_send);so_bytes-=w->cap+w->frag_cap+w->client_send_len;w->client_send=NULL;w->client_send_len=0;w->buf=w->frag=NULL;w->cap=w->frag_cap=w->count=w->frag_count=0;w->frag_op=0;w->sending=0;}}
static inline void so_ws_free(void *ptr){SOWire *w=ptr;if(w){so_ws_close_fd(w);so_http_free(w->http);so_bytes-=sizeof(*w);free(w);}}
static inline SOWire *so_ws_wire(SOValue *v){return v&&(v->kind==PY3_SOBJ_WS_SERVER||v->kind==PY3_SOBJ_WS_CONNECTION||v->kind==PY3_SOBJ_TCP_SOCKET)?v->transport:NULL;}
static inline SORef so_ws_handle(int fd,int listener,unsigned size,unsigned port){
    if(so_bytes+sizeof(SOWire)>SO_MAX_HEAP_BYTES){close(fd);return 0;}SOWire *w=calloc(1,sizeof(*w));if(!w){close(fd);return 0;}w->fd=fd;w->listener=listener;w->max_size=size;w->port=port;w->open_timeout_ms=8000;w->deadline=so_ws_clock()+w->open_timeout_ms;
    SORef r=so_new(listener?PY3_SOBJ_WS_SERVER:PY3_SOBJ_WS_CONNECTION);if(!r){close(fd);free(w);return 0;}so_get(r)->transport=w;so_bytes+=sizeof(*w);if(!listener)so_ws_live++;return r;
}
static inline SORef so_ws_listen_with_reuse(SORef *args,size_t n,int reuse_address){
    if(n!=5&&n!=7&&n!=9)return 0;long long open_ms=8000,ping_ms=0,close_ms=0;int extended=0;
    if(n>=7){SOValue *queue=so_get(args[5]),*timeout=so_get(args[6]);double t,im;
        if(!queue||queue->kind!=PY3_SOBJ_INT||queue->num!=4)return so_err("ValueError","native WebSocket laboratory requires max_queue=4");
        if(!timeout||!so_real_parts(timeout,&t,&im)||im||!isfinite(t)||t<=0||t>60)return so_err("ValueError","native WebSocket laboratory requires finite open_timeout in (0,60]");
        open_ms=(long long)ceil(t*1000);}
    if(n==9){SOValue *ping=so_get(args[7]),*close_timeout=so_get(args[8]);double t,im;
        if(ping->kind!=PY3_SOBJ_NONE){if(!so_real_parts(ping,&t,&im)||im||!isfinite(t)||t<=0||t>3600)return so_err("ValueError","invalid ping interval");ping_ms=(long long)ceil(t*1000);}
        if(!so_real_parts(close_timeout,&t,&im)||im||!isfinite(t)||t<0||t>60)return so_err("ValueError","invalid close timeout");close_ms=(long long)ceil(t*1000);
        extended=ping_ms||close_ms;}

    SOValue *host=so_get(args[0]),*port=so_get(args[1]),*size=so_get(args[2]);
    if(!so_is_text(host)||(strcmp(host->text,"127.0.0.1")&&(!extended||strcmp(host->text,"0.0.0.0")))||!so_is_number(port)||port->num<0||port->num>65535||!so_is_number(size)||size->num<1||size->num>SO_WS_LIMIT)return so_err("ValueError","native WebSocket laboratory requires loopback and max_size <= 2105344");
    int fd=socket(AF_INET,SOCK_STREAM|SOCK_NONBLOCK|SOCK_CLOEXEC,0);if(fd<0)return so_err("OSError","socket failed");
    /* HTTPServer.allow_reuse_address permits rebinding after TIME_WAIT,
     * not simultaneous listening. Do not enable SO_REUSEPORT. */
    if(reuse_address){int one=1;if(setsockopt(fd,SOL_SOCKET,SO_REUSEADDR,&one,sizeof one)){int error=errno;close(fd);char msg[96];snprintf(msg,sizeof msg,"listener SO_REUSEADDR failed (errno=%d)",error);return so_err("OSError",msg);}}
    struct sockaddr_in a={.sin_family=AF_INET,.sin_port=htons((unsigned short)port->num),.sin_addr={.s_addr=htonl(!strcmp(host->text,"0.0.0.0")?INADDR_ANY:INADDR_LOOPBACK)}};socklen_t len=sizeof(a);
    const char *stage=NULL;if(bind(fd,(struct sockaddr *)&a,sizeof a))stage="bind";else if(listen(fd,extended?128:32))stage="listen";else if(getsockname(fd,(struct sockaddr *)&a,&len))stage="getsockname";
    if(stage){int error=errno;close(fd);char msg[96];snprintf(msg,sizeof msg,"listener %s failed (errno=%d)",stage,error);return so_err("OSError",msg);}
    SORef r=so_ws_handle(fd,1,(unsigned)size->num,ntohs(a.sin_port));SOValue *v=so_get(r);if(!v)return 0;SOWire *wire=v->transport;wire->open_timeout_ms=open_ms;wire->extended=extended;wire->ping_ms=ping_ms;wire->close_ms=close_ms;snprintf(wire->host,sizeof wire->host,"%s",host->text);
    if(!so_add(v,0,args[3])||!so_add(v,0,args[4])){so_ws_close_fd(v->transport);return 0;}return r;
}
static inline SORef so_ws_listen(SORef *args,size_t n){return so_ws_listen_with_reuse(args,n,0);}
static inline SORef so_ws_listen_tls(SORef *args){
    SOValue *ctx=so_get(args[9]);
    if(!ctx||ctx->kind!=PY3_SOBJ_TLS_CONTEXT||ctx->num!=17)return so_err("TypeError","server SSLContext required for secure WebSocket listener");
    if(!so_tls_server_context_ready(ctx))return so_err("SSLError","server TLS identity unavailable");
    SORef r=so_ws_listen(args,9);SOValue *server=so_get(r);SOWire *w=so_ws_wire(server);
    if(!w)return r;
    if(!so_put_name(server,"__so_ws_tls_context",args[9])){so_ws_close_fd(w);return 0;}
    return r;
}
/* 0=pending, -1=end/error, 1=data. Buffer contains only bounded bytes. */
static inline int so_ws_grow(unsigned char **buf,size_t *cap,size_t need,size_t limit){
    if(need>*cap){if(need>limit)return 0;size_t next=*cap?*cap:4096;while(next<need){if(next>limit/2){next=limit;break;}next*=2;}if(next>limit)next=limit;
        if(next<need||next-*cap>SO_MAX_HEAP_BYTES-so_bytes)return 0;unsigned char *p=realloc(*buf,next);if(!p)return 0;so_bytes+=next-*cap;*buf=p;*cap=next;}return 1;
}
static inline ssize_t so_ws_read_io(SOWire *w,void *p,size_t n){
    if(w->tls&&!w->tls_handshake){errno=EAGAIN;return -1;}
    return w->tls?so_tls_socket_io(w->tls,1,p,n):recv(w->fd,p,n,MSG_DONTWAIT);
}
static inline ssize_t so_ws_write_io(SOWire *w,const void *p,size_t n){
    if(w->tls&&!w->tls_handshake){errno=EAGAIN;return -1;}
    return w->tls?so_tls_socket_io(w->tls,2,(void*)p,n):send(w->fd,p,n,MSG_DONTWAIT|MSG_NOSIGNAL);
}
static inline int so_ws_random(unsigned char *p,int n){
    int (*random_)(unsigned char *,int)=(void*)py3_p256_symbol("RAND_bytes");
    return random_&&random_(p,n)==1;
}
static inline int so_ws_fill(SOWire *w){
    if(w->fd<0)return -1;size_t limit=SO_WS_HEADERS+(size_t)w->max_size+14;
    if(w->count==w->cap&&!so_ws_grow(&w->buf,&w->cap,w->count+1,limit))return -1;
    ssize_t n=so_ws_read_io(w,w->buf+w->count,w->cap-w->count);
    if(n>0){w->count+=(size_t)n;return 1;}if(n<0&&(errno==EAGAIN||errno==EWOULDBLOCK||errno==EINTR))return 0;return -1;
}
static inline int so_ws_write(SOWire *w,const void *p,size_t n){
    if(w->fd<0||w->sending)return 0;
    ssize_t sent=so_ws_write_io(w,p,n);if(sent<0||(size_t)sent!=n){so_ws_close_fd(w);return 0;}return 1;
}
static inline size_t so_ws_header(unsigned char *buf,unsigned op,size_t n){
    buf[0]=0x80|op;if(n<126){buf[1]=(unsigned char)n;return 2;}if(n<=65535){buf[1]=126;buf[2]=(unsigned char)(n>>8);buf[3]=(unsigned char)n;return 4;}
    buf[1]=127;uint64_t len=n;for(unsigned i=0;i<8;i++)buf[2+i]=(unsigned char)(len>>(56-8*i));return 10;
}
/* The role determines masking. A fresh cryptographic mask is generated once
 * per client frame; retries retain the encoded bytes. */
static inline size_t so_ws_encode_frame(SOWire *w,unsigned char *buf,unsigned op,const unsigned char *p,size_t n){
    size_t h=so_ws_header(buf,op,n);
    if(w->client_role){buf[1]|=128;if(!so_ws_random(buf+h,4))return 0;
        for(size_t i=0;i<n;i++)buf[h+4+i]=p[i]^buf[h+i%4];return h+4+n;}
    if(n)memcpy(buf+h,p,n);return h+n;
}
static inline int so_ws_frame(SOWire *w,unsigned op,const unsigned char *p,size_t n){
    if(n>SO_WS_LIMIT||(op>=8&&n>125)||w->sending||n+14>SO_MAX_HEAP_BYTES-so_bytes)return 0;
    unsigned char *buf=malloc(n+14);if(!buf)return 0;size_t count=so_ws_encode_frame(w,buf,op,p,n);
    int ok=count&&so_ws_write(w,buf,count);free(buf);return ok;
}
static inline int so_ws_control(SOWire *w,unsigned op,const unsigned char *data,size_t n){
    if(w->control_len||n>125)return 0;size_t count=so_ws_encode_frame(w,w->control,op,data,n);if(!count)return 0;
    w->control_len=count;w->control_off=0;w->control_op=op;w->control_close_code=op==8?(n>=2?((unsigned)data[0]<<8)|data[1]:1005):0;return 1;}
/* 1 complete, 0 pending, -1 failed. Caller checks whether a data frame has
 * started before emitting a control frame; no interleaved wire writes. */
static inline int so_ws_flush_control(SOWire *w){
    if(!w->control_len)return 1;if(w->fd<0)return -1;
    ssize_t n=so_ws_write_io(w,w->control+w->control_off,w->control_len-w->control_off);
    if(n<0&&(errno==EAGAIN||errno==EWOULDBLOCK||errno==EINTR))return 0;
    if(n<=0){so_ws_close_fd(w);return -1;}w->control_off+=(size_t)n;if(w->control_off<w->control_len)return 0;
    if(w->control_op==8){w->sent_close=w->control_close_code;if(w->received_close)so_ws_close_fd(w);}
    if(w->control_op==9)w->pong_deadline=so_ws_clock()+20000;
    w->control_off=w->control_len=0;w->control_op=0;return 1;}
static inline int so_ws_can_control(SOWire *w){SOValue *op=so_get(w->sending);return !op||(!op->cursor&&!op->exhausted);}
static inline void so_ws_begin_close(SOWire *w,unsigned code,const char *reason){
    if(w->closing||w->fd<0)return;w->closing=1;w->close_due=so_ws_clock()+w->close_ms;w->close_wanted=1;
    size_t n=strlen(reason);if(n>123)n=123;w->close_payload[0]=(unsigned char)(code>>8);w->close_payload[1]=(unsigned char)code;if(n)memcpy(w->close_payload+2,reason,n);w->close_len=n+2;}
/* Each send has a distinct handle, even if two sends share a Python value.
 * Retain both the connection and message in the operation's edges. */
static inline SORef so_ws_send_begin(SORef conn,SORef message){
    SOWire *w=so_ws_wire(so_get(conn));SOValue *v=so_get(message);if(!w||w->listener||!w->upgraded||w->fd<0||w->closing)return so_err("ConnectionClosed","closed connection");
    if(!v||(!(w->client_role?so_text_value(v):so_is_text(v))&&v->kind!=PY3_SOBJ_BYTES))return so_err("TypeError","send requires str or bytes");
    size_t n=v->kind==PY3_SOBJ_BYTES?(size_t)v->num:so_text_size(v);if(n>w->max_size)return so_err("ConnectionClosedError","send outside bounded transport");
    if(w->sending)return so_err("RuntimeError","concurrent send not supported");SORef r=so_new(PY3_SOBJ_WS_SEND);SOValue *x=so_get(r);if(!x||!so_add(x,0,conn)||!so_add(x,0,message))return 0;
    if(w->client_role||w->tls){if(n+14>SO_MAX_HEAP_BYTES-so_bytes)return so_err("OverflowError","encoded send outside native heap bound");
        unsigned char *encoded=malloc(n+14);if(!encoded)return 0;size_t k=so_ws_encode_frame(w,encoded,v->kind==PY3_SOBJ_BYTES?2:1,(unsigned char*)v->text,n);
        if(!k){free(encoded);return so_err("OSError","client masking failed");}w->client_send=encoded;w->client_send_len=n+14;so_bytes+=n+14;/* actual wire length */x->num=(long long)k;}
    w->sending=r;return r;
}
static inline SORef so_ws_send_poll(SORef operation,int *pending){
    SOValue *x=so_get(operation);if(!x||x->kind!=PY3_SOBJ_WS_SEND||x->count!=2)return so_err("TypeError","invalid send operation");
    SOWire *w=so_ws_wire(so_get(x->items[0].v));SOValue *v=so_get(x->items[1].v);if(!w||w->fd<0||w->sending!=operation)return so_err("ConnectionClosed","closed connection");
    size_t n=v->kind==PY3_SOBJ_BYTES?(size_t)v->num:so_text_size(v);unsigned char header[10];size_t h=so_ws_header(header,v->kind==PY3_SOBJ_BYTES?2:1,n),off=x->cursor;
    if(w->extended&&!off&&!x->exhausted&&w->control_len){int flushed=so_ws_flush_control(w);if(flushed<0||w->fd<0)return so_err("ConnectionClosed","closed connection");if(!flushed){*pending=1;return 0;}}
    if(w->extended&&!off&&!x->exhausted&&w->closing){w->sending=0;free(w->client_send);so_bytes-=w->client_send_len;w->client_send=NULL;w->client_send_len=0;return so_err("ConnectionClosed","closing connection");}
    if(w->client_role||w->tls){size_t total=(size_t)x->num;if(!w->client_send||off>=total)return so_err("RuntimeError","invalid client send state");
        /* SSL_write retry must retain the identical encoded frame, even
         * when no bytes have been reported as written. Never use raw sendmsg for TLS. */
        if(w->tls)x->exhausted=1;
        ssize_t sent=so_ws_write_io(w,w->client_send+off,total-off);
        if(sent<0&&(errno==EAGAIN||errno==EWOULDBLOCK||errno==EINTR)){*pending=1;return 0;}
        if(sent<=0){so_ws_close_fd(w);return so_err("ConnectionClosedError","send failed");}
        x->cursor+=(size_t)sent;if(x->cursor<total){*pending=1;return 0;}free(w->client_send);so_bytes-=w->client_send_len;w->client_send=NULL;w->client_send_len=0;w->sending=0;return so_new(PY3_SOBJ_NONE);}

    struct iovec vec[2];size_t count=0;if(off<h){vec[count++]=(struct iovec){header+off,h-off};off=0;}else off-=h;if(off<n)vec[count++]=(struct iovec){v->text+off,n-off};
    struct msghdr msg={.msg_iov=vec,.msg_iovlen=count};ssize_t sent=sendmsg(w->fd,&msg,MSG_DONTWAIT|MSG_NOSIGNAL);
    if(sent<0&&(errno==EAGAIN||errno==EWOULDBLOCK||errno==EINTR)){*pending=1;return 0;}if(sent<=0){so_ws_close_fd(w);return so_err("ConnectionClosedError","send failed");}
    x->cursor+=(size_t)sent;if(x->cursor<h+n){*pending=1;return 0;}w->sending=0;return so_new(PY3_SOBJ_NONE);
}
static inline int so_ws_token(const char *p,const char *needle){size_t n=strlen(needle);while(*p){while(*p==' '||*p=='\t'||*p==',')p++;const char *q=p;while(*q&&*q!=',')q++;const char *end=q;while(end>p&&(end[-1]==' '||end[-1]=='\t'))end--;if((size_t)(end-p)==n&&!strncasecmp(p,needle,n))return 1;p=q;}return 0;}
static inline int so_ws_key(const char *s){
    if(strlen(s)!=24||s[22]!='='||s[23]!='=')return 0;
    const char *alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    for(int i=0;i<22;i++)if(!strchr(alphabet,s[i]))return 0;
    return strchr("AQgw",s[21])!=NULL;
}
static inline int so_ws_http_parse(SOWire *w){
    size_t e=0;for(size_t i=3;i<w->count;i++)if(!memcmp(w->buf+i-3,"\r\n\r\n",4)){e=i+1;break;}
    if(!e)return w->count>=SO_WS_HEADERS?-1:0;if(e>SO_WS_HEADERS)return -1;
    for(size_t i=0;i<e;i++)if((w->buf[i]<32&&w->buf[i]!='\r'&&w->buf[i]!='\n'&&w->buf[i]!='\t')||w->buf[i]>=127)return -1;
    char text[SO_WS_HEADERS+1];memcpy(text,w->buf,e);text[e]=0;
    char *line=strstr(text,"\r\n");if(!line)return -1;*line=0;
    if(strncmp(text,"GET ",4))return -1;char *path=text+4,*space=strchr(path,' ');if(!space||strcmp(space," HTTP/1.1"))return -1;*space=0;
    if(*path!='/'||strlen(path)>=sizeof(w->path))return -1;for(char *p=path;*p;p++)if((unsigned char)*p<=32)return -1;strcpy(w->path,path);
    int upgrade=0,connection=0,version=0,key=0,host=0;char *p=line+2;
    while(*p){line=strstr(p,"\r\n");if(!line)return -1;*line=0;if(!*p)break;char *colon=strchr(p,':');if(!colon||colon==p)return -1;*colon=0;for(char *q=p;*q;q++)if(!isalnum((unsigned char)*q)&&*q!='-')return -1;
        char *v=colon+1;while(*v==' '||*v=='\t')v++;char *end=v+strlen(v);while(end>v&&(end[-1]==' '||end[-1]=='\t'))*--end=0;
        if(!strcasecmp(p,"Host")){if(host++||!*v)return -1;}
        else if(!strcasecmp(p,"Upgrade")){if(upgrade||!so_ws_token(v,"websocket"))return -1;upgrade=1;}
        else if(!strcasecmp(p,"Connection")){if(so_ws_token(v,"upgrade"))connection=1;}
        else if(!strcasecmp(p,"Sec-WebSocket-Version")){if(version||strcmp(v,"13"))return -1;version=1;}
        else if(!strcasecmp(p,"Sec-WebSocket-Key")){if(key||!so_ws_key(v))return -1;strcpy(w->key,v);key=1;}
        else if(!strcasecmp(p,"Content-Length")&&strcmp(v,"0"))return -1;
        else if(!strcasecmp(p,"Transfer-Encoding"))return -1;
        p=line+2;
    }
    if(host!=1)return -1;if(!(upgrade&&connection&&version&&key))w->key[0]=0;
    memmove(w->buf,w->buf+e,w->count-e);w->count-=e;return 1;
}
static inline int so_ws_accept_key(SOWire *w,char b64[29]){
    if(!w->key[0])return 0;char input[61];unsigned char hash[20];
    snprintf(input,sizeof input,"%s258EAFA5-E914-47DA-95CA-C5AB0DC85B11",w->key);
    unsigned char *(*sha)(const unsigned char *,size_t,unsigned char *)=(void *)py3_p256_symbol("SHA1");int (*encode)(unsigned char *,const unsigned char *,int)=(void *)py3_p256_symbol("EVP_EncodeBlock");
    if(!sha||!encode||!sha((unsigned char *)input,strlen(input),hash)||encode((unsigned char *)b64,hash,20)!=28)return 0;b64[28]=0;return 1;
}
/* Client handshake: validate the exact challenge, reject unnegotiated
 * extensions and subprotocols, and retain bytes following the header. */
static inline int so_ws_client_response(SOWire *w){
    size_t end=0;for(size_t i=3;i<w->count;i++)if(!memcmp(w->buf+i-3,"\r\n\r\n",4)){end=i+1;break;}
    if(!end)return w->count>=SO_WS_HEADERS?-1:0;if(end>SO_WS_HEADERS)return -1;
    for(size_t i=0;i<end;i++){unsigned c=w->buf[i];if((c<32&&c!='\r'&&c!='\n'&&c!='\t')||c>=127)return -1;}
    char text[SO_WS_HEADERS+1],expected[29];if(!so_ws_accept_key(w,expected))return -1;
    memcpy(text,w->buf,end);text[end]=0;char *line=strstr(text,"\r\n");if(!line)return -1;*line=0;
    if(strncmp(text,"HTTP/1.1 101",12)||(text[12]&&text[12]!=' '))return -1;
    int upgrade=0,connection=0,accept=0;char *p=line+2;
    while(*p){line=strstr(p,"\r\n");if(!line)return -1;*line=0;if(!*p)break;
        char *colon=strchr(p,':');if(!colon||colon==p)return -1;*colon=0;
        for(char *q=p;*q;q++)if(!isalnum((unsigned char)*q)&&*q!='-')return -1;
        char *v=colon+1;while(*v==' '||*v=='\t')v++;char *tail=v+strlen(v);while(tail>v&&(tail[-1]==' '||tail[-1]=='\t'))*--tail=0;
        if(!strcasecmp(p,"Upgrade")){if(upgrade++||strcasecmp(v,"websocket"))return -1;}
        else if(!strcasecmp(p,"Connection")){if(so_ws_token(v,"upgrade"))connection=1;}
        else if(!strcasecmp(p,"Sec-WebSocket-Accept")){if(accept++||strcmp(v,expected))return -1;}
        else if(!strcasecmp(p,"Sec-WebSocket-Extensions")||!strcasecmp(p,"Sec-WebSocket-Protocol")||!strcasecmp(p,"Transfer-Encoding")||!strcasecmp(p,"Content-Length"))return -1;
        p=line+2;
    }
    if(upgrade!=1||!connection||accept!=1)return -1;
    memmove(w->buf,w->buf+end,w->count-end);w->count-=end;return 1;
}
static inline int so_ws_upgrade(SOWire *w){
    char b64[29],response[256];if(!so_ws_accept_key(w,b64))return 0;
    int n=snprintf(response,sizeof response,"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n",b64);
    if(n<0||!so_ws_write(w,response,(size_t)n))return 0;w->upgraded=1;w->ping_due=so_ws_clock()+w->ping_ms;return 1;
}
static inline void so_ws_end(SOWire *w,unsigned code,const char *reason){
    if(w->fd>=0&&w->upgraded){unsigned char b[125];size_t n=strlen(reason);if(n>123)n=123;b[0]=(unsigned char)(code>>8);b[1]=(unsigned char)code;memcpy(b+2,reason,n);so_ws_frame(w,8,b,n+2);}w->close_code=(int)code;so_ws_close_fd(w);
}
static inline int so_ws_ascii(const unsigned char *p,size_t n){for(size_t i=0;i<n;i++)if(!p[i]||p[i]>127)return 0;return 1;}
static inline SORef so_ws_fail(SOWire *w,unsigned code,const char *reason){so_ws_end(w,code,reason);return so_err("ConnectionClosedError",reason);}
static inline SORef so_ws_read(SOWire *w,int *pending){
    *pending=0;if(!w||w->fd<0||!w->upgraded)return so_err("ConnectionClosed","closed connection");
    int state=so_ws_fill(w);
    if(w->count<2){if(state<0){so_ws_close_fd(w);return so_err("ConnectionClosed","closed connection");}*pending=1;return 0;}
    unsigned a=w->buf[0],b=w->buf[1],op=a&15,fin=a>>7;uint64_t length=b&127;size_t h=2;
    if((a&0x70)||((!!(b&128))==w->client_role)||!(op==0||op==1||op==2||op==8||op==9||op==10)||(op>=8&&(!fin||length>125)))return so_ws_fail(w,1002,"invalid frame");
    if(length==126||length==127){h=length==126?4:10;if(w->count<h){if(state<0)return so_ws_fail(w,1002,"truncated frame");*pending=1;return 0;}
        length=0;for(size_t i=2;i<h;i++)length=(length<<8)|w->buf[i];if((h==4&&length<126)||(h==10&&(length<=65535||length>>63)))return so_ws_fail(w,1002,"noncanonical length");}
    if(op<8&&length>w->max_size)return so_ws_fail(w,1009,"frame too large");size_t n=(size_t)length;
    if((op==0&&!w->frag_op)||(op>0&&op<8&&w->frag_op))return so_ws_fail(w,1002,"invalid continuation");
    if(op<8&&n>w->max_size-w->frag_count)return so_ws_fail(w,1009,"message too large");
    size_t mask_len=w->client_role?0:4;
    if(w->count<h+mask_len+n){if(state<0)return so_ws_fail(w,1002,"truncated frame");*pending=1;return 0;}
    unsigned char *data=w->buf+h+mask_len;if(mask_len)for(size_t i=0;i<n;i++)data[i]^=w->buf[h+i%4];
    if(op==8){unsigned code=n>=2?((unsigned)data[0]<<8)|data[1]:1000;if(n==1||code<1000||code>=5000||code==1004||code==1005||code==1006||code==1015)return so_ws_fail(w,1002,"invalid close");if(w->extended){w->received_close=n>=2?(int)code:1005;w->received_first=!w->sent_close;w->close_code=w->received_close;
            if(!w->closing){w->closing=1;w->close_due=so_ws_clock()+w->close_ms;}
            if(w->sent_close)so_ws_close_fd(w);else if(!w->close_wanted&&w->control_op!=8){w->close_wanted=1;w->close_len=n;if(n)memcpy(w->close_payload,data,n);}
            if(w->fd>=0){size_t used=h+mask_len+n;memmove(w->buf,w->buf+used,w->count-used);w->count-=used;}}
        else so_ws_end(w,code,"");return so_err(code==1000||code==1001?"ConnectionClosedOK":"ConnectionClosedError","peer closed");}
    if(op>=8){if(op==10&&w->extended&&w->pong_deadline&&n==sizeof(w->ping_payload)&&!memcmp(data,w->ping_payload,n)){w->pong_deadline=0;w->ping_due=so_ws_clock()+w->ping_ms;}
        if(op==9&&!(w->extended?so_ws_control(w,10,data,n):so_ws_frame(w,10,data,n))){so_ws_close_fd(w);return so_err("ConnectionClosed","pong failed");}memmove(w->buf,w->buf+h+mask_len+n,w->count-h-mask_len-n);w->count-=h+mask_len+n;*pending=1;return 0;}
    if(!fin||op==0){if(op)w->frag_op=op;if(!so_ws_grow(&w->frag,&w->frag_cap,w->frag_count+n,w->max_size))return so_ws_fail(w,1011,"message allocation failed");
        if(n)memcpy(w->frag+w->frag_count,data,n);w->frag_count+=n;if(fin){data=w->frag;n=w->frag_count;op=w->frag_op;}else{memmove(w->buf,w->buf+h+mask_len+n,w->count-h-mask_len-n);w->count-=h+mask_len+n;*pending=1;return 0;}}
    SORef result=0;if(op==2)result=so_bytes_new(n?data:(unsigned char *)"",n);else if(w->client_role){result=so_utf8_decode((const char*)data,n,0);if(!result||so_get(result)->kind==PY3_SOBJ_ERROR)return so_ws_fail(w,1007,"invalid UTF-8 text");}else if(n&&!so_ws_ascii(data,n))return so_ws_fail(w,1007,"text outside ASCII domain");else{char *text=malloc(n+1);if(text){if(n)memcpy(text,data,n);text[n]=0;result=so_text(PY3_SOBJ_STR,text);free(text);}}
    size_t used=h+mask_len+(size_t)length;memmove(w->buf,w->buf+used,w->count-used);w->count-=used;
    free(w->frag);so_bytes-=w->frag_cap;w->frag=NULL;w->frag_cap=w->frag_count=0;w->frag_op=0;if(!result)return so_ws_fail(w,1011,"message allocation failed");return result;
}
/* Receive pump runs independently of application callback and owns the
 * inbound message queue. The arena guard serializes all socket primitives.
 * Full queue applies backpressure; no unlimited data buffering. */
static inline SORef so_ws_pump_poll(SOWire *w,int *pending){
    if(!w||!w->extended)return so_err("TypeError","expected extended connection");*pending=0;
    if(w->fd<0)return so_new(PY3_SOBJ_NONE);long long now=so_ws_clock();
    if(w->closing&&now>=w->close_due){if(!w->received_close)w->close_code=1006;so_ws_close_fd(w);return so_new(PY3_SOBJ_NONE);}
    if(!w->closing&&w->pong_deadline&&now>=w->pong_deadline){so_ws_begin_close(w,1011,"keepalive ping timeout");}
    if(so_ws_can_control(w)){
        if(w->control_len){int result=so_ws_flush_control(w);if(result<0||w->fd<0)return so_new(PY3_SOBJ_NONE);if(!result){*pending=1;return 0;}}
        if(w->close_wanted&&!w->sent_close){if(!so_ws_control(w,8,w->close_payload,w->close_len))return 0;w->close_wanted=0;}
        else if(!w->closing&&w->ping_ms&&!w->pong_deadline&&now>=w->ping_due){unsigned seq=++w->ping_serial;for(unsigned i=0;i<4;i++)w->ping_payload[i]=(unsigned char)(seq>>(24-8*i));if(!so_ws_control(w,9,w->ping_payload,4))return 0;}
        if(w->control_len){int result=so_ws_flush_control(w);if(result<0||w->fd<0)return so_new(PY3_SOBJ_NONE);if(!result){*pending=1;return 0;}}
    }
    if(w->tls&&!so_ws_can_control(w)){*pending=1;return 0;}
    if(!w->control_len&&!w->received_close&&(w->closing||w->qcount<4)){
        int wait=0;SORef value=so_ws_read(w,&wait);if(!wait){SOValue *v=so_get(value);if(!v){so_ws_close_fd(w);return 0;}
            if(v->kind==PY3_SOBJ_ERROR){w->read_error=value;if(w->fd<0){if(!w->close_code)w->close_code=1006;return so_new(PY3_SOBJ_NONE);}}
            else if(!w->closing){w->queued[(w->qhead+w->qcount)%4]=value;w->qcount++;}}}
    *pending=1;return 0;}
#include "service_http.h"
/* Transfer an already connected TCP/TLS socket into the WebSocket protocol.
 * This is the internal connected-socket primitive, not URI/DNS or public
 * websockets.sync.client.connect lowering. No insecure TLS mode is admitted. */
static inline SORef so_ws_client_begin(SOValue *sock,SOValue *host,SOValue *path,SOValue *size,SOValue *secure){
    SOWire *w=so_ws_wire(sock);SOHTTP *h=w?w->http:NULL;
    if(!sock||sock->kind!=PY3_SOBJ_TCP_SOCKET||!h||!h->raw_client||w->fd<0||h->connect_pending||h->raw_read_active||h->raw_send_active||w->tls_response_pending||w->count||!secure||secure->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","idle connected TCP socket required");
    if(!so_is_text(host)||!so_is_text(path)||!size||size->kind!=PY3_SOBJ_INT||size->num<=0||size->num>SO_WS_LIMIT||h->timeout_ms<=0)return so_err("ValueError","invalid WebSocket upgrade arguments");
    if(!!secure->num!=!!w->tls||(w->tls&&(!w->tls_handshake||w->tls_inspect||strcmp(host->text,w->tls_peer_name)))||(!w->tls&&strcmp(host->text,w->host)))return so_err("ValueError","WebSocket socket security or host mismatch");
    if(!*host->text||strlen(host->text)>253||strspn(host->text,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")!=strlen(host->text)||path->text[0]!='/'||strlen(path->text)>=sizeof(w->path)||so_text_size(path)!=strlen(path->text)||so_text_size(host)!=strlen(host->text))return so_err("ValueError","invalid WebSocket host or path");
    for(const unsigned char *p=(unsigned char*)path->text;*p;p++)if(*p<=32||*p>=127||*p=='#')return so_err("ValueError","invalid WebSocket request target");
    unsigned char key[16];int (*encode)(unsigned char *,const unsigned char *,int)=(void*)py3_p256_symbol("EVP_EncodeBlock");
    if(!encode||!so_ws_random(key,16)||encode((unsigned char*)w->key,key,16)!=24)return so_err("OSError","WebSocket challenge generation failed");w->key[24]=0;
    char req[4096];int n=snprintf(req,sizeof req,"GET %s HTTP/1.1\r\nHost: %s:%u\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n",path->text,host->text,w->port,w->key);
    if(n<=0||(size_t)n>=sizeof req||!so_ws_grow(&w->buf,&w->cap,(size_t)n,SO_WS_HEADERS))return so_err("ValueError","WebSocket request exceeds bounds");
    SORef r=so_new(PY3_SOBJ_WS_CONNECTION);SOValue *out=so_get(r);if(!out)return 0;
    memcpy(w->buf,req,(size_t)n);w->client_request_len=(size_t)n;w->client_request_off=0;w->client_role=1;w->client_opening=1;w->max_size=(unsigned)size->num;w->deadline=so_ws_clock()+h->timeout_ms;
    sock->transport=NULL;out->transport=w;so_http_free(w->http);w->http=NULL;return r;
}
static inline SORef so_ws_client_poll(SOValue *v,int *pending){
    SOWire *w=so_ws_wire(v);if(!w||!w->client_role||w->fd<0)return so_err("InvalidHandshake","client connection closed");
    if(w->upgraded)return v->identity;if(!w->client_opening)return so_err("InvalidHandshake","client handshake not started");
    if(so_ws_clock()>=w->deadline){so_ws_close_fd(w);return so_err("TimeoutError","WebSocket opening handshake timed out");}
    if(w->client_request_off<w->client_request_len){ssize_t n=so_ws_write_io(w,w->buf+w->client_request_off,w->client_request_len-w->client_request_off);
        if(n<0&&(errno==EAGAIN||errno==EWOULDBLOCK||errno==EINTR)){*pending=1;return 0;}
        if(n<=0){so_ws_close_fd(w);return so_err("InvalidHandshake","WebSocket opening request failed");}
        w->client_request_off+=(size_t)n;if(w->client_request_off<w->client_request_len){*pending=1;return 0;}}
    int state=so_ws_fill(w),parsed=so_ws_client_response(w);
    if(parsed==1){w->client_opening=0;w->upgraded=1;return v->identity;}
    if(parsed<0||state<0){so_ws_close_fd(w);return so_err("InvalidHandshake","invalid WebSocket opening response");}*pending=1;return 0;
}
static inline SORef so_ws_dispatch(const char *cmd,SORef *args,size_t n,int *handled,int *pending){
    *handled=1;*pending=0;SOValue *x=n?so_get(args[0]):NULL,*y=n>1?so_get(args[1]):NULL;SOWire *w=so_ws_wire(x);
    if(!strcmp(cmd,"ws_client_begin")&&n==5)return so_ws_client_begin(x,y,so_get(args[2]),so_get(args[3]),so_get(args[4]));
    if(!strcmp(cmd,"ws_client_poll")&&n==1)return so_ws_client_poll(x,pending);
    if(x&&x->kind==PY3_SOBJ_TCP_SOCKET){*handled=0;return 0;}
    #define WS(s) (!strcmp(cmd,s))
    if(WS("ws_send_begin")&&n==2)return so_ws_send_begin(args[0],args[1]);
    if(WS("ws_send_poll")&&n==1)return so_ws_send_poll(args[0],pending);
    if(WS("ws_listen")&&n==5)return so_ws_listen(args,n);
    if(WS("ws_listen_configured")&&n==7)return so_ws_listen(args,n);
    if(WS("ws_listen_extended")&&n==9)return so_ws_listen(args,n);
    if(WS("ws_listen_tls")&&n==10)return so_ws_listen_tls(args);
    if((WS("ws_task_begin")||WS("ws_task_done"))&&n==1&&w&&!w->listener){SOWire *owner=so_ws_wire(so_get(x->items[2].v));if(!owner||!owner->listener)return 0;
        if(WS("ws_task_begin")){if(w->task_active)return w->http&&w->http->linked?so_err("RuntimeError","connection task already started"):0;if(w->http&&w->http->linked&&w->fd<0)return so_err("RuntimeError","connection socket closed");SOValue *cb=so_get(x->items[0].v);if(cb&&cb->kind==PY3_SOBJ_CALLBACK){SORef context=so_new_task_context(cb->items[0].v);if(!context||!so_put_name(x,"__so_task_context",context))return 0;}w->task_active=1;owner->tasks++;so_active_tasks++;}
        else {if(!w->task_active||!owner->tasks||!so_active_tasks)return 0;so_thread_transport_done(so_named(x,"__so_task_context"));w->task_active=0;owner->tasks--;so_active_tasks--;}
        return so_new(PY3_SOBJ_NONE);}
    if(WS("ws_deadline")&&n==1){if(x->kind==PY3_SOBJ_NONE)return so_num(PY3_SOBJ_INT,-1);double r,im;if(!so_real_parts(x,&r,&im)||im||r<0||r>86400)return so_err("ValueError","invalid recv timeout");return so_num(PY3_SOBJ_INT,so_ws_clock()+(long long)ceil(r*1000));}
    if(!w){*handled=0;return 0;}
    if(WS("ws_shutdown")&&n==1){so_ws_close_fd(w);return so_new(PY3_SOBJ_NONE);}
    if(w->listener){
        if(WS("ws_drain_poll")&&n==1){if(w->tasks){*pending=1;return 0;}return so_new(PY3_SOBJ_NONE);}
        if(WS("attr:socket")&&n==1)return args[0];
        if(WS("ws_sockname")&&n==1){SORef r=so_new(PY3_SOBJ_TUPLE);return so_add(so_get(r),0,so_text(PY3_SOBJ_STR,w->host))&&so_add(so_get(r),0,so_num(PY3_SOBJ_INT,w->port))?r:0;}
        if(WS("ws_accept_poll")&&n==1){if(w->fd<0||(w->http&&w->http->raw_server&&w->http->raw_stopping))return so_new(PY3_SOBJ_NONE);if(w->http)return so_http_accept(args[0],w,pending);if(so_ws_live>=(w->extended?128u:SO_WS_CONNECTIONS)){*pending=1;return 0;}
            int fd=accept(w->fd,NULL,NULL);if(fd<0){if(errno==EAGAIN||errno==EWOULDBLOCK||errno==EINTR){*pending=1;return 0;}return so_err("OSError","accept failed");}
            if(fcntl(fd,F_SETFL,O_NONBLOCK)||fcntl(fd,F_SETFD,FD_CLOEXEC)){close(fd);return so_err("OSError","accepted socket setup failed");}
            SORef r=so_ws_handle(fd,0,w->max_size,w->port);SOValue *v=so_get(r);if(!v)return 0;SOWire *child=so_ws_wire(v);child->open_timeout_ms=w->open_timeout_ms;child->extended=w->extended;child->ping_ms=w->ping_ms;child->close_ms=w->close_ms;child->deadline=so_ws_clock()+child->open_timeout_ms;
            SORef tls=so_named(x,"__so_ws_tls_context");
            if(tls&&!so_tls_ws_attach(so_get(tls),child)){so_ws_close_fd(child);return so_err("SSLError","accepted TLS socket setup failed");}
            if(!so_add(v,0,x->items[0].v)||!so_add(v,0,x->items[1].v)||!so_add(v,0,args[0])){so_ws_close_fd(child);return 0;}return r;}
    }else{
        if(WS("ws_pump_begin")&&n==1){if(w->extended){if(w->pump_running)return 0;w->pump_running=1;so_active_pumps++;}return so_num(PY3_SOBJ_BOOL,w->extended);}
        if(WS("ws_pump_poll")&&n==1)return so_ws_pump_poll(w,pending);
        if(WS("ws_pump_done")&&n==1){if(!w->pump_running||!so_active_pumps)return 0;w->pump_running=0;so_active_pumps--;return so_new(PY3_SOBJ_NONE);}
        if(WS("ws_pump_join")&&n==1){if(w->pump_running){*pending=1;return 0;}return so_new(PY3_SOBJ_NONE);}
        if(WS("ws_close_poll")&&n==1){if(w->fd>=0){*pending=1;return 0;}return so_new(PY3_SOBJ_NONE);}
        if(WS("ws_context")&&n==1){SORef context=so_named(x,"__so_task_context");return context?context:so_err("RuntimeError","missing connection task context");}
        if(WS("ws_handler")&&n==1)return x->items[0].v;
        if(WS("ws_http_handler")&&n==1)return x->items[1].v;
        if(WS("ws_request_poll")&&n==1){if(w->fd<0)return so_err("ConnectionClosed","closed connection");if(so_ws_clock()>=w->deadline){so_ws_close_fd(w);return so_err("ConnectionClosedError","opening handshake timed out");}
            /* Absolute opening deadline covers both TLS and HTTP upgrade. */
            if(w->tls&&!w->tls_handshake){
                if(so_tls_socket_io(w->tls,3,NULL,0)!=1){if(errno==EAGAIN){*pending=1;return 0;}so_ws_close_fd(w);return so_err("ConnectionClosedError","TLS opening handshake failed");}
                w->tls_handshake=1;
            }
            int state=so_ws_fill(w),parsed=so_ws_http_parse(w);
            if(parsed==0&&state>=0&&so_ws_clock()<w->deadline){*pending=1;return 0;}if(parsed!=1){so_ws_close_fd(w);return so_err("ConnectionClosedError","invalid or incomplete request");}
            SORef r=so_new(PY3_SOBJ_OBJECT);if(!r||!so_put_name(so_get(r),"path",so_text(PY3_SOBJ_STR,w->path))||!so_put_name(x,"request",r))return 0;return r;}
        if(WS("attr:request")&&n==1){SORef r=so_named(x,"request");return r?r:so_err("AttributeError","missing request");}
        if(WS("attr:remote_address")&&n==1){
            struct sockaddr_in peer;socklen_t len=sizeof peer;char addr[INET_ADDRSTRLEN];
            if(w->fd<0||getpeername(w->fd,(struct sockaddr *)&peer,&len)||peer.sin_family!=AF_INET||!inet_ntop(AF_INET,&peer.sin_addr,addr,sizeof addr))return so_err("OSError","peer address unavailable");
            SORef r=so_new(PY3_SOBJ_TUPLE);return r&&so_add(so_get(r),0,so_text(PY3_SOBJ_STR,addr))&&so_add(so_get(r),0,so_num(PY3_SOBJ_INT,ntohs(peer.sin_port)))?r:0;
        }
        if(WS("attr:protocol")&&n==1){SORef r=so_new(PY3_SOBJ_OBJECT);SOValue *v=so_get(r);if(!v)return 0;
            SORef received=so_new(PY3_SOBJ_NONE),sent=so_new(PY3_SOBJ_NONE),order=so_new(PY3_SOBJ_NONE);
            if(w->received_close){received=so_new(PY3_SOBJ_OBJECT);if(!so_put_name(so_get(received),"code",so_num(PY3_SOBJ_INT,w->received_close)))return 0;}
            if(w->sent_close){sent=so_new(PY3_SOBJ_OBJECT);if(!so_put_name(so_get(sent),"code",so_num(PY3_SOBJ_INT,w->sent_close)))return 0;}
            if(w->received_close&&w->sent_close)order=so_num(PY3_SOBJ_BOOL,w->received_first);
            return so_put_name(v,"close_rcvd",received)&&so_put_name(v,"close_sent",sent)&&so_put_name(v,"close_rcvd_then_sent",order)?r:0;}
        if(WS("attr:close_code")&&n==1)return w->close_code?so_num(PY3_SOBJ_INT,w->close_code):so_new(PY3_SOBJ_NONE);
        if(WS("ws_http_respond")&&n==3){SOValue *body=so_get(args[2]);if(!so_is_number(y)||!so_is_text(body)||strlen(body->text)>SO_WS_HTTP_BODY_LIMIT)return so_err("TypeError","invalid HTTP response");
            if(y->num!=200&&y->num!=503&&y->num!=400&&y->num!=404)return so_err("ValueError","unsupported HTTP status");
            SORef r=so_num(PY3_SOBJ_WS_RESPONSE,y->num);return r&&so_add(so_get(r),0,args[2])?r:0;}
        if(WS("ws_http_finish")&&n==2){if(y->kind!=PY3_SOBJ_WS_RESPONSE||y->count!=1)return so_err("TypeError","HTTP callback must return a Response or None");
            SOValue *body=so_get(y->items[0].v);const char *reason=y->num==200?"OK":y->num==503?"Service Unavailable":y->num==400?"Bad Request":"Not Found";
            char out[SO_WS_HTTP_BODY_LIMIT+256];int k=snprintf(out,sizeof out,"HTTP/1.1 %lld %s\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: %zu\r\nConnection: close\r\n\r\n%s",y->num,reason,strlen(body->text),body->text);
            if(k<0||(size_t)k>=sizeof out||!so_ws_write(w,out,(size_t)k))return so_err("ConnectionClosed","HTTP response failed");so_ws_close_fd(w);return so_new(PY3_SOBJ_NONE);}
        if(WS("ws_upgrade")&&n==1){if(!so_ws_upgrade(w)){so_ws_close_fd(w);return so_err("ConnectionClosedError","invalid upgrade");}return so_new(PY3_SOBJ_NONE);}
        if(WS("ws_recv_poll")&&n==2&&so_is_number(y)){if(w->extended){if(w->qcount){SORef r=w->queued[w->qhead];w->queued[w->qhead]=0;w->qhead=(w->qhead+1)%4;w->qcount--;return r;}if(w->read_error)return w->read_error;if(w->fd<0)return so_err("ConnectionClosedError","closed connection");if(y->num>=0&&so_ws_clock()>=y->num)return so_err("TimeoutError","receive timed out");*pending=1;return 0;}SORef r=so_ws_read(w,pending);if(*pending&&y->num>=0&&so_ws_clock()>=y->num){*pending=0;return so_err("TimeoutError","receive timed out");}return r;}
        if(WS("ws_send")&&n==2){if(w->client_role)return so_err("RuntimeError","client sends require polled send operation");if(!w->upgraded||w->fd<0)return so_err("ConnectionClosed","closed connection");if(!so_is_text(y)&&y->kind!=PY3_SOBJ_BYTES)return so_err("TypeError","send requires str or bytes");size_t k=y->kind==PY3_SOBJ_BYTES?(size_t)y->num:strlen(y->text);return k<=w->max_size&&so_ws_frame(w,y->kind==PY3_SOBJ_BYTES?2:1,(unsigned char *)y->text,k)?so_new(PY3_SOBJ_NONE):so_err("ConnectionClosedError","send failed or outside bounded transport");}
        if((WS("ws_close")||WS("ws_close_begin"))&&n==3){SOValue *reason=so_get(args[2]);if(!so_is_number(y)||y->num<1000||y->num>=5000||y->num==1004||y->num==1005||y->num==1006||y->num==1015||!so_is_text(reason)||strlen(reason->text)>123)return so_err("ValueError","invalid close");if(w->fd<0)return so_new(PY3_SOBJ_NONE);if(!w->upgraded){so_ws_close_fd(w);return so_new(PY3_SOBJ_NONE);}
            if(w->extended){if(!w->pump_running)return so_err("RuntimeError","extended close requires running pump");so_ws_begin_close(w,(unsigned)y->num,reason->text);}else so_ws_end(w,(unsigned)y->num,reason->text);return so_new(PY3_SOBJ_NONE);}
    }
    *handled=0;return 0;
    #undef WS
}
#endif
