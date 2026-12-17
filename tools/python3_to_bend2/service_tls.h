/* Shared SSLContext subset. OpenSSL 3 is loaded by the same dynamic binding
 * convention as native_crypto.c. No plaintext fallback or socket wrapping.
 * Client peer/hostname verification must be qualified at the socket layer
 * before any consumer is admitted. Context operations run under so_guard. */
#ifndef PY3_SERVICE_TLS_H
#define PY3_SERVICE_TLS_H
static void *so_tls_library;
static pthread_once_t so_tls_once=PTHREAD_ONCE_INIT;
static void so_tls_init(void){so_tls_library=dlopen("libssl.so.3",RTLD_NOW|RTLD_LOCAL);}
static inline void *so_tls_symbol(const char *name){pthread_once(&so_tls_once,so_tls_init);return so_tls_library?dlsym(so_tls_library,name):NULL;}
#define TLS_FN(var,name,result,...) result (*var)(__VA_ARGS__)=(result (*)(__VA_ARGS__))so_tls_symbol(name)
static inline void so_tls_free(void *ctx){TLS_FN(f,"SSL_CTX_free",void,void *);if(f&&ctx)f(ctx);}
/* OpenSSL constants: SSL_CTRL_SET_MIN_PROTO_VERSION=123; TLS1_2=0x303;
 * TLS1_3=0x304; SSL_VERIFY_PEER=1. CPython protocol IDs are not OpenSSL IDs. */
static inline void *so_tls_make(long long protocol,int min_version,int roots){
    TLS_FN(method,protocol==16?"TLS_client_method":"TLS_server_method",const void *,void);
    TLS_FN(make,"SSL_CTX_new",void *,const void *);
    TLS_FN(ctrl,"SSL_CTX_ctrl",long,void *,int,long,void *);
    TLS_FN(verify,"SSL_CTX_set_verify",void,void *,int,int (*)(int,void *));
    TLS_FN(paths,"SSL_CTX_set_default_verify_paths",int,void *);
    if(!method||!make||!ctrl||!verify||!paths||!so_tls_symbol("SSL_CTX_free"))return NULL;
    void *ctx=make(method());if(!ctx)return NULL;
    if(ctrl(ctx,123,min_version,NULL)!=1||(roots&&paths(ctx)!=1)){so_tls_free(ctx);return NULL;}
    verify(ctx,protocol==16?1:0,NULL);return ctx;
}
static inline SORef so_tls_context(long long protocol,int roots){
    if(protocol!=16&&protocol!=17)return so_err("ValueError","unsupported TLS protocol");
    void *ctx=so_tls_make(protocol,771,roots);if(!ctx)return so_err("SSLError","TLS context initialization failed");
    SORef r=so_new(PY3_SOBJ_TLS_CONTEXT);SOValue *v=so_get(r);if(!v){so_tls_free(ctx);return 0;}
    v->tls_ctx=ctx;v->num=protocol;v->tls_min=771;v->tls_roots=roots;v->tls_verify=protocol==16?2:0;v->tls_hostname=protocol==16;return r;
}
/* Refuse interactive password prompts. Encrypted private keys are outside
 * this binding's contract. Use a fresh context so failed replacement cannot
 * leave a mismatched certificate/key on a previously valid context. */
