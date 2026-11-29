#ifndef PY3_NATIVE_QUEUE_BRIDGE_H
#define PY3_NATIVE_QUEUE_BRIDGE_H
#include "native_queue.h"
/* Scalar ABI adapter. Handles are compiler-private, never Python strings
 * visible to the program. Only entry-local allocations currently supported.
 * No destruction during execution: slot identities cannot be reused. */
#define PY3_QUEUE_SLOTS 64u
static Py3Queue *py3_queues[PY3_QUEUE_SLOTS];
static pthread_mutex_t py3_queues_lock=PTHREAD_MUTEX_INITIALIZER;
static size_t py3_queues_count;
static int py3_queues_registered;
static inline void py3_queues_cleanup(void){for(size_t i=0;i<py3_queues_count;i++)pq_destroy(py3_queues[i]);}
static inline int py3_small_nat(const char *p,size_t n,size_t max,size_t *out){
    if(!n||n>10)return 0;
    size_t x=0;for(size_t i=0;i<n;i++){if(p[i]<'0'||p[i]>'9')return 0;x=x*10+(unsigned)(p[i]-'0');if(x>max)return 0;}
    *out=x;return 1;
}
static inline int py3_queue_number(size_t x,char **out,size_t *len){char buf[32];int n=snprintf(buf,sizeof(buf),"%zu",x);return n>0&&(size_t)n<sizeof(buf)&&py3_copy(buf,(size_t)n,out,len);}
static inline int py3_queue_scalar(unsigned op,const char *a,size_t n,const char *b,size_t m,char **out,size_t *len){
    size_t index;
    if(op==11||op==12){
        if(m||!py3_small_nat(a,n,PY3_QUEUE_CAP,&index))return 0;
        pthread_mutex_lock(&py3_queues_lock);int ok=0;
        if(py3_queues_count<PY3_QUEUE_SLOTS){
            if(py3_queues_registered||!atexit(py3_queues_cleanup)){
                py3_queues_registered=1;
                Py3Queue *q=pq_new(index,op==12);
                if(q){if(py3_queue_number(py3_queues_count,out,len)){py3_queues[py3_queues_count++]=q;ok=1;}else pq_destroy(q);}
            }
        }
        pthread_mutex_unlock(&py3_queues_lock);return ok;
    }
    if(!py3_small_nat(a,n,PY3_QUEUE_SLOTS-1,&index))return 0;
    pthread_mutex_lock(&py3_queues_lock);Py3Queue *q=index<py3_queues_count?py3_queues[index]:NULL;pthread_mutex_unlock(&py3_queues_lock);
    if(!q)return 0;
    switch(op){
    case 13:case 14:case 21: { /* right append/put, left append, caught Full */
        if(op==21&&q->deque)return 0;
        if(!py3_copy(op==21?"1":"",op==21?1:0,out,len))return 0;
        PQStatus status=pq_put(q,b,m,op==14);
        if(status==PQ_OK)return 1;
        if(op==21&&status==PQ_FULL){(*out)[0]='0';return 1;}
        free(*out);*out=NULL;*len=0;return 0;
    }
    case 15:case 16:return !m&&pq_get(q,op==16,0,out,len)==PQ_OK;
    case 17:return !m&&py3_queue_number(pq_count(q),out,len);
    case 18:return !m&&py3_queue_number(pq_count(q)==0,out,len);
    case 19:return !m&&!q->deque&&py3_queue_number(pq_count(q)==q->cap,out,len);
    case 20:
        if(m||!py3_copy("",0,out,len))return 0;
        if(pq_task_done(q)==PQ_OK)return 1;
        free(*out);*out=NULL;*len=0;return 0;
    case 22:case 23:case 24: {
        if(q->deque)return 0;
        size_t ms=0;
        if(op==22?m!=0:!py3_small_nat(b,m,86400000,&ms))return 0;
        PQStatus status=pq_get(q,0,(int64_t)ms,out,len);
        if(status==PQ_EMPTY&&op!=23)return py3_copy("0",1,out,len);
        if(status!=PQ_OK)return 0;
        if(op!=23){
            /* pq_put reserves one extra byte for the success tag. */
            memmove(*out+1,*out,*len+1);(*out)[0]='1';(*len)++;
        }
        return 1;
    }
    default:return 0;
    }
}
#endif
