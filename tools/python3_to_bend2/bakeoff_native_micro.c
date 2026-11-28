/* Standalone Linux prototypes. These are NOT the SEH implementation or a
 * claim of Bend ABI compatibility. They isolate the native kernel ceiling. */
#define _GNU_SOURCE
#include "bakeoff_primitives.h"
#include <errno.h>
#include <stdio.h>
#include <time.h>
#include <stdatomic.h>
#include <pthread.h>
#include <unistd.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/eventfd.h>
#include <sys/epoll.h>
#include <json-c/json.h>
#include <openssl/evp.h>

static uint64_t ns(clockid_t id){struct timespec t;if(clock_gettime(id,&t))abort();return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static void check(int ok){if(!ok){fprintf(stderr,"native prototype assertion failed\n");exit(2);}}
static void *alloc(size_t n){void *p=malloc(n?n:1);check(p!=NULL);return p;}
static unsigned char *fixture(size_t n){unsigned char *p=alloc(n);for(size_t i=0;i<n;i++)p[i]=(unsigned char)(i*73+19);return p;}
static char *encode(const unsigned char *p,size_t n){char *s=alloc(4*((n+2)/3)+1);s[bk_encode(p,n,s)]=0;return s;}
static const unsigned char key[4]={17,42,193,255};
typedef struct {size_t refs,n; unsigned char bytes[];} Buffer;
static Buffer *new_buffer(const unsigned char *src,size_t n){Buffer *b=alloc(sizeof(*b)+n);b->refs=1;b->n=n;memcpy(b->bytes,src,n);return b;}
static Buffer *retain(Buffer *b){check(b->refs>0);b->refs++;return b;}
static void release(Buffer *b){check(b->refs>0);if(!--b->refs)free(b);}
typedef struct {Buffer *owner;size_t offset,n;} Slice;
static Slice slice(Buffer *b,size_t off,size_t n){check(off<=b->n&&n<=b->n-off);return (Slice){retain(b),off,n};}
static void primitive(const char *mode,size_t n){
    unsigned char *data=fixture(n),*out=NULL;char *b64=encode(data,n),*text=NULL,*raw=NULL;size_t len=0;
    if(!strcmp(mode,"native_json_decode")){
        size_t cap=strlen(b64)+64;raw=alloc(cap);snprintf(raw,cap,"{\"data\":\"%s\",\"id\":\"bench\",\"op\":\"data\"}",b64);
    }
    uint64_t start=ns(CLOCK_MONOTONIC);
    if(!strcmp(mode,"contiguous_mask")){
        out=alloc(n);memcpy(out,data,n);bk_mask(out,n,key);len=n;
    }else if(!strcmp(mode,"refcount_mask")){
        Buffer *b=new_buffer(data,n),*held=retain(b);release(b);
        bk_mask(held->bytes,n,key);out=alloc(n);memcpy(out,held->bytes,n);len=n;release(held);
    }else if(!strcmp(mode,"slice_mask")){
        Buffer *b=new_buffer(data,n);bk_mask(b->bytes,n,key);
        Slice a=slice(b,0,n/2),c=slice(b,n/2,n-n/2);release(b);
        /* Consumers retain each view after the original owner is released. */
        out=alloc(n);memcpy(out,a.owner->bytes+a.offset,a.n);memcpy(out+a.n,c.owner->bytes+c.offset,c.n);len=n;
        release(a.owner);release(c.owner);
    }else if(!strcmp(mode,"native_b64_encode_kernel")){
        text=encode(data,n);
    }else if(!strcmp(mode,"openssl_b64_encode")){
        text=alloc(4*((n+2)/3)+1);int z=EVP_EncodeBlock((unsigned char*)text,data,(int)n);check(z>=0);text[z]=0;
    }else if(!strcmp(mode,"native_b64_decode_kernel")){
        out=alloc(n+3);check(bk_decode(b64,strlen(b64),out,&len));check(len==n);
    }else if(!strcmp(mode,"openssl_b64_decode")){
        size_t k=strlen(b64);out=alloc(k/4*3+1);int z=EVP_DecodeBlock(out,(unsigned char*)b64,(int)k);check(z>=0);len=(size_t)z;
        if(k&&b64[k-1]=='=')len--;
        if(k>1&&b64[k-2]=='=')len--;
        check(len==n);
    }else if(!strcmp(mode,"native_json_decode")){
        json_tokener *tok=json_tokener_new();check(tok!=NULL);json_tokener_set_flags(tok,JSON_TOKENER_STRICT);
        json_object *obj=json_tokener_parse_ex(tok,raw,(int)strlen(raw)),*v=NULL;
        check(obj&&json_tokener_get_error(tok)==json_tokener_success&&json_object_object_get_ex(obj,"data",&v)&&json_object_is_type(v,json_type_string));
        size_t k=json_object_get_string_len(v);text=alloc(k+1);memcpy(text,json_object_get_string(v),k+1);json_object_put(obj);json_tokener_free(tok);
    }else if(!strcmp(mode,"native_json_encode")){
        /* Includes Base64, matching the source-derived Bend data-frame path. */
        char *encoded=encode(data,n);json_object *obj=json_object_new_object();check(obj!=NULL);
        json_object_object_add(obj,"data",json_object_new_string(encoded));json_object_object_add(obj,"id",json_object_new_string("bench"));json_object_object_add(obj,"op",json_object_new_string("data"));
        const char *s=json_object_to_json_string_ext(obj,JSON_C_TO_STRING_PLAIN|JSON_C_TO_STRING_NOSLASHESCAPE);
        text=alloc(strlen(s)+1);strcpy(text,s);json_object_put(obj);free(encoded);
    }else{check(0);}
    uint64_t elapsed=ns(CLOCK_MONOTONIC)-start;
    if(out){check(len==n);text=encode(out,len);free(out);}
    printf("%zu:%llu\n%s\n",n,(unsigned long long)(elapsed/1000),text);
    free(text);free(raw);free(b64);free(data);
}
/* Queue notification prototype: producer alternates readable socket and
 * eventfd, waits for an acknowledgement before next event. No FD recycling
 * until both threads have joined. Neither descriptor is shared with Bend. */
enum {N=200};
typedef struct {int sock[2],notify,ack;atomic_uint_fast64_t sent;uint64_t elapsed[N];int kind;} Sched;
static void exact_write(int fd,const void *p,size_t n){ssize_t z;do{z=write(fd,p,n);}while(z<0&&errno==EINTR);check(z==(ssize_t)n);}
static void exact_read(int fd,void *p,size_t n){ssize_t z;do{z=read(fd,p,n);}while(z<0&&errno==EINTR);check(z==(ssize_t)n);}
static void *produce(void *arg){Sched *s=arg;uint64_t one=1,v;unsigned char b=7;struct timespec pause={0,1000000};
    for(int i=0;i<N;i++){
        nanosleep(&pause,NULL);atomic_store_explicit(&s->sent,ns(CLOCK_MONOTONIC),memory_order_release);
        if(i%2)exact_write(s->notify,&one,sizeof(one));else exact_write(s->sock[0],&b,1);
        exact_read(s->ack,&v,sizeof(v));check(v==1);
    }return NULL;
}
static void consume(Sched *s,int i,int channel){uint64_t v=0,one=1;unsigned char b=0;check(channel==i%2);
    if(channel){exact_read(s->notify,&v,sizeof(v));check(v==1);}else{exact_read(s->sock[1],&b,1);check(b==7);}
    s->elapsed[i]=ns(CLOCK_MONOTONIC)-atomic_load_explicit(&s->sent,memory_order_acquire);exact_write(s->ack,&one,sizeof(one));
}
static void *split_socket(void *arg){Sched *s=arg;for(int i=0;i<N;i+=2)consume(s,i,0);return NULL;}
static void *split_queue(void *arg){Sched *s=arg;for(int i=1;i<N;i+=2)consume(s,i,1);return NULL;}
static int cmp(const void *a,const void *b){uint64_t x=*(const uint64_t*)a,y=*(const uint64_t*)b;return (x>y)-(x<y);}
static void schedule(const char *mode){Sched s={0};check(socketpair(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0,s.sock)==0);s.notify=eventfd(0,EFD_CLOEXEC);s.ack=eventfd(0,EFD_CLOEXEC);check(s.notify>=0&&s.ack>=0);
    int ep=-1,kind=!strcmp(mode,"epoll_ready")?1:!strcmp(mode,"split_readers")?2:0;
    if(kind==1){ep=epoll_create1(EPOLL_CLOEXEC);check(ep>=0);struct epoll_event e={.events=EPOLLIN,.data.u32=0};check(!epoll_ctl(ep,EPOLL_CTL_ADD,s.sock[1],&e));e.data.u32=1;check(!epoll_ctl(ep,EPOLL_CTL_ADD,s.notify,&e));}
    uint64_t start=ns(CLOCK_MONOTONIC),cpu=ns(CLOCK_PROCESS_CPUTIME_ID);pthread_t producer,t1,t2;check(!pthread_create(&producer,NULL,produce,&s));
    if(kind==2){check(!pthread_create(&t1,NULL,split_socket,&s));check(!pthread_create(&t2,NULL,split_queue,&s));check(!pthread_join(t1,NULL));check(!pthread_join(t2,NULL));}
    else for(int i=0;i<N;i++){
        int channel;
        if(kind==1){struct epoll_event e;int r;do{r=epoll_wait(ep,&e,1,3000);}while(r<0&&errno==EINTR);check(r==1);channel=(int)e.data.u32;}
        else {struct pollfd f[2]={{s.sock[1],POLLIN,0},{s.notify,POLLIN,0}};int r;do{r=poll(f,2,3000);}while(r<0&&errno==EINTR);check(r==1);channel=(f[1].revents&POLLIN)?1:0;}
        consume(&s,i,channel);
    }
    check(!pthread_join(producer,NULL));uint64_t cp=ns(CLOCK_PROCESS_CPUTIME_ID)-cpu,wall=ns(CLOCK_MONOTONIC)-start;
    if(ep>=0)close(ep);
    close(s.sock[0]);close(s.sock[1]);close(s.notify);close(s.ack);
    qsort(s.elapsed,N,sizeof(uint64_t),cmp);
    printf("{\"verified_events\":%d,\"median_wake_usec\":%.3f,\"p95_wake_usec\":%.3f,\"cpu_cores\":%.6f,\"scope\":\"native_socketpair_eventfd_prototype\"}\n",N,(s.elapsed[N/2-1]+s.elapsed[N/2])/2000.,s.elapsed[N*95/100-1]/1000.,(double)cp/wall);
}
int main(int argc,char **argv){check(argc==2);const char *mode=argv[1];
    if(!strcmp(mode,"poll_ready")||!strcmp(mode,"epoll_ready")||!strcmp(mode,"split_readers")){schedule(mode);return 0;}
    size_t sizes[]={64,1024,65536,1048576};for(size_t i=0;i<sizeof(sizes)/sizeof(sizes[0]);i++)primitive(mode,sizes[i]);return 0;
}