static inline int so_tls_no_password(char *buf,int size,int rwflag,void *userdata){(void)buf;(void)size;(void)rwflag;(void)userdata;return 0;}
static inline SORef so_tls_load_chain(SOValue *v,SOValue *cert,SOValue *key){
    if(!v||v->kind!=PY3_SOBJ_TLS_CONTEXT||v->num!=17)return so_err("TypeError","server SSLContext required");
    if(!cert||!key||(cert->kind!=PY3_SOBJ_STR&&cert->kind!=PY3_SOBJ_PATH)||(key->kind!=PY3_SOBJ_STR&&key->kind!=PY3_SOBJ_PATH))return so_err("TypeError","certificate and key paths required");
    TLS_FN(load_cert,"SSL_CTX_use_certificate_chain_file",int,void *,const char *);
    TLS_FN(load_key,"SSL_CTX_use_PrivateKey_file",int,void *,const char *,int);
    TLS_FN(check,"SSL_CTX_check_private_key",int,const void *);
    TLS_FN(password,"SSL_CTX_set_default_passwd_cb",void,void *,int (*)(char *,int,int,void *));
    if(!load_cert||!load_key||!check||!password)return so_err("SSLError","TLS certificate binding unavailable");
    void *ctx=so_tls_make(17,v->tls_min,0);if(!ctx)return so_err("SSLError","TLS context initialization failed");
    password(ctx,so_tls_no_password);
    if(load_cert(ctx,cert->text)!=1||load_key(ctx,key->text,1)!=1||check(ctx)!=1){so_tls_free(ctx);return so_err("SSLError","TLS certificate/key loading failed");}
    so_tls_free(v->tls_ctx);v->tls_ctx=ctx;return so_new(PY3_SOBJ_NONE);
}
static inline SORef so_tls_attr(SOValue *v,const char *name){
    if(!strcmp(name,"minimum_version"))return so_num(PY3_SOBJ_INT,v->tls_min);
    if(!strcmp(name,"protocol"))return so_num(PY3_SOBJ_INT,v->num);
    if(!strcmp(name,"verify_mode"))return so_num(PY3_SOBJ_INT,v->tls_verify);
    if(!strcmp(name,"check_hostname"))return so_num(PY3_SOBJ_BOOL,v->tls_hostname);
    return so_err("AttributeError","unsupported SSLContext attribute");
}
static inline SORef so_tls_attrset(SOValue *v,const char *name,SOValue *value){
    if(!strcmp(name,"minimum_version")){
        if(!value||value->kind!=PY3_SOBJ_INT||(value->num!=771&&value->num!=772))return so_err("ValueError","only TLS 1.2 and TLS 1.3 are admitted");
        TLS_FN(ctrl,"SSL_CTX_ctrl",long,void *,int,long,void *);
        if(!ctrl||ctrl(v->tls_ctx,123,value->num,NULL)!=1)return so_err("SSLError","TLS minimum version failed");
        v->tls_min=(int)value->num;return so_new(PY3_SOBJ_NONE);
    }
    /* Python's explicit certificate-inspection policy is not a verified
     * connection. Consumers must explicitly inspect and authenticate the
     * same connection; ordinary HTTP requests never use this policy. */
    if(v->num==16&&(!strcmp(name,"check_hostname")||!strcmp(name,"verify_mode"))){
        int verify=v->tls_verify,hostname=v->tls_hostname;
        if(!strcmp(name,"check_hostname")){
            if(!value||value->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","check_hostname requires bool");
            hostname=value->num!=0;if(hostname)verify=2;
        }else{
            if(!value||value->kind!=PY3_SOBJ_INT||(value->num!=0&&value->num!=2))return so_err("ValueError","only CERT_NONE and CERT_REQUIRED admitted");
            verify=(int)value->num;if(!verify&&hostname)return so_err("ValueError","cannot set CERT_NONE with hostname checking enabled");
        }
        TLS_FN(set_verify,"SSL_CTX_set_verify",void,void *,int,int (*)(int,void *));
        if(!set_verify)return so_err("SSLError","TLS policy binding unavailable");
        set_verify(v->tls_ctx,verify?1:0,NULL);v->tls_verify=verify;v->tls_hostname=hostname;
        return so_new(PY3_SOBJ_NONE);
    }
    return so_err("NotImplementedError","SSLContext policy mutation not admitted");
}
/* TLS wrapping uses the already established TCP descriptor. No second
 * connection, duplicate socket, or plaintext fallback is allowed. */
#include <signal.h>
static inline void so_tls_socket_free(void *ssl){TLS_FN(f,"SSL_free",void,void *);if(f&&ssl)f(ssl);}
/* Block SIGPIPE only around the SSL call, preserving the caller's signal
 * mask and any SIGPIPE already pending before the call. */
static inline ssize_t so_tls_socket_io(void *ssl,int mode,void *buf,size_t n){
    TLS_FN(connect_,"SSL_connect",int,void *);
    TLS_FN(accept_,"SSL_accept",int,void *);
    TLS_FN(read_,"SSL_read",int,void *,void *,int);
    TLS_FN(write_,"SSL_write",int,void *,const void *,int);
    TLS_FN(error_,"SSL_get_error",int,const void *,int);
    TLS_FN(clear_,"ERR_clear_error",void,void);
    if(!connect_||!accept_||!read_||!write_||!error_||!clear_||n>INT_MAX){errno=EIO;return -1;}
    sigset_t set,old,pending;sigemptyset(&set);sigaddset(&set,SIGPIPE);
    if(pthread_sigmask(SIG_BLOCK,&set,&old)){errno=EIO;return -1;}
    int already_pending=sigpending(&pending)==0&&sigismember(&pending,SIGPIPE);
    clear_();int rc=mode==0?connect_(ssl):mode==3?accept_(ssl):mode==1?read_(ssl,buf,(int)n):write_(ssl,buf,(int)n);
    int e=rc>0?0:error_(ssl,rc);
    if(!already_pending&&!sigismember(&old,SIGPIPE)&&sigpending(&pending)==0&&sigismember(&pending,SIGPIPE)){
        struct timespec zero={0,0};(void)sigtimedwait(&set,NULL,&zero);
    }
    pthread_sigmask(SIG_SETMASK,&old,NULL);
    if(rc>0)return rc;if(e==2||e==3){errno=EAGAIN;return -1;}
    if(e==6&&mode==1)return 0;
    errno=EIO;return -1;
}
static inline SORef so_tls_wrap_socket(SOValue *ctx,SOValue *sock,SOValue *host,SOValue *suppress){
    SOWire *w=so_ws_wire(sock);SOHTTP *h=w?w->http:NULL;
    if(!ctx||ctx->kind!=PY3_SOBJ_TLS_CONTEXT||ctx->num!=16||!sock||sock->kind!=PY3_SOBJ_TCP_SOCKET||!w||!h||!h->raw_client||h->connect_pending||h->raw_read_active||h->raw_send_active||w->fd<0||w->tls||!so_is_text(host)||!*host->text||strlen(host->text)>253||!suppress||suppress->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","established TCP socket, client TLS context and server hostname required");
    int inspect=ctx->tls_verify==0&&!ctx->tls_hostname;
    if(!inspect&&!(ctx->tls_verify==2&&ctx->tls_hostname&&ctx->tls_roots))return so_err("NotImplementedError","TLS socket requires verified defaults or explicit certificate inspection");
    if(h->timeout_ms<=0||h->timeout_ms>120000)return so_err("ValueError","TLS handshake requires finite positive timeout");
    TLS_FN(new_,"SSL_new",void *,void *);TLS_FN(fd_,"SSL_set_fd",int,void *,int);
    TLS_FN(host_,"SSL_set1_host",int,void *,const char *);TLS_FN(ctrl_,"SSL_ctrl",long,void *,int,long,void *);
    TLS_FN(param_,"SSL_get0_param",void *,void *);TLS_FN(ip_,"X509_VERIFY_PARAM_set1_ip_asc",int,void *,const char *);
    TLS_FN(options_,"SSL_set_options",uint64_t,void *,uint64_t);
    if(!new_||!fd_||!host_||!ctrl_||!param_||!ip_||!options_||!so_tls_symbol("SSL_free"))return so_err("SSLError","TLS socket binding unavailable");
    unsigned char addr[16];int numeric=inet_pton(AF_INET,host->text,addr)==1||inet_pton(AF_INET6,host->text,addr)==1;
    if(!numeric&&strspn(host->text,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")!=strlen(host->text))return so_err("ValueError","invalid TLS hostname");
    void *ssl=new_(ctx->tls_ctx);if(!ssl)return so_err("SSLError","TLS socket creation failed");
    if(fd_(ssl,w->fd)!=1||(!numeric&&ctrl_(ssl,55,0,host->text)!=1)||(!inspect&&(numeric?ip_(param_(ssl),host->text)!=1:host_(ssl,host->text)!=1))){so_tls_socket_free(ssl);return so_err("SSLError","TLS socket configuration failed");}
    if(suppress->num)options_(ssl,UINT64_C(1)<<7); /* SSL_OP_IGNORE_UNEXPECTED_EOF */
    SORef r=so_new(PY3_SOBJ_TCP_SOCKET);SOValue *out=so_get(r);
    if(!out){so_tls_socket_free(ssl);return 0;}
    /* Transfer ownership, as CPython's wrap_socket detaches the raw socket. */
    sock->transport=NULL;out->transport=w;snprintf(w->tls_peer_name,sizeof w->tls_peer_name,"%s",host->text);w->tls=ssl;w->tls_inspect=inspect;w->tls_observed=0;w->tls_handshake=0;w->deadline=so_ws_clock()+h->timeout_ms;
    return r;
}
static inline SORef so_tls_wrap_poll(SOValue *sock,int *pending){
    SOWire *w=so_ws_wire(sock);if(!w||!w->tls||w->fd<0)return so_err("SSLError","TLS socket closed");
    if(w->tls_handshake)return sock->identity;
    if(so_ws_clock()>=w->deadline){so_ws_close_fd(w);return so_err("TimeoutError","TLS handshake timed out");}
    if(so_tls_socket_io(w->tls,0,NULL,0)==1){w->tls_handshake=1;return sock->identity;}
    if(errno==EAGAIN){*pending=1;return 0;}so_ws_close_fd(w);return so_err("SSLError","TLS handshake or peer verification failed");
}
static inline SORef so_tls_socket_peer(SOValue *sock,SOValue *binary){
    SOWire *w=so_ws_wire(sock);if(!w||!w->tls||w->fd<0||!w->tls_handshake||!binary||binary->kind!=PY3_SOBJ_BOOL||!binary->num)return so_err("TypeError","live TLS socket and binary_form=True required");
    TLS_FN(peer_,"SSL_get1_peer_certificate",void *,const void *);TLS_FN(der_,"i2d_X509",int,const void *,unsigned char **);TLS_FN(free_,"X509_free",void,void *);
    if(!peer_||!der_||!free_)return so_err("SSLError","peer certificate binding unavailable");
    void *cert=peer_(w->tls);if(!cert)return so_err("SSLError","no TLS peer certificate");
    int len=der_(cert,NULL);if(len<=0||len>65536){free_(cert);return so_err("SSLError","certificate outside native bounds");}
    unsigned char *buf=malloc((size_t)len),*at=buf;if(!buf){free_(cert);return 0;}
    int actual=der_(cert,&at);free_(cert);SORef r=actual==len?so_bytes_new(buf,(size_t)len):so_err("SSLError","certificate serialization failed");free(buf);
    if(r&&so_get(r)->kind==PY3_SOBJ_BYTES)w->tls_observed=1;return r;
}
/* Reuse the native SSLContext and nonblocking SSL_accept machinery. */
static inline int so_tls_server_context_ready(SOValue *ctx){
    TLS_FN(check_,"SSL_CTX_check_private_key",int,const void *);
    return ctx&&ctx->kind==PY3_SOBJ_TLS_CONTEXT&&ctx->num==17&&ctx->tls_ctx&&check_&&check_(ctx->tls_ctx)==1&&so_tls_symbol("SSL_new")&&so_tls_symbol("SSL_set_fd")&&so_tls_symbol("SSL_free")&&so_tls_symbol("SSL_accept");
}
static inline int so_tls_ws_attach(SOValue *ctx,SOWire *w){
    TLS_FN(new_,"SSL_new",void *,void *);TLS_FN(fd_,"SSL_set_fd",int,void *,int);
    if(!w||w->listener||w->tls||w->fd<0||!so_tls_server_context_ready(ctx)||!new_||!fd_)return 0;
    void *ssl=new_(ctx->tls_ctx);if(!ssl)return 0;
    if(fd_(ssl,w->fd)!=1){so_tls_socket_free(ssl);return 0;}
    w->tls=ssl;w->tls_handshake=0;return 1;
}
/* The linked HTTP adapter owns the accepted descriptor. Keep that wire
 * identity, transfer the socket wrapper, and never enable HTTP I/O until
 * SSL_accept succeeds. The old wrapper is detached, as in CPython. */
static inline SOWire *so_tls_server_wire(SOValue *sock){
    if(!sock||sock->kind!=PY3_SOBJ_OBJECT||!sock->tag)return NULL;
    SOValue *wire=so_get(so_named(sock,"wire"));SOWire *w=so_ws_wire(wire);
    return w&&w->http&&w->http->linked&&!w->listener&&so_named(wire,"__so_http_socket")==sock->identity?w:NULL;
}
static inline SORef so_tls_server_wrap(SOValue *ctx,SOValue *sock,SOValue *suppress){
    SOWire *w=so_tls_server_wire(sock);SOHTTP *h=w?w->http:NULL;
    if(!ctx||ctx->kind!=PY3_SOBJ_TLS_CONTEXT||ctx->num!=17||!w||!h||h->phase||w->count||w->tls||w->fd<0||h->raw_read_active||h->raw_send_active||!suppress||suppress->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","server SSLContext and unconsumed accepted HTTP socket required");
    if(h->timeout_ms<=0||h->timeout_ms>120000)return so_err("ValueError","server handshake requires finite positive timeout");
    TLS_FN(new_,"SSL_new",void *,void *);TLS_FN(fd_,"SSL_set_fd",int,void *,int);
    TLS_FN(check_,"SSL_CTX_check_private_key",int,const void *);TLS_FN(options_,"SSL_set_options",uint64_t,void *,uint64_t);
    if(!new_||!fd_||!check_||!options_||!so_tls_symbol("SSL_free")||check_(ctx->tls_ctx)!=1)return so_err("OSError","server TLS identity unavailable");
    void *ssl=new_(ctx->tls_ctx);if(!ssl)return so_err("OSError","server TLS socket allocation failed");
    if(fd_(ssl,w->fd)!=1){so_tls_socket_free(ssl);return so_err("OSError","server TLS socket configuration failed");}
    if(suppress->num)options_(ssl,UINT64_C(1)<<7);
    SORef wire=so_named(sock,"wire"),r=so_new(PY3_SOBJ_OBJECT),nil=so_new(PY3_SOBJ_NONE);SOValue *out=so_get(r);size_t len=strlen(sock->tag)+1;
    if(!out||!nil||len>SO_MAX_HEAP_BYTES-so_bytes){so_tls_socket_free(ssl);return 0;}
    out->tag=strdup(sock->tag);if(!out->tag){so_tls_socket_free(ssl);return 0;}so_bytes+=len;
    if(!so_put_name(out,"wire",wire)){so_tls_socket_free(ssl);return 0;}
    /* Both following assignments replace existing keys, so no allocation is needed. */
    if(!so_put_name(so_get(wire),"__so_http_socket",r)||!so_put_name(sock,"wire",nil)){so_tls_socket_free(ssl);so_ws_close_fd(w);return 0;}
    w->tls=ssl;w->tls_handshake=0;w->tls_inspect=0;w->tls_observed=0;w->deadline=so_ws_clock()+h->timeout_ms;
    return r;
}
static inline SORef so_tls_server_handshake(SOValue *sock,int *pending){
    SOWire *w=so_tls_server_wire(sock);if(!w||!w->tls||w->fd<0)return so_err("OSError","server TLS socket closed");
    if(w->tls_handshake)return so_new(PY3_SOBJ_NONE);
    if(so_ws_clock()>=w->deadline){so_ws_close_fd(w);return so_err("TimeoutError","server TLS handshake timed out");}
    if(so_tls_socket_io(w->tls,3,NULL,0)==1){w->tls_handshake=1;w->deadline=so_ws_clock()+w->http->header_ms;return so_new(PY3_SOBJ_NONE);}
    if(errno==EAGAIN){*pending=1;return 0;}
    so_ws_close_fd(w);return so_err("OSError","server TLS handshake failed");
}
#undef TLS_FN
#endif
