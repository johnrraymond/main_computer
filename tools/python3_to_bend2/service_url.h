/* Bounded urllib scalar/object and asynchronous outbound HTTP effects.
 * libcurl's stable C ABI is resolved at runtime, like the FDB client.
 * No interpreter, shell, redirect or certificate verification bypass. */
#ifndef PY3_SERVICE_URL_H
#define PY3_SERVICE_URL_H
#include <arpa/inet.h>
#include <dlfcn.h>
#include <stdatomic.h>
#define SO_URL_LIMIT 8192
#define SO_URL_BODY (2u*1024u*1024u)
#define SO_URL_HEADERS 65536u
#define SO_URL_JOBS 8
static inline SORef so_url_obj(const char *tag){size_t n=strlen(tag)+1;if(so_bytes+n+sizeof(SOValue)>SO_MAX_HEAP_BYTES)return 0;SORef r=so_new(PY3_SOBJ_OBJECT);SOValue *v=so_get(r);if(!v)return 0;v->tag=strdup(tag);if(!v->tag)return 0;so_bytes+=n;return r;}
static inline int so_url_tag(SOValue *v,const char *tag){return v&&v->kind==PY3_SOBJ_OBJECT&&v->tag&&!strcmp(v->tag,tag);}
static inline int so_url_field(SORef r,const char *name,const char *s){SORef v=so_text(PY3_SOBJ_STR,s);return v&&so_put_name(so_get(r),name,v);}
static inline SORef so_url_parse(SOValue *v,int split){
    if(!so_is_text(v)||strlen(v->text)>SO_URL_LIMIT)return so_err("ValueError","URL outside bounded text domain");
    char *buf=strdup(v->text);if(!buf)return 0;char *p=buf,*scheme="",*net="",*query="",*fragment="",*params="",*host=NULL,*port=NULL,*user=NULL,*password=NULL;SORef r=0;
    if(strpbrk(buf,"\r\n\t")||(*buf&&((unsigned char)*buf<=32)))goto bad;char *c=strchr(p,':');if(c&&isalpha((unsigned char)*p)){int good=1;for(char *q=p;q<c;q++)if(!isalnum((unsigned char)*q)&&!strchr("+.-",*q))good=0;if(good){*c=0;scheme=p;for(char *q=scheme;*q;q++)*q=(char)tolower((unsigned char)*q);p=c+1;}}
    char netbuf[SO_URL_LIMIT+1],hostbuf[SO_URL_LIMIT+1];if(!strncmp(p,"//",2)){p+=2;size_t k=strcspn(p,"/?#");memcpy(netbuf,p,k);netbuf[k]=0;net=netbuf;p+=k;strcpy(hostbuf,net);host=hostbuf;char *at=strrchr(host,'@');if(at){*at=0;user=host;host=at+1;password=strchr(user,':');if(password)*password++=0;}if(*host=='['){char *end=strchr(++host,']');if(!end)goto bad;*end=0;if(end[1]){if(end[1]!=':')goto bad;port=end+2;}}else{port=strchr(host,':');if(port)*port++=0;}for(char *q=host;*q;q++)*q=(char)tolower((unsigned char)*q);}
    char *f=strchr(p,'#');if(f){*f=0;fragment=f+1;}char *q=strchr(p,'?');if(q){*q=0;query=q+1;}if(!split&&(!*scheme||!strcmp(scheme,"http")||!strcmp(scheme,"https"))){char *last=strrchr(p,'/');char *semi=strchr(last?last+1:p,';');if(semi){*semi=0;params=semi+1;}}
    SORef pn=so_new(PY3_SOBJ_NONE);if(port&&*port){if(strspn(port,"0123456789")!=strlen(port)||strlen(port)>5||strtol(port,NULL,10)>65535)goto bad;pn=so_num(PY3_SOBJ_INT,strtol(port,NULL,10));}
    r=so_url_obj("native.url.parts");if(!r||!pn||!so_url_field(r,"scheme",scheme)||!so_url_field(r,"netloc",net)||!so_url_field(r,"path",p)||!so_url_field(r,"query",query)||!so_url_field(r,"fragment",fragment)||(!split&&!so_url_field(r,"params",params))||!so_put_name(so_get(r),"port",pn)||!so_put_name(so_get(r),"hostname",host&&*host?so_text(PY3_SOBJ_STR,host):so_new(PY3_SOBJ_NONE))||!so_put_name(so_get(r),"username",user?so_text(PY3_SOBJ_STR,user):so_new(PY3_SOBJ_NONE))||!so_put_name(so_get(r),"password",password?so_text(PY3_SOBJ_STR,password):so_new(PY3_SOBJ_NONE)))r=0;
    free(buf);return r;
 bad:free(buf);return so_err("ValueError","invalid or unsupported URL");
}
static inline SORef so_url_decode(const char *s,size_t n,int plus){char *p=malloc(n+1);if(!p)return 0;size_t k=0;for(size_t i=0;i<n;i++){int a,b;if(s[i]=='%'&&i+2<n&&(a=so_hex(s[i+1]))>=0&&(b=so_hex(s[i+2]))>=0){p[k++]=(char)(a*16+b);i+=2;}else p[k++]=plus&&s[i]=='+'?' ':s[i];}p[k]=0;SORef r=so_ascii(p,k)?so_text(PY3_SOBJ_STR,p):so_err("UnicodeError","URL decoding outside ASCII domain");free(p);return r;}
static inline int so_url_encode(SOBuf *b,const char *p,size_t n,const char *safe,int plus){static const char hex[]="0123456789ABCDEF";for(size_t i=0;i<n;i++){unsigned char c=p[i];if((c<128&&isalnum(c))||(c&&strchr("_.-~",c))||(c&&c<128&&strchr(safe,c))){if(!so_bc(b,c))return 0;}else if(c==' '&&plus){if(!so_bc(b,'+'))return 0;}else if(!so_bc(b,'%')||!so_bc(b,hex[c>>4])||!so_bc(b,hex[c&15]))return 0;}return 1;}
static inline SORef so_url_query(SOValue *v,SOValue *keep){if(!so_is_text(v)||!keep||keep->kind!=PY3_SOBJ_BOOL||strlen(v->text)>SO_URL_LIMIT)return so_err("ValueError","invalid query");SORef r=so_new(PY3_SOBJ_DICT);SOValue *d=so_get(r);if(!d)return 0;const char *p=v->text;while(*p){size_t n=strcspn(p,"&");const char *eq=memchr(p,'=',n);size_t kn=eq?(size_t)(eq-p):n,vn=eq?n-kn-1:0;if(n&&(vn||keep->num)){SORef k=so_url_decode(p,kn,1),val=so_url_decode(eq?eq+1:p+n,vn,1);if(!k||!val)return 0;if(so_get(k)->kind==PY3_SOBJ_ERROR)return k;if(so_get(val)->kind==PY3_SOBJ_ERROR)return val;SORef list=so_named(d,so_get(k)->text);if(!list){list=so_new(PY3_SOBJ_LIST);if(!list||!so_put_name(d,so_get(k)->text,list))return 0;}if(!so_add(so_get(list),0,val))return 0;}p+=n;if(*p)p++;}return r;}
static inline SORef so_url_quote(SOValue *v,SOValue *safe,int plus){if(!v||!so_is_text(safe)||(v->kind!=PY3_SOBJ_STR&&v->kind!=PY3_SOBJ_BYTES))return so_err("TypeError","quote expects text or bytes");SOBuf b={0};int ok=so_url_encode(&b,v->text,v->kind==PY3_SOBJ_BYTES?(size_t)v->num:strlen(v->text),safe->text,plus);SORef r=ok?so_text(PY3_SOBJ_STR,b.p?b.p:""):0;free(b.p);return r;}
static inline SORef so_url_encode_query(SOValue *d){if(!d||d->kind!=PY3_SOBJ_DICT)return so_err("TypeError","urlencode requires scalar dictionary");SOBuf b={0};int ok=1;for(size_t i=0;ok&&i<d->count;i++){SOValue *rawk=so_get(d->items[i].k),*rawv=so_get(d->items[i].v);if(!rawk||!rawv||rawk->kind==PY3_SOBJ_BYTES||rawv->kind==PY3_SOBJ_BYTES||so_is_container(rawk)||so_is_container(rawv)){free(b.p);return so_err("TypeError","urlencode scalar dictionary only");}SOValue *k=so_get(so_str(d->items[i].k,0)),*v=so_get(so_str(d->items[i].v,0));ok=k&&v&&so_is_text(k)&&so_is_text(v)&&(!i||so_bc(&b,'&'))&&so_url_encode(&b,k->text,strlen(k->text),"",1)&&so_bc(&b,'=')&&so_url_encode(&b,v->text,strlen(v->text),"",1);}SORef r=ok?so_text(PY3_SOBJ_STR,b.p?b.p:""):0;free(b.p);return r;}
/* Public libcurl ABI constants: CURLOPT type base + option number,
 * CURLINFO_LONG + 2 (response code). Only libcurl.so.4 is admitted. */
