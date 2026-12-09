/* Experimental same-thread, two-evaluator link witness. No application logic. */
#define _GNU_SOURCE
#include <ucontext.h>
#include <sys/mman.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

extern int b03v_caller_main(int, char **);
extern int b03v_worker_main(int, char **);
static ucontext_t caller, worker;
static pthread_t owner;
static int state; /* 0 new, 1 running, 2 replied, 3 stopping, 4 done */
static unsigned target, nargs, counts[256];
static const char **args;
static const size_t *sizes;
static char *answer;
static size_t answer_len;
static int worker_rc;
static void fail(const char *why) { fprintf(stderr,"B03V_LINK_ABI: %s\n",why); fflush(stderr); _Exit(97); }
static void owned(void) { if (!pthread_equal(owner,pthread_self())) fail("cross-thread bridge refused"); }
static void switch_to(ucontext_t *from,ucontext_t *to) { if(swapcontext(from,to)) fail("context switch failed"); }
static void worker_entry(void) {
    char a[]="b03v-worker", b[]="+RTS", c[]="--threads", d[]="1", e[]="--gpu", f[]="off", g[]="-RTS";
    char *argv[]={a,b,c,d,e,f,g,NULL};
    worker_rc=b03v_worker_main(7,argv);
    if(state!=3) fail("worker exited without shutdown");
    state=4; switch_to(&worker,&caller); fail("worker resumed after exit");
}
char *b03v_call(unsigned id,unsigned n,const char **v,const size_t *lens,size_t *out_n) {
    owned(); if(!id || id>=256 || n>256 || (state!=0 && state!=2) || answer) fail("invalid or reentrant call");
    if(state==0) {
        long page=sysconf(_SC_PAGESIZE); size_t size=16u*1024u*1024u;
        if(page<=0) fail("page size");
        char *p=mmap(NULL,size+2*(size_t)page,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
        if(p==MAP_FAILED || mprotect(p+page,size,PROT_READ|PROT_WRITE)) fail("stack allocation");
        if(getcontext(&worker)) fail("getcontext");
        worker.uc_stack.ss_sp=p+page; worker.uc_stack.ss_size=size; worker.uc_link=NULL;
        makecontext(&worker,worker_entry,0);
    }
    target=id; nargs=n; args=v; sizes=lens; state=1; counts[id]++;
    switch_to(&caller,&worker);
    if(state!=2 || !answer) fail("missing reply");
    char *r=answer; *out_n=answer_len; answer=NULL; args=NULL; sizes=NULL; return r;
}
unsigned b03v_wait(void) { owned(); if(state==3) return 0; if(state!=1) fail("wait without request"); return target; }
const char *b03v_arg(unsigned i,size_t *n) { owned(); if(state!=1 || i>=nargs) fail("argument outside call"); *n=sizes[i]; return args[i]; }
void b03v_reply(const char *p,size_t n) {
    owned(); if(state!=1 || !p || answer || n>16777216u) fail("invalid reply");
    if(getenv("B03V_LINK_REFUSE_REPLY")) fail("negative-control reply refused");
    answer=malloc(n+1); if(!answer) fail("reply allocation"); memcpy(answer,p,n); answer[n]=0; answer_len=n;
    state=2; switch_to(&worker,&caller);
    if(state!=1 && state!=3) fail("invalid resume");
}
int main(void) {
    owner=pthread_self();
    char a[]="b03v-caller", b[]="+RTS", c[]="--threads", d[]="1", e[]="--gpu", f[]="off", g[]="-RTS";
    char *argv[]={a,b,c,d,e,f,g,NULL};
    int rc=b03v_caller_main(7,argv);
    if(rc || state!=2) fail("caller failed or no calls exercised");
    state=3; switch_to(&caller,&worker); if(state!=4 || worker_rc) fail("worker shutdown failed");
    FILE *fout=fopen("bridge-receipt.txt","w"); if(!fout) fail("receipt open");
    for(unsigned i=1;i<256;i++) if(counts[i]) fprintf(fout,"%u %u\n",i,counts[i]);
    if(fclose(fout)) fail("receipt close");
    return 0;
}
