/* Isolated B03V6B native scheduler mailbox. No Bend heap values cross this ABI. */
#define _POSIX_C_SOURCE 200809L
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "b03v6_parts.h"

typedef struct Request Request;
struct Request { Request *next; unsigned ticket,from,to,id,n,state; char **args; size_t *sizes; char *reply; size_t length; };
enum { QUEUED, RUNNING, REPLIED };
static pthread_mutex_t lock=PTHREAD_MUTEX_INITIALIZER;
static pthread_t threads[B03V6_PARTS];
static unsigned started[B03V6_PARTS], counts[B03V6_TARGETS+2], stopping, next_ticket=2, pending, peak_pending;
static Request *head, *tail;
static FILE *trace;
static void record(const char *event,Request *r){if(trace){fprintf(trace,"{\"event\":\"%s\",\"ticket\":%u,\"from\":%u,\"to\":%u,\"target\":%u,\"pending\":%u}\n",event,r->ticket,r->from,r->to,r->id,pending);fflush(trace);}}
static void fail(const char *why){fprintf(stderr,"B03V6_ABI: %s\n",why);fflush(stderr);_Exit(97);}
static void enter(void){if(pthread_mutex_lock(&lock))fail("mailbox lock");}
static void leave(void){if(pthread_mutex_unlock(&lock))fail("mailbox unlock");}
static void *allocate(size_t n){void *p=calloc(1,n?n:1);if(!p)fail("allocation");return p;}
static char *copy(const char *p,size_t n){if(!p||n>16777216u)fail("invalid wire payload");char *s=allocate(n+1);memcpy(s,p,n);return s;}
static void check_part(unsigned p){if(p>=B03V6_PARTS)fail("unknown component");}
static Request *find(unsigned ticket){for(Request *r=head;r;r=r->next)if(r->ticket==ticket)return r;fail("unknown or consumed ticket");return NULL;}
static int invoke(unsigned i){char a[]="b03v6",b[]="+RTS",c[]="--threads",d[]="1",e[]="--gpu",f[]="off",g[]="-RTS";char *argv[]={a,b,c,d,e,f,g,NULL};return b03v6_entries[i](7,argv);}
static void *worker(void *arg){unsigned i=(unsigned)(uintptr_t)arg;int rc=invoke(i);enter();if(rc||!stopping)fail("worker exited before shutdown");leave();return NULL;}
unsigned b03v6_submit(unsigned from,unsigned id,unsigned n,const char **args,const size_t *sizes){
 enter();check_part(from);if(stopping||id<2||id>=B03V6_TARGETS+2||n!=b03v6_arities[id]||n>256||pending>=4096||next_ticket==UINT32_MAX)fail("invalid submit target/arity/capacity");
 unsigned to=b03v6_owners[id];check_part(to);if(from==to)fail("local call crossed mailbox");
 Request *r=allocate(sizeof *r);r->ticket=next_ticket++;r->from=from;r->to=to;r->id=id;r->n=n;r->args=allocate(n*sizeof *r->args);r->sizes=allocate(n*sizeof *r->sizes);
 for(unsigned i=0;i<n;i++){r->sizes[i]=sizes[i];r->args[i]=copy(args[i],sizes[i]);}
 if(tail)tail->next=r;else head=r;tail=r;pending++;if(pending>peak_pending)peak_pending=pending;counts[id]++;record("submit",r);
 if(!started[to]){if(!to)fail("root not started");started[to]=1;if(pthread_create(&threads[to],NULL,worker,(void*)(uintptr_t)to))fail("worker start");}
 unsigned ticket=r->ticket;leave();return ticket;
}
/* 0 idle, 1 shutdown, otherwise claim a unique request exactly once. */
unsigned b03v6_next(unsigned p){enter();check_part(p);for(Request *r=head;r;r=r->next)if(r->to==p&&r->state==QUEUED){r->state=RUNNING;record("claim",r);unsigned t=r->ticket;leave();return t;}unsigned t=stopping?1:0;leave();return t;}
unsigned b03v6_target(unsigned p,unsigned ticket){enter();Request *r=find(ticket);if(r->to!=p||r->state!=RUNNING)fail("foreign or inactive target");unsigned id=r->id;leave();return id;}
char *b03v6_argument(unsigned p,unsigned ticket,unsigned index,size_t *n){enter();Request *r=find(ticket);if(r->to!=p||r->state!=RUNNING||index>=r->n)fail("foreign or inactive argument");*n=r->sizes[index];char *s=copy(r->args[index],*n);leave();return s;}
void b03v6_complete(unsigned p,unsigned ticket,const char *s,size_t n){enter();Request *r=find(ticket);if(r->to!=p||r->state!=RUNNING)fail("foreign or duplicate completion");if(getenv("B03V6_REFUSE_REPLY"))fail("injected reply failure");r->reply=copy(s,n);r->length=n;r->state=REPLIED;record("reply",r);leave();}
unsigned b03v6_ready(unsigned p,unsigned ticket){enter();Request *r=find(ticket);if(r->from!=p)fail("foreign reply readiness");unsigned result=r->state==REPLIED;leave();return result;}
char *b03v6_collect(unsigned p,unsigned ticket,size_t *n){enter();Request *r=find(ticket);if(r->from!=p||r->state!=REPLIED)fail("foreign or premature reply collection");Request **q=&head;while(*q!=r)q=&(*q)->next;*q=r->next;if(tail==r){tail=head;while(tail&&tail->next)tail=tail->next;}char *s=r->reply;*n=r->length;record("collect",r);for(unsigned i=0;i<r->n;i++)free(r->args[i]);free(r->args);free(r->sizes);free(r);pending--;leave();return s;}
void b03v6_stop(unsigned p){enter();if(p||stopping||pending)fail("shutdown with outstanding work");stopping=1;leave();}
int main(int argc,char **argv){trace=fopen("bridge-trace.jsonl","w");if(!trace)fail("trace open");started[0]=1;int rc=b03v6_entries[0](argc,argv);if(rc){fflush(NULL);_Exit(rc);}enter();if(!stopping||pending||head)fail("unfinished root");leave();for(unsigned i=1;i<B03V6_PARTS;i++)if(started[i]&&pthread_join(threads[i],NULL))fail("worker join");if(fclose(trace))fail("trace close");trace=NULL;FILE *f=fopen("bridge-receipt.txt","w");if(!f)fail("receipt");fprintf(f,"peak_pending %u\n",peak_pending);for(unsigned i=2;i<B03V6_TARGETS+2;i++)if(counts[i])fprintf(f,"%u %u\n",i,counts[i]);if(fclose(f))fail("receipt close");return 0;}
