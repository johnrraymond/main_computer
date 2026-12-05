/* Isolated B03V6 cooperative, nested-call ABI. Not a production runtime. */
#define _GNU_SOURCE
#include <ucontext.h>
#include <sys/mman.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "b03v6_parts.h"

typedef struct Frame Frame;
struct Frame { Frame *parent; unsigned from,to,id,n; char **args; size_t *sizes; };
typedef struct { ucontext_t ctx; unsigned event; Frame *request; char *answer; size_t length; int started,done; void *stack; size_t stack_size; } Part;
static Part parts[B03V6_PARTS];
static Frame *top;
static unsigned active, counts[B03V6_TARGETS+2], depth, max_depth;
static pthread_t owner;
static void fail(const char *why){ fprintf(stderr,"B03V6_ABI: %s\n",why); fflush(stderr); _Exit(97); }
static void owned(void){if(!pthread_equal(owner,pthread_self())) fail("non-owner thread");}
static void *allocate(size_t n){void *p=malloc(n?n:1);if(!p)fail("allocation");return p;}
static char *copy(const char *p,size_t n){if(!p||n>16777216u)fail("invalid wire payload");char *s=allocate(n+1);memcpy(s,p,n);s[n]=0;return s;}
static int invoke(unsigned i){char a[]="b03v6",b[]="+RTS",c[]="--threads",d[]="1",e[]="--gpu",f[]="off",g[]="-RTS";char *argv[]={a,b,c,d,e,f,g,NULL};return b03v6_entries[i](7,argv);}
static void transfer(unsigned to);
static void entry(void){unsigned me=active;int rc=invoke(me);if(rc||parts[me].event!=0||top||!me)fail("worker exit outside shutdown");parts[me].done=1;transfer(0);fail("resumed stopped worker");}
static void start(unsigned i){Part *p=&parts[i];long page=sysconf(_SC_PAGESIZE);size_t size=16u*1024u*1024u;if(page<=0||i==0)fail("bad stack");
 p->stack_size=size+2*(size_t)page;p->stack=mmap(NULL,p->stack_size,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
 if(p->stack==MAP_FAILED||mprotect((char*)p->stack+page,size,PROT_READ|PROT_WRITE)||getcontext(&p->ctx))fail("stack setup");p->ctx.uc_stack.ss_sp=(char*)p->stack+page;p->ctx.uc_stack.ss_size=size;p->ctx.uc_link=NULL;makecontext(&p->ctx,entry,0);p->started=1;}
static void transfer(unsigned to){owned();unsigned from=active;if(to>=B03V6_PARTS||from==to||parts[to].done)fail("invalid transfer");if(!parts[to].started)start(to);active=to;if(swapcontext(&parts[from].ctx,&parts[to].ctx))fail("swapcontext");if(active!=from)fail("context ownership");}
static unsigned event(void){return parts[active].event;}
unsigned b03v6_call(unsigned id,unsigned n,const char **args,const size_t *sizes){owned();if(id<2||id>=B03V6_TARGETS+2||n!=b03v6_arities[id]||b03v6_owners[id]>=B03V6_PARTS||b03v6_owners[id]==active||n>256||depth>=4096)fail("invalid call target/arity/depth");
 unsigned from=active,to=b03v6_owners[id];Frame *f=allocate(sizeof *f);*f=(Frame){.parent=top,.from=from,.to=to,.id=id,.n=n};f->args=allocate(n*sizeof *f->args);f->sizes=allocate(n*sizeof *f->sizes);
 for(unsigned i=0;i<n;i++){f->sizes[i]=sizes[i];f->args[i]=copy(args[i],sizes[i]);}top=f;depth++;if(depth>max_depth)max_depth=depth;counts[id]++;
 parts[to].request=f;parts[to].event=id;transfer(to);return event();}
unsigned b03v6_wait(void){owned();if(!active||!parts[active].request||event()<2)fail("invalid initial wait");return event();}
const char *b03v6_arg(unsigned i,size_t *n){owned();Frame *f=parts[active].request;if(!f||f!=top||f->to!=active||i>=f->n)fail("invalid argument");*n=f->sizes[i];return f->args[i];}
unsigned b03v6_reply(const char *s,size_t n){owned();Frame *f=top;if(!f||f->to!=active||parts[f->from].answer)fail("invalid reply");if(getenv("B03V6_REFUSE_REPLY"))fail("injected reply failure");unsigned to=f->from;
 parts[to].answer=copy(s,n);parts[to].length=n;parts[to].event=1;parts[to].request=NULL;parts[active].request=NULL;top=f->parent;depth--;for(unsigned i=0;i<f->n;i++)free(f->args[i]);free(f->args);free(f->sizes);free(f);transfer(to);return event();}
char *b03v6_take(size_t *n){owned();Part *p=&parts[active];if(p->event!=1||!p->answer)fail("reply missing");char *s=p->answer;*n=p->length;p->answer=NULL;return s;}
int main(int argc,char **argv){owner=pthread_self();parts[0].started=1;int rc=b03v6_entries[0](argc,argv);if(rc||top||depth)fail("unfinished entry");for(unsigned i=1;i<B03V6_PARTS;i++)if(parts[i].started){if(parts[i].answer||parts[i].request)fail("unfinished worker");parts[i].event=0;transfer(i);if(!parts[i].done)fail("shutdown failed");munmap(parts[i].stack,parts[i].stack_size);}FILE *f=fopen("bridge-receipt.txt","w");if(!f)fail("receipt");fprintf(f,"depth %u\n",max_depth);for(unsigned i=2;i<B03V6_TARGETS+2;i++)if(counts[i])fprintf(f,"%u %u\n",i,counts[i]);if(fclose(f))fail("receipt close");return 0;}
