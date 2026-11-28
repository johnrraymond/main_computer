/* Bend 2.0.40 experimental native effects. The ABI is version pinned.
 * No persistent native handles: all buffers are freed before returning.
 * build generator inlines the reusable header here. */
/* BAKEOFF_PRIMITIVES */
#ifdef CID(BakeClock.us)
static Term bk_clock(Env e, Term *f, IoWork *w) {
    return (Term)(uint32_t)(io_tick()/1000ull);
}
static void __attribute__((constructor)) bk_clock_register(void){io_eff(CID(BakeClock.us),bk_clock);}
#endif
#ifdef CID(BakeBytes.encode)
static Term bk_b64_encode(Env e, Term *f, IoWork *w) {
    u64 n=0;
    char *buf=io_cbuf(e,f[0],&n,CID(Con));
    if(!buf)abort();
    char *out=io_mem(malloc(4*((n+2)/3)+1));
    size_t len=bk_encode((unsigned char*)buf,(size_t)n,out);
    Term result=io_str(e,out,len);
    free(out);free(buf);return result;
}
static void __attribute__((constructor)) bk_encode_register(void){io_eff(CID(BakeBytes.encode),bk_b64_encode);}
#endif
#ifdef CID(BakeBytes.decode)
static Term bk_b64_decode(Env e, Term *f, IoWork *w) {
    u64 n=0;
    char *buf=io_cstr(e,f[0],&n);
    unsigned char *out=io_mem(malloc((size_t)n/4*3+1));
    size_t len=0;
    int ok=bk_decode(buf,(size_t)n,out,&len);
    Term result=ok?io_box(e,CID(Some),io_list(e,(char*)out,len)):term_pak(CID(None),0);
    free(out);free(buf);return result;
}
static void __attribute__((constructor)) bk_decode_register(void){io_eff(CID(BakeBytes.decode),bk_b64_decode);}
#endif
#ifdef CID(BakeBytes.mask)
static Term bk_mask_run(Env e,Term *f,IoWork *w){
    u64 n=0;char *buf=io_cbuf(e,f[0],&n,CID(Con));
    if(!buf)abort();
    unsigned char key[4]={(unsigned char)f[1],(unsigned char)f[2],(unsigned char)f[3],(unsigned char)f[4]};
    bk_mask((unsigned char*)buf,n,key);
    Term out=io_list(e,buf,n);free(buf);return out;
}
static void __attribute__((constructor)) bk_mask_register(void){io_eff(CID(BakeBytes.mask),bk_mask_run);}
#endif
#ifdef CID(BakeBytes.read_masked)
/* One affine socket owner; receive only the exact requested mask+payload.
 * A timeout or disconnect is terminal to this frame, just like LabWire.read.
 * Limit is checked before allocation, including the four mask bytes. */
static Term bk_read_finish(Env e,IoWork *w,int ok){
    Term r=term_pak(CID(None),0);
    if(ok){
        bk_mask((unsigned char*)w->data+4,w->size-4,(unsigned char*)w->data);
        r=io_box(e,CID(Some),io_list(e,w->data+4,w->size-4));
    }
    free(w->data);w->data=NULL;
    return io_tup(e,io_hand(w->hand),r);
}
static Term bk_read_more(Env e,IoWork *w){
    while((u64)w->made<w->size){
        if(io_tick()>=w->time)return bk_read_finish(e,w,0);
        ssize_t n=recv((int)w->hand,w->data+w->made,w->size-(u64)w->made,0);
        if(n>0){w->made+=n;continue;}
        if(n<0&&errno==EINTR)continue;
        if(n<0&&(errno==EAGAIN||errno==EWOULDBLOCK))return io_wait_on(w,(int)w->hand,POLLIN,w->time,bk_read_more);
        return bk_read_finish(e,w,0);
    }
    return bk_read_finish(e,w,1);
}
static Term bk_read_run(Env e,Term *f,IoWork *w){
    w->hand=(intptr_t)io_hand_v(f[0]);w->made=0;w->data=NULL;
    w->size=(u64)(u32)f[1]+4;
    if(w->size>2105348ull||!f[2])return bk_read_finish(e,w,0);
    w->time=io_until(f[2]);w->data=io_mem(malloc((size_t)w->size));
    return bk_read_more(e,w);
}
static void __attribute__((constructor)) bk_read_register(void){io_eff(CID(BakeBytes.read_masked),bk_read_run);}
#endif
#ifdef CID(BakeClock.end_list)
static Term bk_end_list(Env e,Term *f,IoWork *w){return io_tup(e,f[0],(Term)(uint32_t)(io_tick()/1000ull));}
static void __attribute__((constructor)) bk_end_list_register(void){io_eff(CID(BakeClock.end_list),bk_end_list);}
#endif
#ifdef CID(BakeClock.end_text)
static Term bk_end_text(Env e,Term *f,IoWork *w){return io_tup(e,f[0],(Term)(uint32_t)(io_tick()/1000ull));}
static void __attribute__((constructor)) bk_end_text_register(void){io_eff(CID(BakeClock.end_text),bk_end_text);}
#endif
#ifdef CID(BakeClock.end_maybe)
static Term bk_end_maybe(Env e,Term *f,IoWork *w){return io_tup(e,f[0],(Term)(uint32_t)(io_tick()/1000ull));}
static void __attribute__((constructor)) bk_end_maybe_register(void){io_eff(CID(BakeClock.end_maybe),bk_end_maybe);}
#endif