typedef struct {void *lib;int (*global_init)(long);void *(*easy_init)(void);int (*setopt)(void*,int,...),(*perform)(void*),(*getinfo)(void*,int,...);void (*cleanup)(void*),(*reset)(void*);int (*send)(void*,const void*,size_t,size_t*),(*recv)(void*,void*,size_t,size_t*);const char *(*strerror_)(int);void *(*append)(void*,const char*);void (*free_all)(void*);} SOUrlCurl;
static SOUrlCurl so_url_curl={0};static int so_url_attempted;
static inline int so_url_init(void){if(so_url_attempted)return so_url_curl.lib!=NULL;so_url_attempted=1;SOUrlCurl *a=&so_url_curl;a->lib=dlopen("libcurl.so.4",RTLD_NOW|RTLD_LOCAL);if(!a->lib)return 0;
#define URL_SYM(field,name) do{*(void**)(&a->field)=dlsym(a->lib,name);if(!a->field)goto bad;}while(0)
 URL_SYM(global_init,"curl_global_init");URL_SYM(easy_init,"curl_easy_init");URL_SYM(setopt,"curl_easy_setopt");URL_SYM(perform,"curl_easy_perform");URL_SYM(getinfo,"curl_easy_getinfo");URL_SYM(cleanup,"curl_easy_cleanup");URL_SYM(reset,"curl_easy_reset");URL_SYM(send,"curl_easy_send");URL_SYM(recv,"curl_easy_recv");URL_SYM(strerror_,"curl_easy_strerror");URL_SYM(append,"curl_slist_append");URL_SYM(free_all,"curl_slist_free_all");
#undef URL_SYM
 if(a->global_init(3L))goto bad;return 1;bad:dlclose(a->lib);a->lib=NULL;return 0;}
static inline void so_url_easy_free(void *easy){if(easy&&so_url_curl.cleanup)so_url_curl.cleanup(easy);}
typedef struct {char *url,*method,*data,*headers,*resolve,*ca;void *easy,*raw_tls;int raw_fd,client,stage,keep,inspect_peer;char *cert;size_t data_len;long timeout,status;unsigned long long token;int has_data,err;atomic_int done;SOBuf body,head;} SOUrlJob;
static SOUrlJob *so_url_jobs[SO_URL_JOBS];static unsigned so_url_sequence;
static inline void so_url_free(SOUrlJob *j){so_url_easy_free(j->easy);if(j->raw_tls){so_tls_socket_free(j->raw_tls);close(j->raw_fd);}free(j->cert);free(j->url);free(j->method);free(j->data);free(j->headers);free(j->resolve);free(j->ca);free(j->body.p);free(j->head.p);free(j);}
static size_t so_url_append_bytes(SOBuf *b,const char *p,size_t size,size_t count,size_t limit){if(size&&count>SIZE_MAX/size)return 0;size_t n=size*count;if(n>limit-b->n)return 0;return so_buf(b,p,n)?n:0;}
static size_t so_url_body_cb(char *p,size_t size,size_t count,void *arg){return so_url_append_bytes(&((SOUrlJob*)arg)->body,p,size,count,SO_URL_BODY);}
static size_t so_url_head_cb(char *p,size_t size,size_t count,void *arg){SOUrlJob *j=arg;if(size&&count>SIZE_MAX/size)return 0;size_t n=size*count;if(n>=5&&!memcmp(p,"HTTP/",5)){j->head.n=0;if(j->head.p)j->head.p[0]=0;}return so_url_append_bytes(&j->head,p,size,count,SO_URL_HEADERS);}
/* The explicit connect path uses libcurl's CONNECT_ONLY transport. libcurl
 * does not permit a normal easy_perform to reuse that connection. Frame the
 * bounded HTTP/1.x exchange on the same established stream; never reconnect
 * after certificate inspection. Response objects remain shared with urllib. */
static inline int so_url_token(const char *s);
static inline int so_url_header_value(const char *s);
typedef struct {void *easy,*raw_tls;long long deadline;unsigned char buf[16384];size_t at,end;} SOUrlStream;
static int so_url_stream_read(SOUrlStream *s){
    if(s->at<s->end)return 1;
    s->at=s->end=0;
    while(so_ws_clock()<s->deadline){size_t n=0;int rc=0;
        if(s->raw_tls){ssize_t got=so_tls_socket_io(s->raw_tls,1,s->buf,sizeof s->buf);if(got<0)rc=errno==EAGAIN?81:56;else n=(size_t)got;}
        else rc=so_url_curl.recv(s->easy,s->buf,sizeof s->buf,&n);
        if(rc==81){usleep(1000);continue;}
        if(rc)return -1;if(!n)return 0;s->end=n;return 1;
    }return -1;
}
static int so_url_stream_send(SOUrlStream *s,const char *p,size_t n){
    while(n&&so_ws_clock()<s->deadline){size_t done=0;int rc=so_url_curl.send(s->easy,p,n,&done);
        if(rc==81){usleep(1000);continue;}if(rc||!done||done>n)return 0;p+=done;n-=done;
    }return !n;
}
/* Line excludes CRLF. Reject embedded NUL and non-ASCII controls. */
static int so_url_stream_line(SOUrlStream *s,SOBuf *line,size_t max){
    line->n=0;if(line->p)line->p[0]=0;
    for(;;){if(so_url_stream_read(s)!=1)return 0;unsigned char c=s->buf[s->at++];
        if(c=='\r'){if(so_url_stream_read(s)!=1||s->buf[s->at++]!='\n')return 0;return 1;}
        if(c==0||c=='\n'||(c<32&&c!='\t')||c>=127||line->n>=max||!so_bc(line,(char)c))return 0;
    }
}
static int so_url_stream_body(SOUrlStream *s,SOBuf *body,size_t n){
    if(n>SO_URL_BODY-body->n)return 0;
    while(n){if(so_url_stream_read(s)!=1)return 0;size_t k=s->end-s->at;if(k>n)k=n;
        if(!so_buf(body,(const char*)s->buf+s->at,k))return 0;s->at+=k;n-=k;
    }return 1;
}
static int so_url_has_token(const char *s,const char *word){
    size_t w=strlen(word);while(*s){while(*s==' '||*s=='\t'||*s==',')s++;size_t n=strcspn(s,",");size_t k=n;while(k&&(s[k-1]==' '||s[k-1]=='\t'))k--;if(k==w&&!strncasecmp(s,word,w))return 1;s+=n;}return 0;
}
static int so_url_read_response(SOUrlJob *j,SOUrlStream *stream,int keep){
    SOBuf line={0};int err=56;
    for(int interim=0;interim<16;interim++){
        size_t content_length=0;int has_length=0,chunked=0,peer_keep=1,explicit_keep=0;
        j->head.n=0;if(j->head.p)j->head.p[0]=0;
        if(!so_url_stream_line(stream,&line,1024)||line.n<12)goto end;
        if(strncmp(line.p,"HTTP/1.1 ",9)&&strncmp(line.p,"HTTP/1.0 ",9))goto end;
        int is10=line.p[7]=='0';if(!isdigit((unsigned char)line.p[9])||!isdigit((unsigned char)line.p[10])||!isdigit((unsigned char)line.p[11])||(line.n>12&&line.p[12]!=' '))goto end;
        j->status=(line.p[9]-'0')*100+(line.p[10]-'0')*10+(line.p[11]-'0');if(j->status<100||j->status>599||j->status==101)goto end;
        if(!so_bs(&j->head,line.p)||!so_bs(&j->head,"\r\n"))goto end;
        for(;;){if(!so_url_stream_line(stream,&line,SO_URL_HEADERS)||line.n+2>SO_URL_HEADERS-j->head.n)goto end;
            if(!line.n){if(!so_bs(&j->head,"\r\n"))goto end;break;}
            if(!so_bs(&j->head,line.p)||!so_bs(&j->head,"\r\n"))goto end;
            char *colon=strchr(line.p,':');if(!colon)goto end;*colon=0;if(!so_url_token(line.p))goto end;
            char *value=colon+1;while(*value==' '||*value=='\t')value++;char *tail=value+strlen(value);while(tail>value&&(tail[-1]==' '||tail[-1]=='\t'))*--tail=0;
            if(!strcasecmp(line.p,"Content-Length")){size_t v;if(has_length||!so_http_decimal(value,SO_URL_BODY,&v))goto end;has_length=1;content_length=v;}
            else if(!strcasecmp(line.p,"Transfer-Encoding")){if(chunked||strcasecmp(value,"chunked"))goto end;chunked=1;}
            else if(!strcasecmp(line.p,"Connection")){if(so_url_has_token(value,"close"))peer_keep=0;if(so_url_has_token(value,"keep-alive"))explicit_keep=1;}
        }
        if(has_length&&chunked)goto end;
        if(j->status<200)continue;
        if(is10&&!explicit_keep)peer_keep=0;
        if(!strcmp(j->method,"HEAD")||j->status==204||j->status==304){/* no response body */}
        else if(chunked){
            size_t trailer_bytes=0;
            for(;;){if(!so_url_stream_line(stream,&line,1024)||!line.n)goto end;size_t n=0,digits=0;char *p=line.p;
                for(;*p&&*p!=';';p++){int v=so_hex(*p);if(v<0||n>(SO_URL_BODY-(size_t)v)/16)goto end;n=n*16+(size_t)v;digits++;}
                if(!digits)goto end;
                if(!n){for(;;){if(!so_url_stream_line(stream,&line,SO_URL_HEADERS)||line.n+2>SO_URL_HEADERS-trailer_bytes)goto end;trailer_bytes+=line.n+2;if(!line.n)break;if(!strchr(line.p,':'))goto end;}break;}
                if(!so_url_stream_body(stream,&j->body,n)||!so_url_stream_line(stream,&line,0)||line.n)goto end;
            }
        }else if(has_length){if(!so_url_stream_body(stream,&j->body,content_length))goto end;}
        else {peer_keep=0;for(;;){int rc=so_url_stream_read(stream);if(!rc)break;if(rc<0)goto end;size_t n=stream->end-stream->at;if(n>SO_URL_BODY-j->body.n||!so_buf(&j->body,(char*)stream->buf+stream->at,n))goto end;stream->at=stream->end;}}
        j->keep=keep&&peer_keep&&stream->at==stream->end;err=0;goto end;
    }
end:free(line.p);return err;
}
static int so_url_raw_exchange(SOUrlJob *j,void *h){
    SOUrlStream stream={.easy=h,.deadline=so_ws_clock()+j->timeout};SOBuf wire={0};int err=56,keep=1;
    const char *authority=strstr(j->url,"://");if(!authority)goto end;authority+=3;
    const char *target=strchr(authority,'/');if(!target)goto end;
    if(!so_bs(&wire,j->method)||!so_bc(&wire,' ')||!so_bs(&wire,target)||!so_bs(&wire," HTTP/1.1\r\nHost: ")||!so_buf(&wire,authority,(size_t)(target-authority))||!so_bs(&wire,"\r\n"))goto end;
    for(char *p=j->headers;p&&*p;){char *e=strchr(p,'\n');if(e)*e=0;char *colon=strchr(p,':');
        if(!colon){/* libcurl empty header spelling is name; */size_t n=strlen(p);if(!n||p[n-1]!=';'||!so_buf(&wire,p,n-1)||!so_bs(&wire,":\r\n"))goto end;}
        else {if((size_t)(colon-p)==10&&!strncasecmp(p,"Connection",10)&&so_url_has_token(colon+1,"close"))keep=0;
            if((size_t)(colon-p)==6&&!strncasecmp(p,"Expect",6))goto end;
            if(!so_bs(&wire,p)||!so_bs(&wire,"\r\n"))goto end;}
        if(!e)break;p=e+1;
    }
    if(j->has_data||!strcmp(j->method,"POST")||!strcmp(j->method,"PUT")||!strcmp(j->method,"PATCH")){
        char len[80];int n=snprintf(len,sizeof len,"Content-Length: %zu\r\n",j->data_len);if(n<0||(size_t)n>=sizeof len||!so_bs(&wire,len))goto end;
    }
    if(!so_bs(&wire,"\r\n")||wire.n>SO_URL_HEADERS||!so_url_stream_send(&stream,wire.p,wire.n)||(j->has_data&&!so_url_stream_send(&stream,j->data,j->data_len)))goto end;
    err=so_url_read_response(j,&stream,keep);
end:free(wire.p);return err;
}
/* Stable public libcurl certinfo ABI. The leaf PEM is copied before the
 * worker publishes completion; no native TLS pointer escapes the job. */
