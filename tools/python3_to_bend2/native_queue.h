/* Native FIFO/deque storage. Synchronization and payload ownership are here,
 * not simulated by the compiler. Destroy only after all users have stopped.
 * Explicit finite native resource bounds; RESOURCE is not Full or Empty. */
#ifndef PY3_NATIVE_QUEUE_H
#define PY3_NATIVE_QUEUE_H
#include <pthread.h>
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <time.h>
#define PY3_QUEUE_CAP 4096u
#define PY3_QUEUE_BYTES (8u*1024u*1024u)
typedef enum { PQ_OK=0,PQ_EMPTY,PQ_FULL,PQ_RESOURCE,PQ_INVALID } PQStatus;
typedef struct { char *data; size_t size; } PQItem;
typedef struct {
    pthread_mutex_t lock; pthread_cond_t changed;
    PQItem *items; size_t cap,head,count,bytes,unfinished;
    int deque;
} Py3Queue;
static inline Py3Queue *pq_new(size_t capacity,int deque){
    if(capacity>PY3_QUEUE_CAP||(!deque&&!capacity))return NULL;
    Py3Queue *q=calloc(1,sizeof(*q));if(!q)return NULL;
    q->items=calloc(capacity?capacity:1,sizeof(PQItem));
    if(!q->items){free(q);return NULL;}
    if(pthread_mutex_init(&q->lock,NULL)){free(q->items);free(q);return NULL;}
    pthread_condattr_t a;
    if(pthread_condattr_init(&a)){pthread_mutex_destroy(&q->lock);free(q->items);free(q);return NULL;}
    int err=pthread_condattr_setclock(&a,CLOCK_MONOTONIC);
    if(!err)err=pthread_cond_init(&q->changed,&a);
    pthread_condattr_destroy(&a);
    if(err){pthread_mutex_destroy(&q->lock);free(q->items);free(q);return NULL;}
    q->cap=capacity;q->deque=deque;return q;
}
static inline void pq_destroy(Py3Queue *q){
    if(!q)return;
    for(size_t i=0;i<q->cap;i++)free(q->items[i].data);
    pthread_cond_destroy(&q->changed);pthread_mutex_destroy(&q->lock);free(q->items);free(q);
}
static inline PQItem pq_take_locked(Py3Queue *q,int right){
    size_t i=right?(q->head+q->count-1)%q->cap:q->head;
    PQItem item=q->items[i];q->items[i]=(PQItem){0};
    if(!right)q->head=(q->head+1)%q->cap;
    q->count--;q->bytes-=item.size;return item;
}
/* Nonblocking put. Deque insertion drops the opposite end on capacity.
 * Allocations and resource checks precede mutation, including eviction. */
static inline int pq_deadline(int64_t ms,struct timespec *d);
static inline PQStatus pq_put_wait(Py3Queue *q,const char *p,size_t n,int left,int64_t timeout_ms){
    if(!q||(!p&&n)||(!q->deque&&left)||timeout_ms< -1||(q->deque&&timeout_ms))return PQ_INVALID;
    struct timespec deadline;if(timeout_ms>0&&!pq_deadline(timeout_ms,&deadline))return PQ_INVALID;
    if(n>PY3_QUEUE_BYTES)return PQ_RESOURCE;
    pthread_mutex_lock(&q->lock);
    PQStatus result=PQ_OK;
    if(q->deque&&!q->cap)goto done;
    while(!q->deque&&q->count==q->cap){if(!timeout_ms){result=PQ_FULL;goto done;}int err=timeout_ms<0?pthread_cond_wait(&q->changed,&q->lock):pthread_cond_timedwait(&q->changed,&q->lock,&deadline);if(err==ETIMEDOUT){if(q->count==q->cap){result=PQ_FULL;goto done;}}else if(err){result=PQ_RESOURCE;goto done;}}
    size_t retained=q->bytes;
    if(q->count==q->cap){size_t i=left?(q->head+q->count-1)%q->cap:q->head;retained-=q->items[i].size;}
    if(n>PY3_QUEUE_BYTES-retained||(!q->deque&&q->unfinished==SIZE_MAX)){result=PQ_RESOURCE;goto done;}
    char *copy=malloc(n+2);if(!copy){result=PQ_RESOURCE;goto done;}
    if(n)memcpy(copy,p,n);
    copy[n]=0;
    if(q->count==q->cap){PQItem old=pq_take_locked(q,left);free(old.data);}
    if(left)q->head=(q->head+q->cap-1)%q->cap;
    size_t i=left?q->head:(q->head+q->count)%q->cap;
    q->items[i]=(PQItem){copy,n};q->count++;q->bytes+=n;
    if(!q->deque)q->unfinished++;
    pthread_cond_broadcast(&q->changed);
 done:pthread_mutex_unlock(&q->lock);return result;
}
static inline PQStatus pq_put(Py3Queue *q,const char *p,size_t n,int left){return pq_put_wait(q,p,n,left,0);}
/* timeout_ms=0 nonblocking, -1 indefinite, positive bounded wait. */
static inline int pq_deadline(int64_t ms,struct timespec *d){
    if(ms<1||ms>86400000||clock_gettime(CLOCK_MONOTONIC,d))return 0;
    d->tv_sec+=(time_t)(ms/1000);d->tv_nsec+=(long)(ms%1000)*1000000L;
    if(d->tv_nsec>=1000000000L){d->tv_nsec-=1000000000L;d->tv_sec++;}return 1;
}
static inline PQStatus pq_get(Py3Queue *q,int right,int64_t timeout_ms,char **out,size_t *size){
    *out=NULL;*size=0;
    if(!q||(!q->deque&&right)||timeout_ms< -1||(q->deque&&timeout_ms))return PQ_INVALID;
    struct timespec deadline;
    if(timeout_ms>0&&!pq_deadline(timeout_ms,&deadline))return PQ_INVALID;
    pthread_mutex_lock(&q->lock);
    PQStatus result=PQ_OK;
    while(!q->count){
        if(!timeout_ms){result=PQ_EMPTY;goto done;}
        int err=timeout_ms<0?pthread_cond_wait(&q->changed,&q->lock):pthread_cond_timedwait(&q->changed,&q->lock,&deadline);
        if(err==ETIMEDOUT){if(!q->count){result=PQ_EMPTY;goto done;}}
        else if(err){result=PQ_RESOURCE;goto done;}
    }
    PQItem item=pq_take_locked(q,right);*out=item.data;*size=item.size;
    pthread_cond_broadcast(&q->changed);
 done:pthread_mutex_unlock(&q->lock);return result;
}
static inline PQStatus pq_task_done(Py3Queue *q){
    if(!q||q->deque)return PQ_INVALID;
    pthread_mutex_lock(&q->lock);PQStatus result=PQ_OK;
    if(!q->unfinished)result=PQ_INVALID;
    else {q->unfinished--;if(!q->unfinished)pthread_cond_broadcast(&q->changed);}
    pthread_mutex_unlock(&q->lock);return result;
}
static inline PQStatus pq_join(Py3Queue *q){
    if(!q||q->deque)return PQ_INVALID;
    pthread_mutex_lock(&q->lock);PQStatus result=PQ_OK;
    while(q->unfinished){if(pthread_cond_wait(&q->changed,&q->lock)){result=PQ_RESOURCE;break;}}
    pthread_mutex_unlock(&q->lock);return result;
}
static inline size_t pq_count(Py3Queue *q){pthread_mutex_lock(&q->lock);size_t n=q->count;pthread_mutex_unlock(&q->lock);return n;}
#endif
