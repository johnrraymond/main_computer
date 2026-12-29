/* Isolated B03V6B native scheduler mailbox. No Bend heap values cross this ABI. */
#define _POSIX_C_SOURCE 200809L
#include <pthread.h>
#include <errno.h>
#include <time.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "b03v6_parts.h"

typedef struct Request Request;
struct Request { Request *next,*prev,*qnext; unsigned ticket,from,to,id,n,state; char **args; size_t *sizes; char *reply; size_t length; };
enum { QUEUED, RUNNING, REPLIED };
static pthread_mutex_t lock=PTHREAD_MUTEX_INITIALIZER;
static pthread_t threads[B03V6_PARTS];
/* A pump with nothing claimable cond-waits, but the bound is adaptive.
 * While serve work is in flight in this part (claimed, not completed),
 * the pump task blocking in C can starve those serve tasks in its own
 * evaluator, so it returns immediately and the Bend pump idle branch
 * IO.sleep(1)s, yielding the evaluator to those serve tasks; SLH init
 * hops fell when this bound was a flat 25 ms. With nothing in
 * flight the part is truly idle and waits 25 ms, so ~700 idle pumps do
 * not convoy on the mailbox mutex. Submission signals the exact part's
 * pump condition either way, so claim latency is not bound by this. */
#define B03V6_IDLE_WAIT_NS 2000000L
/* An awaiter cond-waits up to 10 ms for its reply; completion broadcasts
 * to the waiting part, and a nested submission to that part also wakes it
 * (then the bound drops to 200 us while nested work is queued), so it
 * returns to its evaluator promptly either way. The bound only caps how
 * long it can pause its evaluator's socket/timer tasks; at 2 ms, dozens
 * of awaiters churned tens of thousands of wakeups a second. */
#define B03V6_AWAIT_WAIT_NS 2000000L
static pthread_cond_t pump_wake[B03V6_PARTS], reply_wake[B03V6_PARTS];
static unsigned started[B03V6_PARTS], active[B03V6_PARTS], counts[B03V6_TARGETS+2], stopping, next_ticket=2, pending, peak_pending;
static Request *head, *tail;
static Request *qhead[B03V6_PARTS], *qtail[B03V6_PARTS];
static Request **tickets; static unsigned tickets_cap;
static FILE *trace;
static void record(const char *event,Request *r){if(trace){fprintf(trace,"{\"event\":\"%s\",\"ticket\":%u,\"from\":%u,\"to\":%u,\"target\":%u,\"pending\":%u}\n",event,r->ticket,r->from,r->to,r->id,pending);fflush(trace);}}
static void fail(const char *why){fprintf(stderr,"B03V6_ABI: %s\n",why);fflush(stderr);_Exit(97);}
static void enter(void){if(pthread_mutex_lock(&lock))fail("mailbox lock");}
static void leave(void){if(pthread_mutex_unlock(&lock))fail("mailbox unlock");}
static void *allocate(size_t n){void *p=calloc(1,n?n:1);if(!p)fail("allocation");return p;}
static char *copy(const char *p,size_t n){if(!p||n>16777216u)fail("invalid wire payload");char *s=allocate(n+1);memcpy(s,p,n);return s;}
static void init_wake(void){
 pthread_condattr_t attr;if(pthread_condattr_init(&attr)||pthread_condattr_setclock(&attr,CLOCK_MONOTONIC))fail("mailbox condition clock");
 for(unsigned i=0;i<B03V6_PARTS;i++)if(pthread_cond_init(&pump_wake[i],&attr)||pthread_cond_init(&reply_wake[i],&attr))fail("mailbox condition init");
 if(pthread_condattr_destroy(&attr))fail("mailbox condition attr");
}
static void wake_pump(unsigned p){if(pthread_cond_signal(&pump_wake[p]))fail("mailbox wake");}
static void wake_reply(unsigned p){if(pthread_cond_broadcast(&reply_wake[p]))fail("mailbox wake");}
static void check_part(unsigned p){if(p>=B03V6_PARTS)fail("unknown component");}
static Request *find(unsigned ticket){if(ticket<tickets_cap&&tickets[ticket])return tickets[ticket];fail("unknown or consumed ticket");return NULL;}
static void wait_ns(pthread_cond_t *cond,long ns){
 struct timespec until;if(clock_gettime(CLOCK_MONOTONIC,&until))fail("mailbox clock");
 until.tv_nsec+=ns;
 if(until.tv_nsec>=1000000000L){until.tv_sec++;until.tv_nsec-=1000000000L;}
 int rc=pthread_cond_timedwait(cond,&lock,&until);
 if(rc&&rc!=ETIMEDOUT)fail("mailbox timed wait");
}
static int invoke(unsigned i){char a[]="b03v6",b[]="+RTS",c[]="--threads",d[]="1",e[]="--gpu",f[]="off",g[]="-RTS";char *argv[]={a,b,c,d,e,f,g,NULL};return b03v6_entries[i](7,argv);}
static void *worker(void *arg){unsigned i=(unsigned)(uintptr_t)arg;int rc=invoke(i);enter();if(rc||!stopping)fail("worker exited before shutdown");leave();return NULL;}
unsigned b03v6_submit(unsigned from,unsigned id,unsigned n,const char **args,const size_t *sizes){
 enter();check_part(from);if(stopping||id<2||id>=B03V6_TARGETS+2||n!=b03v6_arities[id]||n>256||pending>=4096||next_ticket==UINT32_MAX)fail("invalid submit target/arity/capacity");
 unsigned to=b03v6_owners[id];check_part(to);if(from==to)fail("local call crossed mailbox");
 Request *r=allocate(sizeof *r);r->ticket=next_ticket++;r->from=from;r->to=to;r->id=id;r->n=n;r->args=allocate(n*sizeof *r->args);r->sizes=allocate(n*sizeof *r->sizes);
 for(unsigned i=0;i<n;i++){r->sizes[i]=sizes[i];r->args[i]=copy(args[i],sizes[i]);}
 if(r->ticket>=tickets_cap){unsigned cap=tickets_cap?tickets_cap*2:1024;while(cap<=r->ticket)cap*=2;tickets=realloc(tickets,cap*sizeof *tickets);if(!tickets)fail("allocation");memset(tickets+tickets_cap,0,(cap-tickets_cap)*sizeof *tickets);tickets_cap=cap;}
 tickets[r->ticket]=r;
 r->prev=tail;if(tail)tail->next=r;else head=r;tail=r;
 if(qtail[to])qtail[to]->qnext=r;else qhead[to]=r;qtail[to]=r;
 pending++;if(pending>peak_pending)peak_pending=pending;counts[id]++;record("submit",r);
 if(!started[to]){if(!to)fail("root not started");started[to]=1;if(pthread_create(&threads[to],NULL,worker,(void*)(uintptr_t)to))fail("worker start");}
 unsigned ticket=r->ticket;wake_pump(to);wake_reply(to);leave();return ticket;
}
/* 0 idle, 1 shutdown, otherwise claim a unique request exactly once. */
static unsigned claim_locked(unsigned p){
 Request *r=qhead[p];
 if(r){qhead[p]=r->qnext;if(!qhead[p])qtail[p]=NULL;r->qnext=NULL;r->state=RUNNING;active[p]++;record("claim",r);return r->ticket;}
 return stopping?1:0;
}
unsigned b03v6_next(unsigned p){
 enter();check_part(p);unsigned t=claim_locked(p);
 if(!t&&!active[p]){wait_ns(&pump_wake[p],B03V6_IDLE_WAIT_NS);t=claim_locked(p);}
 leave();return t;
}
unsigned b03v6_target(unsigned p,unsigned ticket){enter();Request *r=find(ticket);if(r->to!=p||r->state!=RUNNING)fail("foreign or inactive target");unsigned id=r->id;leave();return id;}
char *b03v6_argument(unsigned p,unsigned ticket,unsigned index,size_t *n){enter();Request *r=find(ticket);if(r->to!=p||r->state!=RUNNING||index>=r->n)fail("foreign or inactive argument");*n=r->sizes[index];char *s=copy(r->args[index],*n);leave();return s;}
void b03v6_complete(unsigned p,unsigned ticket,const char *s,size_t n){enter();Request *r=find(ticket);if(r->to!=p||r->state!=RUNNING)fail("foreign or duplicate completion");if(getenv("B03V6_REFUSE_REPLY"))fail("injected reply failure");r->reply=copy(s,n);r->length=n;r->state=REPLIED;active[p]--;record("reply",r);wake_reply(r->from);leave();}
unsigned b03v6_ready(unsigned p,unsigned ticket){enter();Request *r=find(ticket);if(r->from!=p)fail("foreign reply readiness");unsigned result=r->state==REPLIED;leave();return result;}
/* Block briefly until the reply lands, a nested request arrives for this
 * part, or the bound expires; returns readiness. Returning to the evaluator
 * between waits lets its pump claim nested work, so no deadlock. */