struct SOUrlSlist {char *data;struct SOUrlSlist *next;};
struct SOUrlCertInfo {int num_of_certs;struct SOUrlSlist **certinfo;};
static char *so_url_peer_pem(void *h){struct SOUrlCertInfo *info=NULL;
    if(so_url_curl.getinfo(h,0x400000+34,&info)||!info||info->num_of_certs<1||!info->certinfo)return NULL;
    for(struct SOUrlSlist *p=info->certinfo[0];p;p=p->next)if(p->data&&!strncmp(p->data,"Cert:",5)&&strlen(p->data+5)<=SO_URL_HEADERS)return strdup(p->data+5);
    return NULL;
}

static void *so_url_worker(void *arg){SOUrlJob *j=arg;
 if(j->stage==3){SOUrlStream stream={.raw_tls=j->raw_tls,.deadline=so_ws_clock()+j->timeout};j->err=so_url_read_response(j,&stream,1);atomic_store_explicit(&j->done,1,memory_order_release);return NULL;}
 SOUrlCurl *a=&so_url_curl;void *h=j->easy?j->easy:a->easy_init(),*headers=NULL,*resolve=NULL;j->easy=NULL;int err=2;if(!h)goto end;
 if(j->stage==2){err=so_url_raw_exchange(j,h);goto end;}
#define URL_OPT(k,v) do{err=a->setopt(h,k,v);if(err)goto end;}while(0)
 URL_OPT(10002,j->url);URL_OPT(10036,j->method);URL_OPT(155,j->timeout);URL_OPT(99,1L);URL_OPT(64,1L);URL_OPT(81,2L);URL_OPT(52,0L);URL_OPT(181,3L);URL_OPT(84,2L);URL_OPT(10018,"Python-urllib/native");
 if(j->client){URL_OPT(10004,"");URL_OPT(32,6L);URL_OPT(234,1L);}
 if(j->stage==1){URL_OPT(141,1L);if(!strncmp(j->url,"https://",8))URL_OPT(172,1L);if(j->inspect_peer){URL_OPT(64,0L);URL_OPT(81,0L);}}
 URL_OPT(20011,so_url_body_cb);URL_OPT(10001,j);URL_OPT(20079,so_url_head_cb);URL_OPT(10029,j);
 if(j->has_data){URL_OPT(10015,j->data);URL_OPT(60,(long)j->data_len);}if(!strcmp(j->method,"HEAD"))URL_OPT(44,1L);
 for(char *p=j->headers;p&&*p;){char *e=strchr(p,'\n');if(e)*e=0;void *q=a->append(headers,p);if(!q){err=27;goto end;}headers=q;if(!e)break;p=e+1;}if(headers)URL_OPT(10023,headers);
 if(j->ca&&*j->ca)URL_OPT(10065,j->ca);
 /* CURLOPT_CONNECT_TO overrides only the TCP peer, not TLS identity. No
  * ambient proxy, redirects, or fallback for explicitly private routes. */
 if(j->resolve){resolve=a->append(NULL,j->resolve);if(!resolve){err=27;goto end;}URL_OPT(10004,"");URL_OPT(10243,resolve);}

 err=a->perform(h);if(!err&&j->stage==1){if(!strncmp(j->url,"https://",8)){j->cert=so_url_peer_pem(h);if(!j->cert)err=60;}j->keep=1;}else if(!err)err=a->getinfo(h,0x200002,&j->status);
end:if(h){if(j->client&&!err&&(!j->stage||j->keep)){if(!j->stage)a->reset(h);j->easy=h;}else a->cleanup(h);}if(headers)a->free_all(headers);if(resolve)a->free_all(resolve);j->err=err;atomic_store_explicit(&j->done,1,memory_order_release);return NULL;
#undef URL_OPT
}
static inline int so_url_token(const char *s){if(!*s)return 0;for(;*s;s++)if(!isalnum((unsigned char)*s)&&!strchr("!#$%&'*+-.^_`|~",*s))return 0;return 1;}
static inline int so_url_header_value(const char *s){for(;*s;s++)if(((unsigned char)*s<32&&*s!='\t')||(unsigned char)*s==127)return 0;return 1;}
static inline SORef so_url_request(SOValue *url,SOValue *data,SOValue *headers,SOValue *method){if(!so_is_text(url)||!data||!headers||headers->kind!=PY3_SOBJ_DICT||!method||(data->kind!=PY3_SOBJ_NONE&&data->kind!=PY3_SOBJ_BYTES)||(method->kind!=PY3_SOBJ_NONE&&!so_is_text(method)))return so_err("TypeError","unsupported Request arguments");SORef r=so_url_obj("native.url.request"),copy=so_new(PY3_SOBJ_DICT);if(!r||!copy)return 0;for(size_t i=0;i<headers->count;i++){SOValue *k=so_get(headers->items[i].k),*v=so_get(headers->items[i].v);if(!so_is_text(k)||!so_is_text(v)||!so_url_token(k->text)||strlen(k->text)>1024)return so_err("TypeError","invalid request header");char name[1025];strcpy(name,k->text);for(char *q=name;*q;q++)*q=(char)tolower((unsigned char)*q);name[0]=(char)toupper((unsigned char)name[0]);if(!so_put_name(so_get(copy),name,v->identity))return 0;}return so_put_name(so_get(r),"full_url",url->identity)&&so_put_name(so_get(r),"data",data->identity)&&so_put_name(so_get(r),"headers",copy)&&so_put_name(so_get(r),"method",method->identity)?r:0;}
/* Deliberately admit RFC1918 unicast destinations only. ipaddress's
 * classification also includes documentation/reserved ranges depending on
 * CPython version; those are not usable Hub VPN routes. */