#ifdef CID(BakeWake.wait_one)
/* Version-pinned channel readiness bridge. v2.0.40 ChanRow is six Term
 * words (room,size,items,shut,wait,tail). Channels run on the same IO loop;
 * no borrowed heap pointer survives a park. Each parked request retains
 * its input handles until completion. Not a stable public ABI. */
#include <sys/epoll.h>
#include <sys/eventfd.h>
typedef struct BkWait {
    struct BkWait *next;
    Term channels[2];
    int count,fd,ep,signal;
    u64 deadline;
} BkWait;
static BkWait *bk_waiters;
_Static_assert(sizeof(Term)==8,"unsupported channel row word size");
static int bk_chan_ready(Env e,Term ch){
    u64 loc=term_peek(e.mem,ch);
    return e.mem[loc+1]!=0||e.mem[loc+3]!=0;
}
static int bk_any_ready(Env e,BkWait *r){
    for(int i=0;i<r->count;i++)if(bk_chan_ready(e,r->channels[i]))return 1;
    return 0;
}
static Term bk_wake_finish(Env e,IoWork *w,BkWait *r,u32 status){
    BkWait **p=&bk_waiters;
    while(*p&&*p!=r)p=&(*p)->next;
    if(*p==r)*p=r->next;
    if(r->ep>=0)close(r->ep);
    if(r->signal>=0)close(r->signal);
    for(int i=0;i<r->count;i++)term_drop(e,r->channels[i]);
    int fd=r->fd;free(r);w->data=NULL;
    return io_tup(e,io_hand(fd),(Term)status);
}
static Term bk_wake_more(Env e,IoWork *w){
    BkWait *r=(BkWait*)w->data;struct epoll_event events[2];int count;
    do{count=epoll_wait(r->ep,events,2,0);}while(count<0&&errno==EINTR);
    if(count<0)return bk_wake_finish(e,w,r,3);
    /* Prioritize a readable socket when both the socket and queue are ready.
     * The next owner turn checks the stop and data queues first. */
    for(int i=0;i<count;i++)if(events[i].data.u32==1)return bk_wake_finish(e,w,r,1);
    if(count||bk_any_ready(e,r))return bk_wake_finish(e,w,r,2);
    if(r->deadline&&io_tick()>=r->deadline)return bk_wake_finish(e,w,r,0);
    return io_wait_on(w,r->ep,POLLIN,r->deadline,bk_wake_more);
}
static Term bk_wake_start(Env e,Term *f,IoWork *w,int count){
    BkWait *r=io_mem(calloc(1,sizeof(*r)));r->count=count;r->fd=(int)io_hand_v(f[0]);r->ep=-1;r->signal=-1;
    for(int i=0;i<count;i++)r->channels[i]=f[i+1];
    u32 ms=(u32)f[count+1];r->deadline=ms?io_until(ms):0;w->data=(char*)r;
    struct pollfd p={.fd=r->fd,.events=POLLIN};int ready;
    do{ready=poll(&p,1,0);}while(ready<0&&errno==EINTR);
    if(ready<0)return bk_wake_finish(e,w,r,3);
    if(ready>0)return bk_wake_finish(e,w,r,1);
    if(bk_any_ready(e,r))return bk_wake_finish(e,w,r,2);
    r->ep=epoll_create1(EPOLL_CLOEXEC);
    r->signal=eventfd(0,EFD_NONBLOCK|EFD_CLOEXEC);
    if(r->ep<0||r->signal<0)return bk_wake_finish(e,w,r,3);
    struct epoll_event ev={.events=EPOLLIN,.data.u32=1};
    if(epoll_ctl(r->ep,EPOLL_CTL_ADD,r->fd,&ev))return bk_wake_finish(e,w,r,3);
    ev.data.u32=2;
    if(epoll_ctl(r->ep,EPOLL_CTL_ADD,r->signal,&ev))return bk_wake_finish(e,w,r,3);
    /* Register and park in the same loop turn as the ready-state check. */
    r->next=bk_waiters;bk_waiters=r;
    return bk_wake_more(e,w);
}
static Term bk_wake_one(Env e,Term *f,IoWork *w){return bk_wake_start(e,f,w,1);}
static Term bk_wake_two(Env e,Term *f,IoWork *w){return bk_wake_start(e,f,w,2);}
static Term bk_wake_notify(Env e,Term *f,IoWork *w){
    u64 loc=term_peek(e.mem,f[0]);
    for(BkWait *r=bk_waiters;r;r=r->next){
        for(int i=0;i<r->count;i++){
            if(term_peek(e.mem,r->channels[i])==loc){
                uint64_t one=1;ssize_t n;
                do{n=write(r->signal,&one,sizeof(one));}while(n<0&&errno==EINTR);
                /* EAGAIN means the notifier is already readable. Other
                 * failures violate our single-loop descriptor lifetime. */
                if(n!=(ssize_t)sizeof(one)&&!(n<0&&errno==EAGAIN))abort();
                break;
            }
        }
    }
    term_drop(e,f[0]);return term_pak(CID(Unit),0);
}
static void __attribute__((constructor)) bk_wake_register(void){
    io_eff(CID(BakeWake.wait_one),bk_wake_one);
    io_eff(CID(BakeWake.wait_two),bk_wake_two);
    io_eff(CID(BakeWake.notify),bk_wake_notify);
}
#endif