unsigned b03v6_wait(unsigned p,unsigned ticket){
 enter();check_part(p);Request *r=find(ticket);if(r->from!=p)fail("foreign reply wait");
 if(r->state!=REPLIED)wait_ns(&reply_wake[p],qhead[p]?200000L:B03V6_AWAIT_WAIT_NS);
 unsigned result=r->state==REPLIED;leave();return result;
}
char *b03v6_collect(unsigned p,unsigned ticket,size_t *n){enter();Request *r=find(ticket);if(r->from!=p||r->state!=REPLIED)fail("foreign or premature reply collection");if(r->prev)r->prev->next=r->next;else head=r->next;if(r->next)r->next->prev=r->prev;else tail=r->prev;tickets[ticket]=NULL;char *s=r->reply;*n=r->length;record("collect",r);for(unsigned i=0;i<r->n;i++)free(r->args[i]);free(r->args);free(r->sizes);free(r);pending--;leave();return s;}
void b03v6_stop(unsigned p){enter();if(p||stopping||pending)fail("shutdown with outstanding work");stopping=1;for(unsigned i=0;i<B03V6_PARTS;i++){if(pthread_cond_broadcast(&pump_wake[i])||pthread_cond_broadcast(&reply_wake[i]))fail("mailbox wake");}leave();}
int main(int argc,char **argv){init_wake();trace=fopen("bridge-trace.jsonl","w");if(!trace)fail("trace open");started[0]=1;if(getenv("B03V6_STAGE"))fprintf(stderr,"B03V6_STAGE entry parts=%u\n",B03V6_PARTS);int rc=b03v6_entries[0](argc,argv);if(getenv("B03V6_STAGE"))fprintf(stderr,"B03V6_STAGE entry-returned rc=%d pending=%u\n",rc,pending);if(rc){fflush(NULL);_Exit(rc);}enter();if(!stopping||pending||head)fail("unfinished root");leave();for(unsigned i=1;i<B03V6_PARTS;i++)if(started[i]&&pthread_join(threads[i],NULL))fail("worker join");if(fclose(trace))fail("trace close");trace=NULL;FILE *f=fopen("bridge-receipt.txt","w");if(!f)fail("receipt");fprintf(f,"peak_pending %u\n",peak_pending);for(unsigned i=2;i<B03V6_TARGETS+2;i++)if(counts[i])fprintf(f,"%u %u\n",i,counts[i]);if(fclose(f))fail("receipt close");return 0;}