static inline int so_private_v4(const char *text){struct in_addr a;if(inet_pton(AF_INET,text,&a)!=1)return 0;uint32_t v=ntohl(a.s_addr);return (v>>24)==10||(v>>20)==0xac1||(v>>16)==0xc0a8;}
/* Classification matches the CPython 3.12.10 special-purpose prefix tables;
 * the separate RFC1918-only Hub transport admission check remains unchanged. */
typedef struct {unsigned bits;unsigned char bytes[16];} SOIPPrefix;
static inline int so_ip_in(const unsigned char *a,const SOIPPrefix *p,size_t count){
    for(size_t i=0;i<count;i++){
        unsigned n=p[i].bits/8,b=p[i].bits%8;
        if(!memcmp(a,p[i].bytes,n)&&(!b||!((a[n]^p[i].bytes[n])&(0xffu<<(8-b)))))return 1;
    }
    return 0;
}
static const SOIPPrefix so_ip4_private[]={
    {8,{0x00}},
    {8,{0x0a}},
    {8,{0x7f}},
    {16,{0xa9,0xfe}},
    {12,{0xac,0x10}},
    {24,{0xc0,0x00,0x00}},
    {31,{0xc0,0x00,0x00,0xaa}},
    {24,{0xc0,0x00,0x02}},
    {16,{0xc0,0xa8}},
    {15,{0xc6,0x12}},
    {24,{0xc6,0x33,0x64}},
    {24,{0xcb,0x00,0x71}},
    {4,{0xf0}},
    {32,{0xff,0xff,0xff,0xff}},
};
static const SOIPPrefix so_ip4_except[]={
    {32,{0xc0,0x00,0x00,0x09}},
    {32,{0xc0,0x00,0x00,0x0a}},
};
static const SOIPPrefix so_ip6_private[]={
    {128,{0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x01}},
    {128,{0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00}},
    {96,{0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0xff,0xff}},
    {48,{0x00,0x64,0xff,0x9b,0x00,0x01}},
    {64,{0x01,0x00,0x00,0x00,0x00,0x00,0x00,0x00}},
    {23,{0x20,0x01,0x00}},
    {32,{0x20,0x01,0x0d,0xb8}},
    {16,{0x20,0x02}},
    {20,{0x3f,0xff,0x00}},
    {7,{0xfc}},
    {10,{0xfe,0x80}},
};
static const SOIPPrefix so_ip6_except[]={
    {128,{0x20,0x01,0x00,0x01,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x01}},
    {128,{0x20,0x01,0x00,0x01,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x02}},
    {32,{0x20,0x01,0x00,0x03}},
    {48,{0x20,0x01,0x00,0x04,0x01,0x12}},
    {28,{0x20,0x01,0x00,0x20}},
    {28,{0x20,0x01,0x00,0x30}},
};
#define SO_IP_IN(a,t) so_ip_in(a,t,sizeof(t)/sizeof((t)[0]))
static inline int so_ip4_is_private(const unsigned char *a){return SO_IP_IN(a,so_ip4_private)&&!SO_IP_IN(a,so_ip4_except);}
static inline int so_ip6_is_private(const unsigned char *a){return SO_IP_IN(a,so_ip6_private)&&!SO_IP_IN(a,so_ip6_except);}
#undef SO_IP_IN
/* Canonical hexadecimal IPv6 spelling (Python 3.12). */
static inline void so_ip6_compressed(const unsigned char *a,char out[INET6_ADDRSTRLEN]){
    unsigned h[8];int best=-1,len=1;
    for(int i=0;i<8;i++)h[i]=((unsigned)a[2*i]<<8)|a[2*i+1];
    for(int i=0;i<8;){if(h[i]){i++;continue;}int j=i;while(j<8&&!h[j])j++;if(j-i>len){best=i;len=j-i;}i=j;}
    size_t n=0;
    for(int i=0;i<8;){
        if(i==best){out[n++]=':';out[n++]=':';i+=len;continue;}
        if(n&&out[n-1]!=':')out[n++]=':';
        n+=(size_t)snprintf(out+n,INET6_ADDRSTRLEN-n,"%x",h[i++]);
    }
    out[n]=0;
}
static inline SORef so_ip_address(SOValue *text){
    if(!so_is_text(text))return so_err("ValueError","address must be text");
    const char *raw=text->text,*scope=strchr(raw,'%');
    size_t base=scope?(size_t)(scope-raw):strlen(raw);
    char literal[INET6_ADDRSTRLEN],out[INET6_ADDRSTRLEN];
    if(!base||base>=sizeof literal||strchr(raw,'/')||(scope&&(!scope[1]||strchr(scope+1,'%'))))return so_err("ValueError","invalid IP address");
    memcpy(literal,raw,base);literal[base]=0;
    struct in_addr v4;struct in6_addr v6;
    int ver=!scope&&inet_pton(AF_INET,literal,&v4)==1?4:inet_pton(AF_INET6,literal,&v6)==1?6:0;
    if(!ver)return so_err("ValueError","invalid IP address");
    int priv,loop,link;
    if(ver==4||IN6_IS_ADDR_V4MAPPED(&v6)){
        const unsigned char *a=ver==4?(const unsigned char*)&v4:v6.s6_addr+12;
        priv=so_ip4_is_private(a);loop=a[0]==127;link=a[0]==169&&a[1]==254;
    }else{
        priv=so_ip6_is_private(v6.s6_addr);loop=IN6_IS_ADDR_LOOPBACK(&v6);link=IN6_IS_ADDR_LINKLOCAL(&v6);
    }
    if(ver==4){if(!inet_ntop(AF_INET,&v4,out,sizeof out))return 0;}
    else so_ip6_compressed(v6.s6_addr,out);
    SORef r=so_url_obj("native.ip.address");if(!r)return 0;
    SOBuf canonical={0};
    int ok=so_bs(&canonical,out)&&(!scope||so_bs(&canonical,scope))&&so_url_field(r,"compressed",canonical.p);
    free(canonical.p);
    if(!ok||!so_put_name(so_get(r),"version",so_num(PY3_SOBJ_INT,ver))||
       !so_put_name(so_get(r),"is_private",so_num(PY3_SOBJ_BOOL,priv))||
       !so_put_name(so_get(r),"is_loopback",so_num(PY3_SOBJ_BOOL,loop))||
       !so_put_name(so_get(r),"is_link_local",so_num(PY3_SOBJ_BOOL,link)))return 0;
    return r;
}
static inline SORef so_url_start_mode(SOValue *request,SOValue *timeout,SOValue *private_ip,SOValue *client,int stage){double seconds,imag;if(!so_real_parts(timeout,&seconds,&imag)||imag||seconds<=0||seconds>120)return so_err("ValueError","explicit timeout must be in (0,120] seconds");SOValue *url=request,*data=NULL,*headers=NULL,*method=NULL;if(so_url_tag(request,"native.url.request")){url=so_get(so_named(request,"full_url"));data=so_get(so_named(request,"data"));headers=so_get(so_named(request,"headers"));method=so_get(so_named(request,"method"));}if(!so_is_text(url)||strlen(url->text)>SO_URL_LIMIT||strpbrk(url->text,"\r\n\t \\")|| (strncmp(url->text,"http://",7)&&strncmp(url->text,"https://",8)))return so_err("URLError","only bounded HTTP(S) URLs admitted");
 /* The ordinary binding must never accidentally bypass deployed private routing. */
 const char *required=getenv("MAIN_COMPUTER_HUB_REQUIRE_PRIVATE_HTTPS_ROUTES"),*routes=getenv("MAIN_COMPUTER_HUB_PRIVATE_HTTPS_ROUTES");if(!private_ip&&((required&&*required&&strcmp(required,"0"))||(routes&&*routes)))return so_err("URLError","private HTTPS routing needs linked pinned opener");
 if(private_ip&&!so_is_text(private_ip))return so_err("URLError","invalid private routing address");
 if(private_ip&&!*private_ip->text&&required){const char *p=required;while(isspace((unsigned char)*p))p++;size_t len=strlen(p);while(len&&isspace((unsigned char)p[len-1]))len--;if((len==1&&*p=='1')||(len==4&&!strncasecmp(p,"true",4))||(len==3&&!strncasecmp(p,"yes",3)))return so_err("URLError","required private HTTPS route missing");}
 SORef parts=so_url_parse(url,1);SOValue *parsed=so_get(parts);if(!parsed||parsed->kind==PY3_SOBJ_ERROR)return parts;SOValue *host=so_get(so_named(parsed,"hostname")),*user=so_get(so_named(parsed,"username"));if(!so_is_text(host)||!user||user->kind!=PY3_SOBJ_NONE)return so_err("URLError","URL authority unsupported");
 char resolve[SO_URL_LIMIT+64]="";
 if(private_ip&&*private_ip->text){
   SOValue *port=so_get(so_named(parsed,"port")),*scheme=so_get(so_named(parsed,"scheme"));
   if(!so_is_text(scheme)||strcmp(scheme->text,"https")||!so_private_v4(private_ip->text)||!port||!so_is_text(host)||!strspn(host->text,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")||strspn(host->text,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")!=strlen(host->text)||strlen(host->text)>253)return so_err("URLError","invalid private HTTPS route");
   struct in_addr numeric; if(inet_pton(AF_INET,host->text,&numeric)==1)return so_err("URLError","private HTTPS route requires DNS hostname");
   if(port->kind!=PY3_SOBJ_NONE&&(port->kind!=PY3_SOBJ_INT||port->num<=0||port->num>65535))return so_err("URLError","invalid private HTTPS port");
   /* Wildcard source authority matches every request on this fresh easy handle.
    * A mismatched host spelling must never cause public DNS fallback. */
   int n=snprintf(resolve,sizeof resolve,"::%s:%lld",private_ip->text,port->kind==PY3_SOBJ_NONE?443:port->num);if(n<=0||(size_t)n>=sizeof resolve)return so_err("URLError","private route too long");
 }
 if((data&&data->kind!=PY3_SOBJ_NONE&&data->kind!=PY3_SOBJ_BYTES)||(headers&&headers->kind!=PY3_SOBJ_DICT)||(method&&method->kind!=PY3_SOBJ_NONE&&method->kind!=PY3_SOBJ_STR))return so_err("TypeError","invalid mutated Request");
 int has=data&&data->kind==PY3_SOBJ_BYTES;const char *verb=method&&method->kind==PY3_SOBJ_STR?method->text:has?"POST":"GET";if(!so_url_token(verb)||strlen(verb)>32||(has&&(size_t)data->num>SO_URL_BODY))return so_err("ValueError","invalid method or body");if(!so_url_init())return so_err("RuntimeError","libcurl.so.4 unavailable");size_t slot=0;while(slot<SO_URL_JOBS&&so_url_jobs[slot])slot++;if(slot==SO_URL_JOBS)return so_err("URLError","outbound HTTP capacity exhausted");if(so_url_sequence>=INT_MAX/SO_URL_JOBS)return so_err("RuntimeError","outbound token exhausted");
 SOUrlJob *j=calloc(1,sizeof(*j));if(!j)return 0;j->client=client!=NULL;j->stage=stage;j->inspect_peer=client&&stage==1&&client->http_pin_mode;atomic_init(&j->done,0);j->url=strdup(url->text);j->method=strdup(verb);if(*resolve)j->resolve=strdup(resolve);const char *ca=getenv("SSL_CERT_FILE");if(ca&&*ca)j->ca=strdup(ca);j->timeout=(long)ceil(seconds*1000);j->has_data=has;j->data_len=has?(size_t)data->num:0;if(has){j->data=malloc(j->data_len+1);if(j->data){memcpy(j->data,data->text,j->data_len);j->data[j->data_len]=0;}}
 SOBuf b={0};int good=j->url&&j->method&&(!has||j->data)&&(!*resolve||j->resolve)&&(!(ca&&*ca)||j->ca);if(headers){for(size_t i=0;good&&i<headers->count;i++){SOValue *k=so_get(headers->items[i].k),*v=so_get(headers->items[i].v);good=so_is_text(k)&&so_is_text(v)&&so_url_token(k->text)&&so_url_header_value(v->text)&&strcasecmp(k->text,"Content-Length")&&strcasecmp(k->text,"Transfer-Encoding")&&strcasecmp(k->text,"Host")&&so_bs(&b,k->text)&&so_bs(&b,*v->text?": ":";")&&so_bs(&b,v->text)&&so_bc(&b,'\n')&&b.n<=SO_URL_HEADERS;}}j->headers=b.p;if(!good){so_url_free(j);return so_err("ValueError","unsupported request headers or allocation failure");}
 j->token=(unsigned long long)(++so_url_sequence)*SO_URL_JOBS+slot;SORef ticket=so_num(PY3_SOBJ_INT,(long long)j->token);if(!ticket){so_url_free(j);return 0;}pthread_t th;pthread_attr_t attr;if(pthread_attr_init(&attr)){so_url_free(j);return 0;}if(client){j->easy=client->http_easy;client->http_easy=NULL;}int rc=pthread_attr_setdetachstate(&attr,PTHREAD_CREATE_DETACHED);if(!rc)rc=pthread_create(&th,&attr,so_url_worker,j);pthread_attr_destroy(&attr);if(rc){so_url_free(j);return so_err("URLError","HTTP worker unavailable");}so_url_jobs[slot]=j;return ticket;
}
static inline SORef so_url_start_ex(SOValue *request,SOValue *timeout,SOValue *private_ip){return so_url_start_mode(request,timeout,private_ip,NULL,0);}
static inline SORef so_url_start(SOValue *request,SOValue *timeout){return so_url_start_ex(request,timeout,NULL);}
static inline SORef so_url_response(SOUrlJob *j){if(j->err)return so_err("URLError",so_url_curl.strerror_(j->err));SORef response=so_url_obj("native.url.response"),rows=so_new(PY3_SOBJ_LIST),body=so_bytes_new(j->body.p?j->body.p:"",j->body.n),status=so_num(PY3_SOBJ_INT,j->status);SOValue *v=so_get(response);if(!v||!rows||!body||!status)return 0;char reason[256]="";char *p=j->head.p?strstr(j->head.p,"\r\n"):NULL;if(p){char *first=strchr(j->head.p,' ');char *second=first?strchr(first+1,' '):NULL;if(second&&second<p){size_t len=(size_t)(p-second-1);if(len>=sizeof(reason)||!so_ascii(second+1,len))return so_err("URLError","unsupported response reason");memcpy(reason,second+1,len);reason[len]=0;}p+=2;}while(p&&*p&&strncmp(p,"\r\n",2)){char *end=strstr(p,"\r\n");if(!end)break;*end=0;char *colon=strchr(p,':');if(!colon)return so_err("URLError","unsupported response header");*colon++=0;while(*colon==' '||*colon=='\t')colon++;if(!so_ascii_text(p)||!so_ascii_text(colon))return so_err("URLError","response header outside ASCII domain");SORef pair=so_new(PY3_SOBJ_TUPLE);if(!pair||!so_add(so_get(pair),0,so_text(PY3_SOBJ_STR,p))||!so_add(so_get(pair),0,so_text(PY3_SOBJ_STR,colon))||!so_add(so_get(rows),0,pair))return 0;p=end+2;}
 SORef hdr=so_url_obj("native.url.headers");if(!hdr||!so_put_name(so_get(hdr),"rows",rows))return 0;
 if(!so_put_name(v,"status",status)||!so_put_name(v,"code",status)||!so_put_name(v,"headers",hdr)||!so_put_name(v,"_body",body)||!so_url_field(response,"url",j->url)||!so_url_field(response,"reason",reason))return 0;
 if(!j->client&&(j->status<200||j->status>=300)){char msg[320];snprintf(msg,sizeof msg,"HTTP Error %ld: %s",j->status,reason);SORef err=so_err("HTTPError",msg);return err&&so_add(so_get(err),0,response)?err:0;}return response;}
static inline SOValue *so_url_response_value(SOValue *v){if(so_url_tag(v,"native.url.response"))return v;if(v&&v->kind==PY3_SOBJ_EXC&&v->count){SOValue *e=so_get(v->items[0].v);if(e&&e->kind==PY3_SOBJ_ERROR&&!strcmp(e->tag,"HTTPError")&&e->count)return so_get(e->items[0].v);}return NULL;}
static inline SORef so_url_read(SOValue *v,SOValue *size){v=so_url_response_value(v);if(!v)return so_err("TypeError","HTTP response required");SOValue *b=so_get(so_named(v,"_body"));if(!b||b->kind!=PY3_SOBJ_BYTES)return so_err("HTTPException","HTTP response not begun");if(v->exhausted)return so_bytes_new("",0);if(!size||size->kind!=PY3_SOBJ_INT)return so_err("TypeError","read size must be integer");size_t n=(size_t)b->num-v->cursor;if(size->num>=0&&(unsigned long long)size->num<n)n=(size_t)size->num;SORef r=so_bytes_new(b->text+v->cursor,n);if(r)v->cursor+=n;return r;}
/* Stateful http.client view of the same bounded libcurl transfer engine.
 * Only origin-form targets and explicitly verified TLS are admitted here.
 * An explicit socket handshake is a separate capability, not a no-op. */
static inline int so_http_client_is(SOValue *v){return so_url_tag(v,"native.http.client");}
/* Verified HTTPS retains existing CA + hostname verification. Explicit
 * CERT_NONE is admitted only as a separate caller-authenticated inspection
 * connection. No implicit request or reconnect may use that policy. */
static inline int so_http_tls_policy(SOValue *ctx){
    if(!ctx)return -1;if(ctx->kind==PY3_SOBJ_NONE)return 0;
    if(ctx->kind!=PY3_SOBJ_TLS_CONTEXT||ctx->num!=16||ctx->tls_min!=771)return -1;
    if(ctx->tls_verify==2&&ctx->tls_hostname&&ctx->tls_roots)return 0;
    if(ctx->tls_verify==0&&!ctx->tls_hostname)return 1;
    return -1;
}
static inline SORef so_http_client_new(SOValue *host,SOValue *port,SOValue *timeout,SOValue *tls,SOValue *context){
    double seconds,imag;
    if(!so_is_text(host)||!*host->text||strlen(host->text)>253||!tls||tls->kind!=PY3_SOBJ_BOOL||!port||!context||!so_real_parts(timeout,&seconds,&imag)||imag||seconds<=0||seconds>120)
        return so_err("ValueError","explicit HTTP host and bounded timeout required");
    const char *name=host->text; char ipv6[INET6_ADDRSTRLEN]; struct in6_addr addr6;
    size_t len=strlen(name); int bracket=name[0]=='['&&len>2&&name[len-1]==']';
    if(bracket){if(len-2>=sizeof ipv6)return so_err("ValueError","invalid HTTP host");memcpy(ipv6,name+1,len-2);ipv6[len-2]=0;name=ipv6;}
    int is6=inet_pton(AF_INET6,name,&addr6)==1;
    if(!is6&&(bracket||strspn(name,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")!=strlen(name)))return so_err("ValueError","invalid HTTP authority");
    long long p=port->kind==PY3_SOBJ_NONE?(tls->num?443:80):port->kind==PY3_SOBJ_INT?port->num:0;
    if(p<1||p>65535)return so_err("ValueError","invalid HTTP port");
    if(context->kind!=PY3_SOBJ_NONE&&(!tls->num||so_http_tls_policy(context)<0))
        return so_err("NotImplementedError","HTTP client requires default verified TLS context; custom socket policy not admitted");
    char authority[300],origin[320];
    int n=snprintf(authority,sizeof authority,is6?"[%s]:%lld":"%s:%lld",name,p);
    if(n<=0||(size_t)n>=sizeof authority)return so_err("ValueError","HTTP authority too long");
    n=snprintf(origin,sizeof origin,"%s://%s",tls->num?"https":"http",authority);
    if(n<=0||(size_t)n>=sizeof origin)return 0;
    SORef r=so_url_obj("native.http.client");SOValue *v=so_get(r);SORef nil=so_new(PY3_SOBJ_NONE);
    if(!v||!nil||!so_url_field(r,"host",name)||!so_put_name(v,"port",so_num(PY3_SOBJ_INT,p))||!so_put_name(v,"timeout",timeout->identity)||!so_url_field(r,"_origin",origin)||!so_url_field(r,"_authority",authority)||!so_put_name(v,"_context",context->identity)||!so_put_name(v,"_result",nil)||!so_put_name(v,"_ticket",nil)||!so_put_name(v,"sock",nil))return 0;
    return r;
}
static inline SORef so_http_client_request(SOValue *c,SOValue *method,SOValue *path,SOValue *body,SOValue *headers,SOValue *chunked){
    if(!so_http_client_is(c)||!so_is_text(method)||!so_is_text(path)||!body||!headers||headers->kind!=PY3_SOBJ_DICT||!chunked||chunked->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","invalid HTTP client request");
    if(c->cursor)return so_err("HTTPException","prior HTTP request not retrieved");
    if(chunked->num)return so_err("NotImplementedError","streamed request bodies not admitted");
    if(!so_url_token(method->text)||strlen(method->text)>32||path->text[0]!='/'||strpbrk(path->text,"#\\")||strlen(path->text)>SO_URL_LIMIT)return so_err("ValueError","invalid HTTP request target");
    if(!strcasecmp(method->text,"CONNECT")||!strcasecmp(method->text,"TRACE"))return so_err("NotImplementedError","HTTP tunnels and TRACE not admitted");
    for(const unsigned char *p=(const unsigned char*)path->text;*p;p++)if(*p<=32||*p>=127)return so_err("ValueError","invalid HTTP target character");
    SOValue *ctx=so_get(so_named(c,"_context"));
    int policy=so_http_tls_policy(ctx);
    if(policy<0)return so_err("NotImplementedError","HTTP TLS context changed outside reviewed domain");
    if(policy||c->http_pin_mode){
        if(policy!=1||!c->http_pin_mode||!c->http_explicit||!c->http_easy||!c->http_peer_observed)return so_err("HTTPException","explicit TLS certificate inspection required before request");
    }
    if(body->kind==PY3_SOBJ_STR)body=so_get(so_bytes_new(body->text,strlen(body->text)));
    if(!body||(body->kind!=PY3_SOBJ_BYTES&&body->kind!=PY3_SOBJ_NONE))return so_err("TypeError","HTTP body requires bytes, ASCII text or None");
    SOValue *origin=so_get(so_named(c,"_origin")),*authority=so_get(so_named(c,"_authority"));
    if(!so_is_text(origin)||!so_is_text(authority))return 0;
    char url[SO_URL_LIMIT+1];int m=snprintf(url,sizeof url,"%s%s",origin->text,path->text);
    if(m<=0||(size_t)m>=sizeof url)return so_err("ValueError","HTTP request URL too long");
    SORef copy=so_new(PY3_SOBJ_DICT);if(!copy)return 0;
    for(size_t i=0;i<headers->count;i++){
        SOValue *k=so_get(headers->items[i].k),*v=so_get(headers->items[i].v);
        if(!so_is_text(k)||!so_is_text(v)||!so_url_token(k->text)||!so_url_header_value(v->text))return so_err("ValueError","invalid HTTP request header");
        if(!strcasecmp(k->text,"Host")){
            /* Reject authority changes; curl emits the same verified authority. */
            if(strcasecmp(v->text,authority->text))return so_err("ValueError","HTTP Host differs from connection authority");
            continue;
        }
        if(!strcasecmp(k->text,"Content-Length")){
            size_t len;if(!so_http_decimal(v->text,SO_URL_BODY,&len)||len!=(body->kind==PY3_SOBJ_BYTES?(size_t)body->num:0))return so_err("ValueError","incorrect HTTP Content-Length");
            continue;
        }
        if(!strcasecmp(k->text,"Transfer-Encoding"))return so_err("ValueError","caller-controlled transfer framing not admitted");
        if(!so_put_name(so_get(copy),k->text,v->identity))return 0;
    }
    SORef req=so_url_request(so_get(so_text(PY3_SOBJ_STR,url)),body,so_get(copy),method);SOValue *rv=so_get(req);
    if(!rv||rv->kind==PY3_SOBJ_ERROR)return req;
    if(c->http_explicit&&!c->http_easy)return so_err("HTTPException","explicit HTTP connection closed; reconnect explicitly");
    SORef ticket=so_url_start_mode(rv,so_get(so_named(c,"timeout")),NULL,c,c->http_explicit?2:0);SOValue *t=so_get(ticket);
    if(!t||t->kind==PY3_SOBJ_ERROR)return ticket;
    if(!so_put_name(c,"_ticket",ticket))return 0;
    c->cursor=1;return c->identity;
}
static inline SORef so_http_client_poll(SOValue *c,int *pending){
    if(!so_http_client_is(c)||c->cursor!=1)return so_err("HTTPException","no pending HTTP request");
    SOValue *ticket=so_get(so_named(c,"_ticket"));
    if(!ticket||ticket->kind!=PY3_SOBJ_INT||ticket->num<SO_URL_JOBS)return so_err("RuntimeError","invalid HTTP client ticket");
    size_t slot=(size_t)ticket->num%SO_URL_JOBS;SOUrlJob *j=so_url_jobs[slot];
    if(!j||j->token!=(unsigned long long)ticket->num||!j->client)return so_err("RuntimeError","expired HTTP client ticket");
    if(!atomic_load_explicit(&j->done,memory_order_acquire)){*pending=1;return 0;}
    SORef response=0;int stage=j->stage;
    if(stage==1&&!j->err){
        SORef cert=j->cert?so_text(PY3_SOBJ_STR,j->cert):so_new(PY3_SOBJ_NONE);SOValue *cv=so_get(cert);
        if(cv&&cv->kind==PY3_SOBJ_STR)cert=so_primitive("tls_pem_der",&cert,1);
        cv=so_get(cert);if(cv&&cv->kind!=PY3_SOBJ_ERROR){SORef sock=so_url_obj("native.http.client.socket");SOValue *sv=so_get(sock);
            if(sv&&so_put_name(sv,"_owner",c->identity)&&so_put_name(sv,"_cert",cert)&&so_put_name(c,"sock",sock))response=so_new(PY3_SOBJ_NONE);}
        if(!response)response=so_err("SSLError","unable to retain peer certificate");
    }else response=so_url_response(j);
    SOValue *v=so_get(response);
    c->http_easy=j->easy;j->easy=NULL;so_url_jobs[slot]=NULL;so_url_free(j);c->cursor=0;
    if(!v||v->kind==PY3_SOBJ_ERROR){so_url_easy_free(c->http_easy);c->http_easy=NULL;so_put_name(c,"sock",so_new(PY3_SOBJ_NONE));return response;}
    if(stage==1)return response;
    if(stage==2&&!c->http_easy)so_put_name(c,"sock",so_new(PY3_SOBJ_NONE));
    if(!so_put_name(c,"_result",response))return 0;c->cursor=2;return so_new(PY3_SOBJ_NONE);
}
static inline SORef so_http_client_response(SOValue *c){
    if(!so_http_client_is(c)||c->cursor!=2)return so_err("HTTPException","no HTTP response ready");
    SORef r=so_named(c,"_result"),nil=so_new(PY3_SOBJ_NONE);if(!r||!nil||!so_put_name(c,"_result",nil))return 0;c->cursor=0;return r;
}
static inline SORef so_http_client_close(SOValue *c){
    if(!so_http_client_is(c))return so_err("TypeError","HTTP connection required");
    if(c->cursor==1)return so_err("HTTPException","HTTP request in progress");
    so_url_easy_free(c->http_easy);c->http_easy=NULL;c->cursor=0;c->http_explicit=0;c->http_pin_mode=0;c->http_peer_observed=0;SORef nil=so_new(PY3_SOBJ_NONE);
    return nil&&so_put_name(c,"_result",nil)&&so_put_name(c,"_ticket",nil)&&so_put_name(c,"sock",nil)?nil:0;
}
static inline SORef so_http_client_connect(SOValue *c){
    if(!so_http_client_is(c)||c->cursor)return so_err("HTTPException","HTTP connection unavailable");
    SOValue *ctx=so_get(so_named(c,"_context"));
    int policy=so_http_tls_policy(ctx);
    if(policy<0)return so_err("NotImplementedError","HTTP TLS context changed outside reviewed domain");
    c->http_pin_mode=policy;c->http_peer_observed=0;
    if(c->http_easy){so_url_easy_free(c->http_easy);c->http_easy=NULL;}
    if(!so_put_name(c,"sock",so_new(PY3_SOBJ_NONE)))return 0;
    SOValue *origin=so_get(so_named(c,"_origin"));if(!so_is_text(origin))return 0;
    c->http_explicit=1;
    SORef ticket=so_url_start_mode(origin,so_get(so_named(c,"timeout")),NULL,c,1);SOValue *t=so_get(ticket);
    if(!t||t->kind==PY3_SOBJ_ERROR)return ticket;
    if(!so_put_name(c,"_ticket",ticket))return 0;c->cursor=1;return c->identity;
}
static inline SORef so_http_client_peer(SOValue *sock,SOValue *binary){
    if(sock&&sock->kind==PY3_SOBJ_TCP_SOCKET)return so_tls_socket_peer(sock,binary);
    if(!so_url_tag(sock,"native.http.client.socket")||!binary||binary->kind!=PY3_SOBJ_BOOL||!binary->num)return so_err("TypeError","live TLS socket and binary_form=True required");
    SOValue *c=so_get(so_named(sock,"_owner"));if(!so_http_client_is(c)||!c->http_easy||so_named(c,"sock")!=sock->identity)return so_err("OSError","HTTP socket closed");
    SORef cert=so_named(sock,"_cert");if(!cert||so_get(cert)->kind!=PY3_SOBJ_BYTES)return so_err("SSLError","no TLS peer certificate");c->http_peer_observed=1;return cert;
}
/* HTTPResponse(sock) retains the caller's wrapped socket. begin() transfers
 * the SSL connection to the existing bounded parser worker for one response;
 * it never sends a request or establishes another connection. */
static inline SORef so_http_response_new(SOValue *sock,SOValue *method){
    SOWire *w=so_ws_wire(sock);
    if(!sock||sock->kind!=PY3_SOBJ_TCP_SOCKET||!w||!w->tls||w->fd<0||!w->tls_handshake||w->tls_response_pending||(w->tls_inspect&&!w->tls_observed))return so_err("TypeError","HTTPResponse requires established inspected TLS socket");
    if(!method||(method->kind!=PY3_SOBJ_NONE&&(!so_is_text(method)||!so_url_token(method->text)||strlen(method->text)>32)))return so_err("TypeError","invalid response request method");
    SORef r=so_url_obj("native.url.response");SOValue *v=so_get(r);
    if(!v||!so_put_name(v,"_raw_socket",sock->identity)||!so_url_field(r,"_raw_method",method->kind==PY3_SOBJ_NONE?"GET":method->text))return 0;
    return r;
}
static inline SORef so_http_response_begin(SOValue *r){
    if(!so_url_tag(r,"native.url.response"))return so_err("TypeError","HTTPResponse required");
    if(r->exhausted)return so_err("HTTPException","HTTPResponse is closed");
    if(so_named(r,"_body"))return r->identity;
    if(r->held)return so_err("RuntimeError","HTTPResponse begin already in progress");
    SOValue *sock=so_get(so_named(r,"_raw_socket")),*method=so_get(so_named(r,"_raw_method"));SOWire *w=so_ws_wire(sock);SOHTTP *h=w?w->http:NULL;
    if(!w||!h||!w->tls||w->fd<0||!w->tls_handshake||w->tls_response_pending||h->raw_send_active||h->raw_read_active||h->timeout_ms<=0||!so_is_text(method))return so_err("HTTPException","TLS response socket unavailable");
    size_t slot=0;while(slot<SO_URL_JOBS&&so_url_jobs[slot])slot++;
    if(slot==SO_URL_JOBS||so_url_sequence>=INT_MAX/SO_URL_JOBS)return so_err("HTTPException","outbound response capacity exhausted");
    if(!so_url_init())return so_err("RuntimeError","HTTP response runtime unavailable");
    SOUrlJob *j=calloc(1,sizeof(*j));if(!j)return 0;
    j->client=1;j->stage=3;j->timeout=(long)h->timeout_ms;j->url=strdup("");j->method=strdup(method->text);atomic_init(&j->done,0);
    j->token=(unsigned long long)(++so_url_sequence)*SO_URL_JOBS+slot;SORef ticket=so_num(PY3_SOBJ_INT,(long long)j->token);
    if(!j->url||!j->method||!ticket||!so_put_name(r,"_raw_ticket",ticket)){so_url_free(j);return 0;}
    pthread_attr_t attr;if(pthread_attr_init(&attr)){so_url_free(j);return 0;}
    pthread_t th;int rc=pthread_attr_setdetachstate(&attr,PTHREAD_CREATE_DETACHED);
    if(!rc){j->raw_tls=w->tls;j->raw_fd=w->fd;rc=pthread_create(&th,&attr,so_url_worker,j);}
    pthread_attr_destroy(&attr);
    if(rc){j->raw_tls=NULL;so_url_free(j);return so_err("HTTPException","response worker unavailable");}
    w->tls=NULL;w->fd=-1;w->tls_response_pending=1;r->held=1;so_url_jobs[slot]=j;return r->identity;
}
static inline SORef so_http_response_poll(SOValue *r,int *pending){
    if(!so_url_tag(r,"native.url.response"))return so_err("TypeError","HTTPResponse required");
    if(!r->held&&so_named(r,"_body"))return so_new(PY3_SOBJ_NONE);
    SOValue *ticket=so_get(so_named(r,"_raw_ticket"));
    if(!r->held||!ticket||ticket->kind!=PY3_SOBJ_INT||ticket->num<SO_URL_JOBS)return so_err("HTTPException","no HTTPResponse begin pending");
    size_t slot=(size_t)ticket->num%SO_URL_JOBS;SOUrlJob *j=so_url_jobs[slot];
    if(!j||j->stage!=3||j->token!=(unsigned long long)ticket->num)return so_err("HTTPException","response job expired");
    if(!atomic_load_explicit(&j->done,memory_order_acquire)){*pending=1;return 0;}
    SOValue *sock=so_get(so_named(r,"_raw_socket"));SOWire *w=so_ws_wire(sock);
    SORef value=so_url_response(j);SOValue *v=so_get(value);int ok=v&&v->kind==PY3_SOBJ_OBJECT;
    if(ok){const char *names[]={"status","code","headers","_body","url","reason"};for(size_t i=0;i<sizeof(names)/sizeof(*names);i++){SORef x=so_named(v,names[i]);if(!x||!so_put_name(r,names[i],x)){ok=0;break;}}}
    if(w&&w->tls_response_pending){w->tls_response_pending=0;if(ok&&j->keep){w->tls=j->raw_tls;w->fd=j->raw_fd;j->raw_tls=NULL;}else w->tls_handshake=w->tls_inspect=w->tls_observed=0;}
    r->held=0;so_url_jobs[slot]=NULL;so_url_free(j);
    if(!ok)return v&&v->kind==PY3_SOBJ_ERROR?value:so_err("HTTPException","response parsing failed");return so_new(PY3_SOBJ_NONE);
}
static inline SORef so_http_client_header(SOValue *r,SOValue *name,SORef fallback){
    if(!r||!so_is_text(name))return so_err("TypeError","HTTP response and header name required");
    SOValue *hdr=so_get(so_named(r,"headers")),*rows=so_get(so_named(hdr,"rows"));
    SORef nil=so_new(PY3_SOBJ_NONE),matches=so_http_headers(rows,name,nil,1);SOValue *v=so_get(matches);
    if(!v||v->kind==PY3_SOBJ_ERROR)return matches;if(v->kind==PY3_SOBJ_NONE)return fallback;
    SOBuf out={0};for(size_t i=0;i<v->count;i++){SOValue *s=so_get(v->items[i].v);if(!so_is_text(s)||(i&&!so_bs(&out,", "))||!so_bs(&out,s->text)){free(out.p);return 0;}}
    SORef result=so_text(PY3_SOBJ_STR,out.p?out.p:"");free(out.p);return result;
}
static inline SORef so_url_dispatch(const char *cmd,SORef *a,size_t n,int *handled,int *pending){*handled=1;*pending=0;SOValue *x=n?so_get(a[0]):NULL,*y=n>1?so_get(a[1]):NULL;SOValue *resp=so_url_response_value(x);
 if(!strcmp(cmd,"tls_wrap_socket")&&n==4)return so_tls_wrap_socket(x,y,so_get(a[2]),so_get(a[3]));
 if(!strcmp(cmd,"tls_wrap_poll")&&n==1)return so_tls_wrap_poll(x,pending);
 if(!strcmp(cmd,"tls_server_wrap")&&n==3)return so_tls_server_wrap(x,y,so_get(a[2]));
 if(!strcmp(cmd,"tls_server_handshake_poll")&&n==1)return so_tls_server_handshake(x,pending);
 if(!strcmp(cmd,"http_response_new")&&n==2)return so_http_response_new(x,y);
 if(!strcmp(cmd,"http_response_begin")&&n==1)return so_http_response_begin(x);
 if(!strcmp(cmd,"http_response_poll")&&n==1)return so_http_response_poll(x,pending);
 if(!strcmp(cmd,"http_client_new")&&n==5)return so_http_client_new(x,y,so_get(a[2]),so_get(a[3]),so_get(a[4]));
 if(!strcmp(cmd,"http_client_is")&&n==1)return so_num(PY3_SOBJ_BOOL,so_http_client_is(x));
 if(!strcmp(cmd,"http_client_connect")&&n==1)return so_http_client_connect(x);
 if(!strcmp(cmd,"http_client_peer")&&n==2)return so_http_client_peer(x,y);
 if(!strcmp(cmd,"http_client_request")&&n==6)return so_http_client_request(x,y,so_get(a[2]),so_get(a[3]),so_get(a[4]),so_get(a[5]));
 if(!strcmp(cmd,"http_client_poll")&&n==1)return so_http_client_poll(x,pending);
 if(!strcmp(cmd,"http_client_response")&&n==1)return so_http_client_response(x);
 if(!strcmp(cmd,"http_client_close")&&n==1)return so_http_client_close(x);
 if(!strcmp(cmd,"http_client_getheader")&&n==3)return so_http_client_header(resp,y,a[2]);
 if(!strcmp(cmd,"http_client_getheaders")&&n==1&&resp)return so_named(so_get(so_named(resp,"headers")),"rows");
 if(!strcmp(cmd,"url_parse")&&n==1)return so_url_parse(x,0);if(!strcmp(cmd,"url_split")&&n==1)return so_url_parse(x,1);if(!strcmp(cmd,"url_query")&&n==2)return so_url_query(x,y);if(!strcmp(cmd,"url_quote")&&n==2)return so_url_quote(x,y,0);if(!strcmp(cmd,"url_quote_plus")&&n==2)return so_url_quote(x,y,1);if(!strcmp(cmd,"url_unquote")&&n==1&&so_is_text(x))return so_url_decode(x->text,strlen(x->text),0);if(!strcmp(cmd,"url_unquote_plus")&&n==1&&so_is_text(x))return so_url_decode(x->text,strlen(x->text),1);if(!strcmp(cmd,"url_encode_query")&&n==1)return so_url_encode_query(x);
 if(!strcmp(cmd,"url_request")&&n==4)return so_url_request(x,y,so_get(a[2]),so_get(a[3]));if(!strcmp(cmd,"url_start")&&n==2)return so_url_start(x,y);if(!strcmp(cmd,"url_start_private")&&n==3)return so_url_start_ex(x,y,so_get(a[2]));if(!strcmp(cmd,"ip_address")&&n==1)return so_ip_address(x);
 if(!strcmp(cmd,"url_poll")&&n==1){if(!x||x->kind!=PY3_SOBJ_INT||x->num<SO_URL_JOBS)return so_err("RuntimeError","invalid HTTP ticket");size_t slot=(size_t)x->num%SO_URL_JOBS;SOUrlJob *j=so_url_jobs[slot];if(!j||j->token!=(unsigned long long)x->num)return so_err("RuntimeError","HTTP ticket expired");if(!atomic_load_explicit(&j->done,memory_order_acquire)){*pending=1;return 0;}SORef r=so_url_response(j);so_url_jobs[slot]=NULL;so_url_free(j);return r;}
 if(so_url_tag(x,"native.url.headers")&&n==3&&(!strcmp(cmd,"get")||!strcmp(cmd,"url_get_all")))return so_http_headers(so_get(so_named(x,"rows")),y,a[2],!strcmp(cmd,"url_get_all"));
 if(so_url_tag(x,"native.url.headers")&&n==1&&!strcmp(cmd,"items"))return so_named(x,"rows");
 if(!strcmp(cmd,"is_url_response")&&n==1)return so_num(PY3_SOBJ_BOOL,resp!=NULL);if(!strcmp(cmd,"url_getcode")&&n==1&&resp)return so_named(resp,"code");if(!strcmp(cmd,"url_geturl")&&n==1&&resp)return so_named(resp,"url");if(!strcmp(cmd,"url_read")&&n==2)return so_url_read(x,y);if(!strcmp(cmd,"url_close")&&n==1&&resp){if(resp->held)return so_err("RuntimeError","response begin in progress");SORef empty=so_bytes_new("",0);if(!empty||!so_put_name(resp,"_body",empty))return 0;resp->cursor=0;resp->exhausted=1;return so_new(PY3_SOBJ_NONE);}
 if(!strcmp(cmd,"attr:closed")&&n==1&&resp)return so_num(PY3_SOBJ_BOOL,resp->exhausted);
 if(!strncmp(cmd,"attr:",5)&&n==1&&resp){SORef r=so_named(resp,cmd+5);if(r)return r;}
 if(!strcmp(cmd,"attr:reason")&&n==1&&x&&x->kind==PY3_SOBJ_EXC&&x->count){SOValue *e=so_get(x->items[0].v);if(e&&e->kind==PY3_SOBJ_ERROR&&!strcmp(e->tag,"URLError"))return so_text(PY3_SOBJ_STR,e->text);}
 if(!strncmp(cmd,"url_",4))return so_err("TypeError","invalid outbound HTTP operation or receiver");
 *handled=0;return 0;}
#endif
