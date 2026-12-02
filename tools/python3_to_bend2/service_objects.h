/* Shared native object store for generated Bend service programs.
 * Objects are addressed by opaque, monotonically assigned handles. Native
 * primitives implement object/protocol operations, NEVER application control
 * flow. Frames, globals and mutable objects are in the same store. A process
 * owns the store; this experimental bounded arena is not yet a production GC.
 * The arena mutex protects primitive operations. User locks are distinct,
 * and are acquired outside the arena mutex so a waiter cannot stop other IO.
 */
#ifndef PY3_SERVICE_OBJECTS_H
#define PY3_SERVICE_OBJECTS_H
#include <pthread.h>
#include <limits.h>
#include <ctype.h>
#include <regex.h>
#include <fcntl.h>
#include <float.h>
#include <stdint.h>
#include <math.h>
#define PY3_NATIVE_CRYPTO_EMBEDDED
#include "native_crypto.c"
#undef PY3_NATIVE_CRYPTO_EMBEDDED
#define SO_MAX_OBJECTS 65536u
#define SO_MAX_SLOTS 4096u
#define SO_MAX_TEXT (4u*1024u*1024u+16384u) /* SEH JSON/base64 envelope plus diagnostic encoding */
#define SO_MAX_HEAP_BYTES (64u*1024u*1024u)
typedef unsigned SORef;
enum SOKind { PY3_SOBJ_NONE, PY3_SOBJ_BOOL, PY3_SOBJ_INT, PY3_SOBJ_STR, PY3_SOBJ_PATH, PY3_SOBJ_LIST, PY3_SOBJ_TUPLE, PY3_SOBJ_DICT, PY3_SOBJ_SET, PY3_SOBJ_FRAME, PY3_SOBJ_OBJECT, PY3_SOBJ_LOCK, PY3_SOBJ_VIEW, PY3_SOBJ_ITER, PY3_SOBJ_EXC, PY3_SOBJ_ERROR, PY3_SOBJ_PARSER, PY3_SOBJ_QUEUE, PY3_SOBJ_BIGINT, PY3_SOBJ_ENUMERATE, PY3_SOBJ_BYTES, PY3_SOBJ_KEY, PY3_SOBJ_EVENT, PY3_SOBJ_THREAD, PY3_SOBJ_FILE, PY3_SOBJ_FLOAT, PY3_SOBJ_COMPLEX, PY3_SOBJ_CALLBACK, PY3_SOBJ_DATETIME, PY3_SOBJ_TIMEZONE, PY3_SOBJ_DURATION, PY3_SOBJ_WS_SERVER, PY3_SOBJ_WS_CONNECTION, PY3_SOBJ_WS_RESPONSE, PY3_SOBJ_FDB_DATABASE, PY3_SOBJ_FDB_TRANSACTION, PY3_SOBJ_FDB_FUTURE, PY3_SOBJ_WS_SEND, PY3_SOBJ_LAB_ID_PATTERN };
typedef struct { SORef k,v; } SOPair;
typedef struct { enum SOKind kind; long long num; double real, imag; char *text; char *tag; SOPair *items; size_t count,cap,version,cursor; int exhausted; pthread_mutex_t lock; pthread_cond_t cond; int held; Py3Queue *queue; void *key; FILE *file; int file_binary; SORef identity; int mark; int sync_ready; int frozen_record; void *transport; void *fdb_handle; unsigned fdb_options, fdb_iteration; SORef task_owner; int task_context,recursive_lock,timer,timer_cancelled,timer_fired; long long timer_ms,timer_due; } SOValue;
static SOValue *so_values[SO_MAX_OBJECTS];
static SORef so_next=1;
static size_t so_bytes=0,so_live_objects=0;
static size_t so_pending_waits=0,so_active_tasks=0;
static pthread_mutex_t so_guard=PTHREAD_MUTEX_INITIALIZER;
static inline SOValue *so_get(SORef id){SOValue *v=id?so_values[id%SO_MAX_OBJECTS]:NULL;return v&&v->identity==id?v:NULL;}
static inline SORef so_new(enum SOKind kind){
    if(so_bytes+sizeof(SOValue)>SO_MAX_HEAP_BYTES||so_next>UINT_MAX-SO_MAX_OBJECTS)return 0;
    unsigned tries=0;while(so_values[so_next%SO_MAX_OBJECTS]&&tries++<SO_MAX_OBJECTS)so_next++;if(tries>=SO_MAX_OBJECTS)return 0;
    SOValue *v=calloc(1,sizeof(*v));if(!v)return 0;
    SORef id=so_next++;v->kind=kind;v->identity=id;so_values[id%SO_MAX_OBJECTS]=v;so_bytes+=sizeof(*v);so_live_objects++;return id;
}
static inline SORef so_module_context(SOValue *v){return !v||v->kind!=PY3_SOBJ_FRAME?0:v->task_context||!v->num?v->identity:(SORef)v->num;}
static inline SOValue *so_global_frame(SOValue *v){if(!v||v->kind!=PY3_SOBJ_FRAME)return NULL;while(v->num){v=so_get((SORef)v->num);if(!v||v->kind!=PY3_SOBJ_FRAME)return NULL;}return v;}
static inline SORef so_new_task_context(SORef parent){SOValue *root=so_global_frame(so_get(parent));if(!root)return 0;SORef r=so_new(PY3_SOBJ_FRAME);SOValue *v=so_get(r);if(v){v->num=root->identity;v->task_context=1;}return r;}
static inline SORef so_text(enum SOKind kind,const char *s){
    size_t n=strlen(s);if(n>SO_MAX_TEXT||so_bytes+n+1>SO_MAX_HEAP_BYTES)return 0;
    SORef id=so_new(kind);if(!id)return 0;SOValue *v=so_get(id);
    v->text=strdup(s);if(!v->text)return 0;so_bytes+=n+1;return id;
}
static inline SORef so_num(enum SOKind kind,long long x){SORef id=so_new(kind);if(id)so_get(id)->num=x;return id;}
static inline SORef so_bytes_new(const void *p,size_t n){
    if(n>SO_MAX_TEXT||so_bytes+n+1>SO_MAX_HEAP_BYTES)return 0;
    SORef r=so_new(PY3_SOBJ_BYTES);SOValue *v=so_get(r);if(!v)return 0;
    v->text=malloc(n+1);if(!v->text)return 0;memcpy(v->text,p,n);v->text[n]=0;v->num=(long long)n;so_bytes+=n+1;return r;
}
static inline SORef so_key_new(void *key,int private_key){if(!key)return 0;SORef r=so_new(PY3_SOBJ_KEY);SOValue *v=so_get(r);if(!v){py3_p256_free(key);return 0;}v->key=key;v->num=private_key;return r;}
static inline SORef so_err(const char *kind,const char *msg){
    SORef id=so_text(PY3_SOBJ_ERROR,msg);if(!id)return 0;
    SOValue *v=so_get(id);size_t n=strlen(kind)+1;if(so_bytes+n>SO_MAX_HEAP_BYTES)return 0;
    v->tag=strdup(kind);if(!v->tag)return 0;so_bytes+=n;return id;
}
static inline SORef so_exact_int(const char *s){
    const char *p=s;int neg=*p=='-';if(*p=='-'||*p=='+')p++;
    if(!*p)return 0;for(const char *q=p;*q;q++)if(*q<'0'||*q>'9')return 0;
    while(*p=='0'&&p[1])p++;
    size_t digits=strlen(p);if(digits>128)return 0;
    char buf[130];snprintf(buf,sizeof(buf),"%s%s",neg&&strcmp(p,"0")?"-":"",p);
    errno=0;char *end;long long v=strtoll(buf,&end,10);
    if(!errno&&!*end)return so_num(PY3_SOBJ_INT,v);
    if(errno!=ERANGE)return 0;return so_text(PY3_SOBJ_BIGINT,buf);
}
static inline int so_integer(SOValue *v){return v&&(v->kind==PY3_SOBJ_INT||v->kind==PY3_SOBJ_BOOL||v->kind==PY3_SOBJ_BIGINT);}
/* The real SEH stream counter uses format(value, "016x"). Convert the
 * exact decimal integer to hex without narrowing through signed 64 bits. */
static inline SORef so_format_hex16(SOValue *v){
    if(!so_integer(v))return 0;
    char small[32];const char *p=v->kind==PY3_SOBJ_BIGINT?v->text:small;
    if(v->kind!=PY3_SOBJ_BIGINT)snprintf(small,sizeof(small),"%lld",v->num);
    int neg=*p=='-';if(neg)p++;
    size_t n=strlen(p),first=0,k=0;unsigned char digits[128];char rev[128],out[130];
    if(!n||n>sizeof(digits))return 0;
    for(size_t i=0;i<n;i++){if(p[i]<'0'||p[i]>'9')return 0;digits[i]=(unsigned char)(p[i]-'0');}
    static const char hex[]="0123456789abcdef";
    do{unsigned rem=0;for(size_t i=first;i<n;i++){unsigned d=rem*10+digits[i];digits[i]=(unsigned char)(d/16);rem=d%16;}
       if(k>=sizeof(rev))return 0;rev[k++]=hex[rem];while(first<n&&!digits[first])first++;
    }while(first<n);
    size_t j=0;if(neg)out[j++]='-';while(j+k<16)out[j++]='0';while(k)out[j++]=rev[--k];out[j]=0;
    return so_text(PY3_SOBJ_STR,out);
}
/* Finite binary64 and complex arithmetic. Keep identity and exact IEEE bits
 * in the native object arena; the Bend continuation still owns evaluation.
 * Unsupported nonfinite operations fail the primitive, never silently narrow.
 * The native compiler target is IEEE-754 binary64 with nearest-even rounding. */
static inline int so_real_kind(SOValue *v){return v&&(v->kind==PY3_SOBJ_FLOAT||v->kind==PY3_SOBJ_COMPLEX);}
static inline SORef so_real_new(enum SOKind kind,double real,double imag){
    if(sizeof(double)!=8||DBL_MANT_DIG!=53||DBL_MAX_EXP!=1024||!isfinite(real)||!isfinite(imag))return 0;
    SORef r=so_new(kind);SOValue *v=so_get(r);if(v){v->real=real;v->imag=imag;}return r;
}
static inline int so_real_parts(SOValue *v,double *real,double *imag){
    *imag=0;if(so_real_kind(v)){*real=v->real;*imag=v->imag;return 1;}
    if(!so_integer(v))return 0;
    if(v->kind==PY3_SOBJ_BIGINT){char *end=NULL;*real=strtod(v->text,&end);return end&&!*end&&isfinite(*real);}
    *real=(double)v->num;return 1;
}
/* Compare exact integer values, not their rounded conversion to double. */
static inline int so_real_equal_integer(double value,SOValue *integer){
    char num[384],small[32];if(value==0)return integer->kind!=PY3_SOBJ_BIGINT&&integer->num==0;
    if(!isfinite(value))return 0;
    uint64_t bits;memcpy(&bits,&value,sizeof(bits));int exponent=(int)((bits>>52)&2047)-1023;
    if(exponent<0||exponent<52&&(bits&((UINT64_C(1)<<(52-exponent))-1)))return 0;
    int n=snprintf(num,sizeof(num),"%.0f",value);if(n<=0||(size_t)n>=sizeof(num))return 0;
    if(integer->kind==PY3_SOBJ_BIGINT)return !strcmp(num,integer->text);
    snprintf(small,sizeof(small),"%lld",integer->num);return !strcmp(num,small);
}
static inline int so_real_eq(SOValue *x,SOValue *y){
    if(so_real_kind(x)&&so_real_kind(y))return x->real==y->real&&x->imag==y->imag;
    if(so_real_kind(y)){SOValue *t=x;x=y;y=t;}
    return so_real_kind(x)&&so_integer(y)&&x->imag==0&&so_real_equal_integer(x->real,y);
}
static inline SORef so_real_arithmetic(const char *cmd,SOValue *x,SOValue *y){
    double a,b,c,d;if(!so_real_parts(x,&a,&b)||!so_real_parts(y,&c,&d))return 0;
    int xc=x->kind==PY3_SOBJ_COMPLEX,yc=y->kind==PY3_SOBJ_COMPLEX;
    enum SOKind kind=xc||yc?PY3_SOBJ_COMPLEX:PY3_SOBJ_FLOAT;
    if(!strcmp(cmd,"add"))return so_real_new(kind,a+c,xc||yc?b+d:0);
    if(!strcmp(cmd,"sub"))return so_real_new(kind,a-c,xc||yc?b-d:0);
    if(!strcmp(cmd,"mul")){
        if(xc||yc){volatile double ac=a*c,bd=b*d,ad=a*d,bc=b*c;return so_real_new(kind,ac-bd,ad+bc);}
        return so_real_new(kind,a*c,0);
    }
    return 0;
}
static inline int so_eq(SORef a,SORef b){
    if(a==b)return 1;
    SOValue *x=so_get(a),*y=so_get(b);if(!x||!y)return 0;
    if(so_real_kind(x)||so_real_kind(y))return so_real_eq(x,y);
    if((x->kind==PY3_SOBJ_INT||x->kind==PY3_SOBJ_BOOL)&&(y->kind==PY3_SOBJ_INT||y->kind==PY3_SOBJ_BOOL))return x->num==y->num;
    if(x->kind!=y->kind)return 0;
    if(x->kind==PY3_SOBJ_NONE)return 1;
    if(x->kind==PY3_SOBJ_BYTES)return x->num==y->num&&!memcmp(x->text,y->text,(size_t)x->num);
    if(x->kind==PY3_SOBJ_BIGINT||x->kind==PY3_SOBJ_STR||x->kind==PY3_SOBJ_PATH)return !strcmp(x->text,y->text);
    if(x->kind==PY3_SOBJ_TUPLE){if(x->count!=y->count)return 0;for(size_t i=0;i<x->count;i++)if(!so_eq(x->items[i].v,y->items[i].v))return 0;return 1;}
    return 0;
}
static inline int so_hashable(SOValue *v,unsigned depth){
    if(!v||depth>64)return 0;
    if(v->kind==PY3_SOBJ_TUPLE){for(size_t i=0;i<v->count;i++)if(!so_hashable(so_get(v->items[i].v),depth+1))return 0;return 1;}
    return v->kind==PY3_SOBJ_NONE||v->kind==PY3_SOBJ_STR||v->kind==PY3_SOBJ_BYTES||so_integer(v)||so_real_kind(v);
}
static inline int so_truth(SOValue *v){
    if(v->kind==PY3_SOBJ_NONE)return 0;
    if(so_real_kind(v))return v->real!=0||v->imag!=0;
    if(v->kind==PY3_SOBJ_BYTES)return v->num!=0;
    if(v->kind==PY3_SOBJ_QUEUE&&v->queue&&v->queue->deque)return pq_count(v->queue)!=0;
    if(v->kind==PY3_SOBJ_INT||v->kind==PY3_SOBJ_BOOL)return v->num!=0;
    if(v->kind==PY3_SOBJ_BIGINT||v->kind==PY3_SOBJ_STR)return *v->text!=0;
    if(v->kind==PY3_SOBJ_VIEW)return so_get((SORef)v->num)->count!=0;
    if(v->kind==PY3_SOBJ_LIST||v->kind==PY3_SOBJ_TUPLE||v->kind==PY3_SOBJ_DICT||v->kind==PY3_SOBJ_SET)return v->count!=0;
    return 1;
}
static inline int so_add(SOValue *v,SORef k,SORef x){
    if(!v||!so_get(x)||v->count>=SO_MAX_SLOTS)return 0;
    if(v->count==v->cap){size_t cap=v->cap?v->cap*2:8;if(cap>SO_MAX_SLOTS)cap=SO_MAX_SLOTS;
        size_t delta=(cap-v->cap)*sizeof(SOPair);if(so_bytes+delta>SO_MAX_HEAP_BYTES)return 0;
        SOPair *p=realloc(v->items,cap*sizeof(*p));if(!p)return 0;v->items=p;v->cap=cap;so_bytes+=delta;}
    v->items[v->count++]=(SOPair){k,x};v->version++;return 1;
}
static inline int so_set(SOValue *v,SORef k,SORef x){
    if(!v||!so_get(k)||!so_get(x))return 0;
    for(size_t i=0;i<v->count;i++)if(so_eq(v->items[i].k,k)){v->items[i].v=x;return 1;}
    return so_add(v,k,x);
}
static inline SORef so_lookup(SOValue *v,SORef k){if(!v)return 0;for(size_t i=0;i<v->count;i++)if(so_eq(v->items[i].k,k))return v->items[i].v;return 0;}
static inline SORef so_named(SOValue *v,const char *k){if(!v)return 0;for(size_t i=0;i<v->count;i++){SOValue *key=so_get(v->items[i].k);if(key&&key->kind==PY3_SOBJ_STR&&!strcmp(key->text,k))return v->items[i].v;}return 0;}
static inline int so_put_name(SOValue *v,const char *k,SORef x){
    if(!v||!so_get(x))return 0;
    for(size_t i=0;i<v->count;i++){SOValue *key=so_get(v->items[i].k);if(key&&key->kind==PY3_SOBJ_STR&&!strcmp(key->text,k)){v->items[i].v=x;return 1;}}
    SORef key=so_text(PY3_SOBJ_STR,k);return key&&so_add(v,key,x);
}
/* Plain frozen records have a closed schema: all fields participate in
 * construction, no custom initialization or descriptors. Replace is a
 * shallow reconstruction, not a mutation or arbitrary object clone. */
static inline SORef so_record_new(const char *tag,SORef *args,size_t n){
    if(!*tag||n%2)return 0;
    for(size_t i=0;i<n;i+=2){SOValue *k=so_get(args[i]);if(!k||k->kind!=PY3_SOBJ_STR)return 0;
        for(size_t j=0;j<i;j+=2)if(so_eq(args[i],args[j]))return 0;}
    SORef r=so_new(PY3_SOBJ_OBJECT);SOValue *v=so_get(r);if(!v)return 0;
    size_t k=strlen(tag)+1;if(so_bytes+k>SO_MAX_HEAP_BYTES)return 0;
    v->tag=strdup(tag);if(!v->tag)return 0;so_bytes+=k;
    for(size_t i=0;i<n;i+=2)if(!so_add(v,args[i],args[i+1]))return 0;
    v->frozen_record=1;return r;
}
static inline SORef so_record_replace(SOValue *v,SORef *args,size_t n){
    if(!v||v->kind!=PY3_SOBJ_OBJECT||!v->frozen_record)return so_err("TypeError","replace() should be called on dataclass instances");
    if(n%2||v->count>SO_MAX_SLOTS/2)return 0;
    SORef fields[SO_MAX_SLOTS];
    for(size_t i=0;i<v->count;i++){fields[2*i]=v->items[i].k;fields[2*i+1]=v->items[i].v;}
    for(size_t i=0;i<n;i+=2){SOValue *key=so_get(args[i]);if(!key||key->kind!=PY3_SOBJ_STR)return 0;
        size_t j=0;while(j<v->count&&!so_eq(fields[2*j],args[i]))j++;
        if(j==v->count){char msg[1024];const char *name=strrchr(v->tag,'.');name=name?name+1:v->tag;
            if(snprintf(msg,sizeof(msg),"%s.__init__() got an unexpected keyword argument '%s'",name,key->text)>=(int)sizeof(msg))return 0;
            return so_err("TypeError",msg);}
        fields[2*j+1]=args[i+1];}
    return so_record_new(v->tag,fields,2*v->count);
}
/* Hashability check for the admitted default domain; mutable default objects
 * cannot silently become shared defaults. Frozen records are intentionally
 * excluded until their hash protocol has been implemented. */
static inline int so_record_default_ok(SOValue *v,unsigned depth){
    if(!v||depth>64)return 0;
    switch(v->kind){
    case PY3_SOBJ_NONE:case PY3_SOBJ_BOOL:case PY3_SOBJ_INT:case PY3_SOBJ_BIGINT:
    case PY3_SOBJ_STR:case PY3_SOBJ_PATH:case PY3_SOBJ_BYTES:case PY3_SOBJ_FLOAT:case PY3_SOBJ_COMPLEX:return 1;
    case PY3_SOBJ_TUPLE:for(size_t i=0;i<v->count;i++)if(!so_record_default_ok(so_get(v->items[i].v),depth+1))return 0;return 1;
    default:return 0;}
}
/* Existing scalar identity/equality authority. Extend only the record field
 * comparison path, with a bounded walk; unsupported/cyclic values fail
 * closed rather than silently returning unequal. */
static inline int so_record_equal(SORef a,SORef b,unsigned depth){
    if(a==b)return 1;if(depth>64)return -1;
    SOValue *x=so_get(a),*y=so_get(b);if(!x||!y)return -1;
    if(x->frozen_record||y->frozen_record){
        if(!x->frozen_record||!y->frozen_record||strcmp(x->tag,y->tag)||x->count!=y->count)return 0;
        for(size_t i=0;i<x->count;i++){SORef right=so_lookup(y,x->items[i].k);if(!right)return 0;int eq=so_record_equal(x->items[i].v,right,depth+1);if(eq!=1)return eq;}return 1;
    }
    if(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE||x->kind==PY3_SOBJ_DICT||x->kind==PY3_SOBJ_SET){
        if(x->kind!=y->kind||x->count!=y->count)return 0;
        for(size_t i=0;i<x->count;i++){SORef right=(x->kind==PY3_SOBJ_DICT||x->kind==PY3_SOBJ_SET)?so_lookup(y,x->items[i].k):y->items[i].v;if(!right)return 0;int eq=so_record_equal(x->items[i].v,right,depth+1);if(eq!=1)return eq;}return 1;
    }
    if(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_DICT||x->kind==PY3_SOBJ_SET||y->kind==PY3_SOBJ_LIST||y->kind==PY3_SOBJ_DICT||y->kind==PY3_SOBJ_SET)return 0;
    if(!so_record_default_ok(x,0)||!so_record_default_ok(y,0))return -1;
    return so_eq(a,b);
}
static inline SORef so_lock_new(void){SORef id=so_new(PY3_SOBJ_LOCK);if(!id)return 0;SOValue *v=so_get(id);if(pthread_mutex_init(&v->lock,NULL))return 0;if(pthread_cond_init(&v->cond,NULL)){pthread_mutex_destroy(&v->lock);return 0;}v->sync_ready=1;return id;}
/* Python Lock (not RLock) permits release by another thread. A condition
 * variable plus state bit implements that rule without unlocking a mutex
 * owned by another OS thread. Do not hold the global store lock while waiting. */
static inline int so_lock_acquire(SOValue *v){if(pthread_mutex_lock(&v->lock))return 0;while(v->held){if(pthread_cond_wait(&v->cond,&v->lock)){pthread_mutex_unlock(&v->lock);return 0;}}v->held=1;return pthread_mutex_unlock(&v->lock)==0;}
static inline int so_lock_release(SOValue *v){if(pthread_mutex_lock(&v->lock))return -1;if(!v->held){pthread_mutex_unlock(&v->lock);return 0;}v->held=0;int ok=pthread_cond_signal(&v->cond)==0;return pthread_mutex_unlock(&v->lock)==0&&ok?1:-1;}
static inline int so_ref(const char *p,SORef *r){
    if(*p!='v'&&*p!='e')return 0;unsigned long n=0;const char *q=p+1;if(!*q)return 0;
    for(;*q;q++){if(*q<'0'||*q>'9'||n>(UINT_MAX-(unsigned)(*q-'0'))/10)return 0;n=n*10+(unsigned)(*q-'0');}
    if(!n||!so_get((SORef)n)||((*p=='e')!=(so_get((SORef)n)->kind==PY3_SOBJ_ERROR)))return 0;*r=(SORef)n;return 1;
}
static inline int so_out(SORef id,char **out,size_t *len){SOValue *v=so_get(id);if(!v)return 0;char buf[32];int n=snprintf(buf,sizeof(buf),"%c%u",v->kind==PY3_SOBJ_ERROR?'e':'v',id);return n>0&&py3_copy(buf,(size_t)n,out,len);}
static inline int so_ascii_text(const char *s){return py3_ascii(s,strlen(s));}
static inline SORef so_str(SORef id,int repr){
    SOValue *v=so_get(id);if(!v)return 0;char buf[64];
    if(v->kind==PY3_SOBJ_NONE)return so_text(PY3_SOBJ_STR,"None");
    if(v->kind==PY3_SOBJ_BOOL)return so_text(PY3_SOBJ_STR,v->num?"True":"False");
    if(v->kind==PY3_SOBJ_BIGINT)return so_text(PY3_SOBJ_STR,v->text);
    if(v->kind==PY3_SOBJ_INT){snprintf(buf,sizeof(buf),"%lld",v->num);return so_text(PY3_SOBJ_STR,buf);}
    if(v->kind==PY3_SOBJ_ERROR||v->kind==PY3_SOBJ_EXC)return so_text(PY3_SOBJ_STR,v->text);
    if(v->kind==PY3_SOBJ_STR||v->kind==PY3_SOBJ_PATH){if(!repr)return so_text(PY3_SOBJ_STR,v->text);if(v->kind!=PY3_SOBJ_STR)return 0;
        size_t n=strlen(v->text);if(n>SO_MAX_TEXT/4)return 0;char *s=malloc(n*4+3);if(!s)return 0;
        char quote=strchr(v->text,'\'')&&!strchr(v->text,'"')?'"':'\'';size_t j=0;s[j++]=quote;
        for(size_t i=0;i<n;i++){unsigned char c=v->text[i];if(c==quote||c=='\\'){s[j++]='\\';s[j++]=c;}else if(c=='\n'||c=='\r'||c=='\t'){s[j++]='\\';s[j++]=c=='\n'?'n':c=='\r'?'r':'t';}else if(c<32||c==127){static const char hex[]="0123456789abcdef";s[j++]='\\';s[j++]='x';s[j++]=hex[c>>4];s[j++]=hex[c&15];}else s[j++]=c;}
        s[j++]=quote;s[j]=0;SORef out=so_text(PY3_SOBJ_STR,s);free(s);return out;}
    return 0; /* arbitrary container/instance repr is outside this ABI */
}
static inline SORef so_path_from(SORef id){SOValue *v=so_get(id);if(!v||(v->kind!=PY3_SOBJ_STR&&v->kind!=PY3_SOBJ_PATH))return so_err("TypeError","expected path-like text");char *s=NULL;size_t n=0;if(!py3_path(v->text,strlen(v->text),0,&s,&n))return 0;SORef r=so_text(PY3_SOBJ_PATH,s);free(s);return r;}
static inline SORef so_path_op(unsigned op,SORef a,SORef b){
    SOValue *v=so_get(a),*w=so_get(b);if(!v||v->kind!=PY3_SOBJ_PATH)return so_err("TypeError","expected Path");
    if(b&&(!w||(w->kind!=PY3_SOBJ_STR&&w->kind!=PY3_SOBJ_PATH)))return so_err("TypeError","expected path text");
    char *s=NULL;size_t n=0;unsigned native_op=op;
    if(!py3_scalar(native_op,v->text,strlen(v->text),w?w->text:"",w?strlen(w->text):0,&s,&n))return 0;
    SORef r=so_text(op==33?PY3_SOBJ_STR:PY3_SOBJ_PATH,s);free(s);return r;
}
/* The compiler emits one primitive at a time with an explicit continuation.
 * These routines never evaluate source, AST, bytecode, or user callbacks. */
typedef struct {char *p;size_t n,cap;} SOBuf;
static inline int so_buf(SOBuf *b,const char *p,size_t n){
    if(n>SO_MAX_TEXT||b->n>SO_MAX_TEXT-n)return 0;
    if(b->n+n+1>b->cap){size_t cap=b->cap?b->cap:128;while(cap<b->n+n+1)cap*=2;char *s=realloc(b->p,cap);if(!s)return 0;b->p=s;b->cap=cap;}
    memcpy(b->p+b->n,p,n);b->n+=n;b->p[b->n]=0;return 1;
}
static inline int so_bs(SOBuf *b,const char *p){return so_buf(b,p,strlen(p));}
static inline int so_bc(SOBuf *b,char c){return so_buf(b,&c,1);}
static inline int so_bnum(SOBuf *b,long long x){char t[64];int n=snprintf(t,sizeof(t),"%lld",x);return n>0&&so_buf(b,t,(size_t)n);}
static inline int so_quote(SOBuf *b,const char *s){
    if(!so_bc(b,'"'))return 0;
    for(;*s;s++){unsigned char c=*s;const char *esc=c=='"'?"\\\"":c=='\\'?"\\\\":c=='\b'?"\\b":c=='\f'?"\\f":c=='\n'?"\\n":c=='\r'?"\\r":c=='\t'?"\\t":NULL;
        if(esc){if(!so_bs(b,esc))return 0;}
        else if(c<32||c==127){char t[7];snprintf(t,sizeof(t),"\\u%04x",c);if(!so_bs(b,t))return 0;}
        else if(c>127||!so_bc(b,(char)c))return 0;
    }return so_bc(b,'"');
}
static inline int so_indent(SOBuf *b,unsigned depth,unsigned indent){if(!indent)return 1;if(!so_bc(b,'\n'))return 0;for(unsigned i=0;i<depth*indent;i++)if(!so_bc(b,' '))return 0;return 1;}
static inline int so_keycmp(const void *aa,const void *bb){const SOPair *a=aa,*b=bb;return strcmp(so_get(a->k)->text,so_get(b->k)->text);}
static inline int so_json_emit(SOBuf *b,SORef ref,unsigned depth,unsigned indent,int sort,int compact){
    if(depth>64)return 0;SOValue *v=so_get(ref);if(!v)return 0;
    switch(v->kind){
    case PY3_SOBJ_NONE:return so_bs(b,"null");case PY3_SOBJ_BOOL:return so_bs(b,v->num?"true":"false");case PY3_SOBJ_INT:return so_bnum(b,v->num);case PY3_SOBJ_BIGINT:return so_bs(b,v->text);case PY3_SOBJ_STR:return so_quote(b,v->text);
    case PY3_SOBJ_LIST:case PY3_SOBJ_TUPLE:case PY3_SOBJ_DICT:{int dict=v->kind==PY3_SOBJ_DICT;SOPair *items=v->items,*copy=NULL;int ok=0;
        if(dict){for(size_t i=0;i<v->count;i++)if(so_get(items[i].k)->kind!=PY3_SOBJ_STR)return 0;
            if(sort&&v->count){copy=malloc(v->count*sizeof(*copy));if(!copy)return 0;memcpy(copy,items,v->count*sizeof(*copy));qsort(copy,v->count,sizeof(*copy),so_keycmp);items=copy;}}
        if(!so_bc(b,dict?'{':'['))goto done;
        for(size_t i=0;i<v->count;i++){if(i&&!so_bs(b,indent||compact?",":", "))goto done;
            if(indent&&!so_indent(b,depth+1,indent))goto done;
            if(dict&&(!so_quote(b,so_get(items[i].k)->text)||!so_bs(b,compact?":":": ")))goto done;
            if(!so_json_emit(b,items[i].v,depth+1,indent,sort,compact))goto done;
        }
        if(indent&&v->count&&!so_indent(b,depth,indent))goto done;
        ok=so_bc(b,dict?'}':']');done:free(copy);return ok;}
    default:return 0;
    }
}
typedef struct {const char *start,*p;const char *message;int unsupported;} SOParse;
static inline void so_ws(SOParse *p){while(*p->p==' '||*p->p=='\t'||*p->p=='\r'||*p->p=='\n')p->p++;}
static inline SORef so_parse_error(SOParse *p,const char *m){if(!p->message)p->message=m;return 0;}
static inline int so_hex(int c){if(c>='0'&&c<='9')return c-'0';if(c>='a'&&c<='f')return c-'a'+10;if(c>='A'&&c<='F')return c-'A'+10;return -1;}
static inline SORef so_json_string(SOParse *p){
    if(*p->p!='"')return so_parse_error(p,"Expecting property name enclosed in double quotes");
    const char *begin=p->p++;SOBuf b={0};SORef r=0;
    while(*p->p&&*p->p!='"'){unsigned char c=*p->p++;
        if(c<32){p->p--;so_parse_error(p,"Invalid control character at");goto done;}
        if(c=='\\'){const char *slash=p->p-1;c=*p->p;if(!c){p->p=begin;so_parse_error(p,"Unterminated string starting at");goto done;}p->p++;
            switch(c){case '"':case '\\':case '/':break;case 'b':c='\b';break;case 'f':c='\f';break;case 'n':c='\n';break;case 'r':c='\r';break;case 't':c='\t';break;
            case 'u':{unsigned u=0;const char *pos=p->p-1;for(int i=0;i<4;i++){int h=so_hex((unsigned char)*p->p);if(h<0){p->p=pos;so_parse_error(p,"Invalid \\uXXXX escape");goto done;}u=u*16+(unsigned)h;p->p++;}if(!u||u>127){p->unsupported=1;goto done;}c=(unsigned char)u;break;}
            default:p->p=slash;so_parse_error(p,"Invalid \\escape");goto done;}
        }
        if(c>127||!so_bc(&b,(char)c)){p->unsupported=1;goto done;}
    }
    if(*p->p!='"'){p->p=begin;so_parse_error(p,"Unterminated string starting at");goto done;}
    p->p++;r=so_text(PY3_SOBJ_STR,b.p?b.p:"");done:free(b.p);return r;
}
static inline SORef so_json_read(SOParse *p,unsigned depth){
    if(depth>64){p->unsupported=1;return 0;}so_ws(p);char c=*p->p;
    if(c=='"')return so_json_string(p);
    if(!strncmp(p->p,"null",4)){p->p+=4;return so_new(PY3_SOBJ_NONE);}
    if(!strncmp(p->p,"true",4)){p->p+=4;return so_num(PY3_SOBJ_BOOL,1);}
    if(!strncmp(p->p,"false",5)){p->p+=5;return so_num(PY3_SOBJ_BOOL,0);}
    if(!strncmp(p->p,"NaN",3)||!strncmp(p->p,"Infinity",8)||!strncmp(p->p,"-Infinity",9)){p->unsupported=1;return 0;}
    if(c=='{'||c=='['){int dict=c=='{';char end=dict?'}':']';p->p++;SORef r=so_new(dict?PY3_SOBJ_DICT:PY3_SOBJ_LIST);SOValue *v=so_get(r);if(!v)return 0;so_ws(p);
        if(*p->p==end){p->p++;return r;}
        for(;;){SORef key=0;if(dict){so_ws(p);key=so_json_string(p);if(!key)return 0;so_ws(p);if(*p->p!=':')return so_parse_error(p,"Expecting ':' delimiter");p->p++;}
            SORef value=so_json_read(p,depth+1);if(!value)return 0;if(!(dict?so_set(v,key,value):so_add(v,0,value)))return 0;so_ws(p);
            if(*p->p==end){p->p++;return r;}if(*p->p!=',')return so_parse_error(p,"Expecting ',' delimiter");p->p++;}
    }
    if(c=='-'||(c>='0'&&c<='9')){const char *s=p->p;if(c=='-')p->p++;if(*p->p=='0')p->p++;else if(*p->p>='1'&&*p->p<='9'){do{p->p++;}while(*p->p>='0'&&*p->p<='9');}else{p->p=s;return so_parse_error(p,"Expecting value");}
        if(*p->p=='.'||*p->p=='e'||*p->p=='E'){p->unsupported=1;return 0;}
        char *raw=strndup(s,(size_t)(p->p-s));if(!raw)return 0;SORef r=so_exact_int(raw);free(raw);if(!r)p->unsupported=1;return r;
    }
    return so_parse_error(p,"Expecting value");
}
static inline SORef so_json_load(const char *s){SOParse p={s,s,NULL,0};SORef r=so_json_read(&p,0);if(r){so_ws(&p);if(!*p.p)return r;p.message="Extra data";}
    if(p.unsupported||!p.message)return 0;long long pos=p.p-p.start,line=1,col=1;for(const char *q=s;q<p.p;q++){if(*q=='\n'){line++;col=1;}else col++;}
    char msg[256];snprintf(msg,sizeof(msg),"%s: line %lld column %lld (char %lld)",p.message,line,col,pos);return so_err("JSONDecodeError",msg);
}
static inline int so_probe_real(SOBuf *b,double value){uint64_t bits;memcpy(&bits,&value,sizeof(bits));char text[17];snprintf(text,sizeof(text),"%016llx",(unsigned long long)bits);return so_bs(b,text);}
static inline int so_probe(SOBuf *b,SORef id,unsigned depth){
    if(depth>64)return 0;SOValue *v=so_get(id);if(!v)return 0;
    switch(v->kind){case PY3_SOBJ_NONE:return so_bs(b,"N;");case PY3_SOBJ_BOOL:return so_bs(b,v->num?"B1;":"B0;");case PY3_SOBJ_INT:return so_bc(b,'I')&&so_bnum(b,v->num)&&so_bc(b,';');
    case PY3_SOBJ_BIGINT:return so_bc(b,'I')&&so_bs(b,v->text)&&so_bc(b,';');
    case PY3_SOBJ_FLOAT:return so_bc(b,'F')&&so_probe_real(b,v->real)&&so_bc(b,';');
    case PY3_SOBJ_COMPLEX:return so_bc(b,'C')&&so_probe_real(b,v->real)&&so_probe_real(b,v->imag)&&so_bc(b,';');
    case PY3_SOBJ_BYTES:{static const char h[]="0123456789abcdef";if(!so_bc(b,'Y')||!so_bnum(b,v->num)||!so_bc(b,':'))return 0;for(size_t i=0;i<(size_t)v->num;i++){unsigned char c=v->text[i];if(!so_bc(b,h[c>>4])||!so_bc(b,h[c&15]))return 0;}return 1;}
    case PY3_SOBJ_STR:case PY3_SOBJ_PATH:return so_bc(b,v->kind==PY3_SOBJ_STR?'S':'P')&&so_bnum(b,(long long)strlen(v->text))&&so_bc(b,':')&&so_bs(b,v->text);
    case PY3_SOBJ_LIST:case PY3_SOBJ_TUPLE:case PY3_SOBJ_DICT:{if(!so_bc(b,v->kind==PY3_SOBJ_LIST?'L':v->kind==PY3_SOBJ_TUPLE?'T':'D')||!so_bc(b,'['))return 0;for(size_t i=0;i<v->count;i++){if(v->kind==PY3_SOBJ_DICT&&!so_probe(b,v->items[i].k,depth+1))return 0;if(!so_probe(b,v->items[i].v,depth+1))return 0;}return so_bc(b,']');}
    default:return 0;}
}
static inline int so_parse_refs(char *p,SORef *a,size_t *n){*n=0;if(!*p)return 1;while(p){char *q=strchr(p,',');if(q)*q++=0;if(*n>=SO_MAX_SLOTS||!so_ref(p,a+*n))return 0;(*n)++;p=q;}return 1;}
static inline int so_is_number(SOValue *v){return v&&(v->kind==PY3_SOBJ_INT||v->kind==PY3_SOBJ_BOOL);}
static inline int so_is_container(SOValue *v){return v&&(v->kind==PY3_SOBJ_LIST||v->kind==PY3_SOBJ_TUPLE||v->kind==PY3_SOBJ_DICT||v->kind==PY3_SOBJ_SET);}
static inline int so_is_text(SOValue *v){return v&&v->kind==PY3_SOBJ_STR;}
static inline SORef so_index(SOValue *v,SORef k){SOValue *key=so_get(k);if(!v||!key)return 0;if(v->kind==PY3_SOBJ_DICT){if(!so_hashable(key,0))return so_err("TypeError","unhashable key");SORef r=so_lookup(v,k);return r?r:so_err("KeyError","missing key");}
    if(!so_is_number(key))return so_err("TypeError","index must be int");long long i=key->num;
    if(v->kind==PY3_SOBJ_LIST||v->kind==PY3_SOBJ_TUPLE){if(i<0)i+=(long long)v->count;return i>=0&&(size_t)i<v->count?v->items[i].v:so_err("IndexError","index out of range");}
    if(v->kind==PY3_SOBJ_STR){size_t n=strlen(v->text);if(i<0)i+=(long long)n;if(i<0||(size_t)i>=n)return so_err("IndexError","string index out of range");char s[2]={v->text[i],0};return so_text(PY3_SOBJ_STR,s);}
    return so_err("TypeError","not subscriptable");
}
static inline SORef so_mkdir(const char *path,int parents,int exist_ok){char *p=strdup(path);if(!p)return 0;SORef r=0;for(char *q=p+1;parents&&*q;q++)if(*q=='/'){*q=0;if(mkdir(p,0777)&&errno!=EEXIST){free(p);return so_err("OSError","mkdir failed");}*q='/';}
    if(!mkdir(p,0777))r=so_new(PY3_SOBJ_NONE);else if(errno==EEXIST){struct stat st;if(exist_ok&&!stat(p,&st)&&S_ISDIR(st.st_mode))r=so_new(PY3_SOBJ_NONE);else r=so_err("FileExistsError","path exists");}else r=so_err(errno==ENOENT?"FileNotFoundError":"OSError","mkdir failed");free(p);return r;}
/* Adapt existing native scalar and queue primitives to persistent object
 * references. No duplicate crypto, clock, queue or argv-scanning engine. */
static inline SORef so_parse_int(const char *s){
    while(isspace((unsigned char)*s))s++;
    const char *end=s+strlen(s);while(end>s&&isspace((unsigned char)end[-1]))end--;
    if(end==s||(size_t)(end-s)>128)return 0;
    char buf[129];size_t k=0;const char *p=s;
    if(*p=='+'||*p=='-')buf[k++]=*p++;
    if(p==end)return 0;
    for(;p<end;p++){
        if(*p=='_'&&p>s&&p+1<end&&isdigit((unsigned char)p[-1])&&isdigit((unsigned char)p[1]))continue;
        if(!isdigit((unsigned char)*p))return 0;buf[k++]=*p;
    }
    buf[k]=0;return so_exact_int(buf);
}
static inline SORef so_scalar_adapter(unsigned op,SORef *args,size_t n){
    SOValue *x=n?so_get(args[0]):NULL,*y=n>1?so_get(args[1]):NULL;
    const char *a="",*b="";char number[32];char *out=NULL;size_t size=0;SORef result=0;
    switch(op){
    case 1:if(n!=2||!so_is_text(x)||!*x->text||strchr(x->text,'='))return 0;
        /* Preserve a missing variable's default object (including None). */
        if(!getenv(x->text))return args[1];a=x->text;break;
    case 2:case 3:if(n)return 0;break;
    case 4:if(n!=1||!so_is_number(x)||x->num<0||x->num>4096)return 0;
        snprintf(number,sizeof(number),"%lld",x->num);a=number;break;
    case 5:case 6:case 7:case 8:case 29:case 30:
        if(n!=1||!so_is_text(x))return 0;a=x->text;break;
    case 37:if(n!=2||!so_is_text(x)||!so_is_text(y))return 0;a=x->text;b=y->text;break;
    default:return 0;
    }
    if(py3_scalar(op,a,strlen(a),b,strlen(b),&out,&size)){
        result=(op==2||op==3)?so_parse_int(out):so_text(PY3_SOBJ_STR,out);
    }
    free(out);return result;
}
static inline SORef so_argadd(SOValue *p,SORef *a){
    SOValue *flag=so_get(a[1]),*type=so_get(a[2]),*required=so_get(a[4]),*action=so_get(a[5]),*help=so_get(a[6]);
    if(p->kind!=PY3_SOBJ_PARSER||p->count>=64||!so_is_text(flag)||strncmp(flag->text,"--",2)||!flag->text[2]||!so_is_text(type)||required->kind!=PY3_SOBJ_BOOL||!so_is_text(action)||(help->kind!=PY3_SOBJ_NONE&&!so_is_text(help)))return 0;
    if(strcmp(type->text,"str")&&strcmp(type->text,"int"))return 0;
    if(strcmp(action->text,"store")&&strcmp(action->text,"store_true"))return 0;
    if(!strcmp(action->text,"store_true")&&strcmp(type->text,"str"))return 0;
    if(so_lookup(p,a[1]))return 0;
    SORef spec=so_new(PY3_SOBJ_TUPLE);SOValue *s=so_get(spec);if(!s)return 0;
    for(size_t i=2;i<=5;i++)if(!so_add(s,0,a[i]))return 0;
    return so_add(p,a[1],spec)?so_new(PY3_SOBJ_NONE):0;
}
static inline SORef so_argparse(SOValue *p,SOValue *input){
    if(p->kind!=PY3_SOBJ_PARSER)return 0;
    const char *flags[64],*values[64];char kinds[64];const char **argv=NULL;char *storage=NULL;size_t argc=0;SORef result=0;
    for(size_t i=0;i<p->count;i++){
        flags[i]=so_get(p->items[i].k)->text;SOValue *s=so_get(p->items[i].v);
        kinds[i]=!strcmp(so_get(s->items[3].v)->text,"store_true")?'B':!strcmp(so_get(s->items[0].v)->text,"int")?'I':'S';
    }
    if(input->kind==PY3_SOBJ_NONE){if(!py3_process_argv(&storage,&argv,&argc))return 0;}
    else if(input->kind==PY3_SOBJ_LIST||input->kind==PY3_SOBJ_TUPLE){
        argc=input->count;argv=malloc((argc?argc:1)*sizeof(*argv));if(!argv)return 0;
        for(size_t i=0;i<argc;i++){SOValue *v=so_get(input->items[i].v);if(!so_is_text(v))goto done;argv[i]=v->text;}
    }else return 0;
    if(!py3_scan_flags(flags,kinds,p->count,argv,argc,values))goto done;
    SORef obj=so_new(PY3_SOBJ_OBJECT);SOValue *ns=so_get(obj);if(!ns)goto done;
    for(size_t i=0;i<p->count;i++){
        SOValue *s=so_get(p->items[i].v);SORef v=s->items[1].v;
        if(!values[i]&&so_get(s->items[2].v)->num)goto done;
        if(values[i])v=kinds[i]=='B'?so_num(PY3_SOBJ_BOOL,1):kinds[i]=='I'?so_parse_int(values[i]):so_text(PY3_SOBJ_STR,values[i]);
        else if(kinds[i]=='I'&&so_is_text(so_get(v)))v=so_parse_int(so_get(v)->text);
        char *field=strdup(flags[i]+2);if(!field)goto done;for(char *q=field;*q;q++)if(*q=='-')*q='_';
        /* Refuse ambiguous destination aliases rather than overwrite them. */
        int ok=v&&!so_named(ns,field)&&so_put_name(ns,field,v);free(field);if(!ok)goto done;
    }
    result=obj;
 done:free(argv);free(storage);return result;
}
static size_t so_queue_count=0;
static inline SORef so_queue_new(SOValue *capacity,int deque){
    if(!so_is_number(capacity)||capacity->num<0||capacity->num>PY3_QUEUE_CAP||(!deque&&!capacity->num)||so_queue_count>=PY3_QUEUE_SLOTS)return 0;
    SORef r=so_new(PY3_SOBJ_QUEUE);if(!r)return 0;Py3Queue *q=pq_new((size_t)capacity->num,deque);if(!q)return 0;
    so_get(r)->queue=q;so_queue_count++;return r;
}
static inline SORef so_queue_method(const char *cmd,SOValue *v,SORef *args,size_t n){
    Py3Queue *q=v->queue;if(!q)return 0;
    if(n==2&&((!q->deque&&!strcmp(cmd,"put_nowait"))||(q->deque&&(!strcmp(cmd,"append")||!strcmp(cmd,"appendleft"))))){
        char ref[32];int z=snprintf(ref,sizeof(ref),"v%u",args[1]);if(z<1||(size_t)z>=sizeof(ref))return 0;
        PQStatus status=pq_put(q,ref,(size_t)z,!strcmp(cmd,"appendleft"));
        if(status==PQ_OK&&q->deque)v->version++;return status==PQ_OK?so_new(PY3_SOBJ_NONE):status==PQ_FULL?so_err("Full",""):0;
    }
    if(n!=1)return 0;
    if((!q->deque&&!strcmp(cmd,"get_nowait"))||(q->deque&&(!strcmp(cmd,"pop")||!strcmp(cmd,"popleft")))){
        char *out=NULL;size_t size=0;SORef r=0;PQStatus status=pq_get(q,!strcmp(cmd,"pop"),0,&out,&size);
        if(status==PQ_OK){if(q->deque)v->version++;if(!out||!so_ref(out,&r))r=0;}else if(status==PQ_EMPTY)r=q->deque?so_err("IndexError","pop from an empty deque"):so_err("Empty","");
        free(out);return r;
    }
    if(!q->deque&&!strcmp(cmd,"qsize"))return so_num(PY3_SOBJ_INT,(long long)pq_count(q));
    if(q->deque&&!strcmp(cmd,"len"))return so_num(PY3_SOBJ_INT,(long long)pq_count(q));
    if(!q->deque&&!strcmp(cmd,"empty"))return so_num(PY3_SOBJ_BOOL,pq_count(q)==0);
    if(!q->deque&&!strcmp(cmd,"full"))return so_num(PY3_SOBJ_BOOL,pq_count(q)==q->cap);
    if(!q->deque&&!strcmp(cmd,"task_done")){PQStatus status=pq_task_done(q);return status==PQ_OK?so_new(PY3_SOBJ_NONE):status==PQ_INVALID?so_err("ValueError","task_done() called too many times"):0;}
    return 0;
}

#include "service_websocket.h"
#include "service_foundationdb.h"
/* Same root/edge/mark/sweep contract as tracing_gc.py, adapted to native
 * handles. Safe only at a quiescent compiler-generated boundary. Never
 * collect with suspended native waits or spawned tasks. Queue cells retain
 * their referenced object identities, not copies of the objects. */
static inline int so_mark_push(SORef r,SORef *work,size_t *count){
    if(!r)return 1;SOValue *v=so_get(r);if(!v)return 0;if(v->mark)return 1;
    if(*count>=SO_MAX_OBJECTS)return 0;v->mark=1;work[(*count)++]=r;return 1;
}
static inline int so_collect_roots_quiescent(const SORef *roots,size_t nroots){
    if(so_pending_waits||so_active_tasks)return 0;
    SORef *work=malloc(SO_MAX_OBJECTS*sizeof(*work));if(!work)return 0;
    size_t count=0;int ok=nroots>0;for(size_t i=0;ok&&i<nroots;i++)ok=so_mark_push(roots[i],work,&count);
    while(ok&&count){SOValue *v=so_get(work[--count]);
        if(v->kind==PY3_SOBJ_FRAME||v->kind==PY3_SOBJ_ITER||v->kind==PY3_SOBJ_VIEW)ok=so_mark_push((SORef)v->num,work,&count);
        if(ok&&v->kind==PY3_SOBJ_LOCK&&v->task_owner)ok=so_mark_push(v->task_owner,work,&count);
        if(ok&&v->kind==PY3_SOBJ_WS_CONNECTION&&v->transport){SOWire *w=v->transport;ok=so_mark_push(w->sending,work,&count)&&so_mark_push(w->read_error,work,&count);for(unsigned j=0;ok&&j<w->qcount;j++)ok=so_mark_push(w->queued[(w->qhead+j)%4],work,&count);}
        for(size_t i=0;ok&&v->items&&i<v->count;i++)ok=so_mark_push(v->items[i].k,work,&count)&&so_mark_push(v->items[i].v,work,&count);
        if(ok&&v->kind==PY3_SOBJ_QUEUE&&v->queue){Py3Queue *q=v->queue;pthread_mutex_lock(&q->lock);
            for(size_t i=0;ok&&i<q->count;i++){SORef r;PQItem *item=&q->items[(q->head+i)%q->cap];ok=so_ref(item->data,&r)&&so_mark_push(r,work,&count);}pthread_mutex_unlock(&q->lock);}
    }
    free(work);
    /* Retire dependent FDB handles before their owners. Marked values retain
     * owner references in their items; no future or transaction is orphaned. */
    if(ok)for(int kind=PY3_SOBJ_FDB_FUTURE;kind>=PY3_SOBJ_FDB_DATABASE;kind--)for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOValue *v=so_values[i];if(v&&!v->mark&&v->kind==(enum SOKind)kind)so_fdb_destroy(v);}
    for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOValue *v=so_values[i];if(!v)continue;
        if(ok&&!v->mark){if(v->queue){pq_destroy(v->queue);so_queue_count--;}
            if(v->key)py3_p256_free(v->key);
            if(v->file)fclose(v->file);
            if(v->transport)so_ws_free(v->transport);
            if(v->sync_ready){pthread_cond_destroy(&v->cond);pthread_mutex_destroy(&v->lock);}
            if(v->text){so_bytes-=(v->kind==PY3_SOBJ_BYTES?(size_t)v->num:strlen(v->text))+1;free(v->text);}
            if(v->tag){so_bytes-=strlen(v->tag)+1;free(v->tag);}
            so_bytes-=sizeof(*v)+v->cap*sizeof(SOPair);free(v->items);free(v);so_values[i]=NULL;so_live_objects--;
        }else v->mark=0;
    }
    return ok;
}
static inline int so_collect_quiescent(SORef root){return so_collect_roots_quiescent(&root,1);}
static inline SORef so_sync_object(enum SOKind kind){SORef r=so_new(kind);SOValue *v=so_get(r);if(!v)return 0;
    if(pthread_mutex_init(&v->lock,NULL))return 0;if(pthread_cond_init(&v->cond,NULL)){pthread_mutex_destroy(&v->lock);return 0;}v->sync_ready=1;return r;}
static inline SORef so_binary_encode(SOValue *x,int url){
    if(!x||x->kind!=PY3_SOBJ_BYTES)return so_err("TypeError","expected bytes");
    size_t n=(size_t)x->num,k=4*((n+2)/3);if(k>SO_MAX_TEXT)return 0;char *p=malloc(k+1);if(!p)return 0;
    k=bk_encode((unsigned char*)x->text,n,p);if(url)for(size_t i=0;i<k;i++){if(p[i]=='+')p[i]='-';else if(p[i]=='/')p[i]='_';}
    SORef r=so_bytes_new(p,k);free(p);return r;
}
/* Python's non-validating URL decoder ignores nonalphabet bytes; consume
 * only complete quartets or correctly padded tails. Strict legacy decoder
 * remains untouched. Noncanonical pad bits are accepted here. */
static inline SORef so_binary_decode(SOValue *x){
    if(!x||(x->kind!=PY3_SOBJ_BYTES&&x->kind!=PY3_SOBJ_STR))return so_err("TypeError","expected base64 input");
    size_t n=x->kind==PY3_SOBJ_BYTES?(size_t)x->num:strlen(x->text),j=0;unsigned char *out=malloc(n+1);if(!out)return 0;
    unsigned accum=0,digits=0,pad=0;int done=0;
    for(size_t i=0;i<n;i++){unsigned char c=x->text[i];if(c=='-')c='+';if(c=='_')c='/';int d=bk_digit(c);
        if(d>=0){pad=0;accum=(accum<<6)|(unsigned)d;digits++;if(digits==4){out[j++]=(unsigned char)(accum>>16);out[j++]=(unsigned char)(accum>>8);out[j++]=(unsigned char)accum;digits=0;accum=0;}}
        else if(c=='='&&digits>=2){pad++;if(digits+pad==4){if(digits==2)out[j++]=(unsigned char)(accum>>4);else{out[j++]=(unsigned char)(accum>>10);out[j++]=(unsigned char)(accum>>2);}done=1;break;}}}
    SORef r=(!done&&digits)?so_err("BinasciiError","Incorrect padding"):so_bytes_new(out,j);free(out);return r;
}
static inline SORef so_crypto(const char *cmd,SORef *args,size_t n){
    SOValue *x=n?so_get(args[0]):NULL,*y=n>1?so_get(args[1]):NULL,*z=n>2?so_get(args[2]):NULL;
    if(!strcmp(cmd,"crypto:generate")&&!n)return so_key_new(py3_p256_generate(),1);
    if(!strcmp(cmd,"crypto:load")&&n==1&&x->kind==PY3_SOBJ_BYTES){int error=0;void *key=py3_p256_load((unsigned char*)x->text,(size_t)x->num,&error);return key?so_key_new(key,0):error?0:so_err("ValueError","Invalid public key");}
    if(!strcmp(cmd,"crypto:curve")&&n==1&&x->kind==PY3_SOBJ_KEY){int kind=py3_p256_kind(x->key);return kind<0?0:so_num(PY3_SOBJ_BOOL,kind);}
    if(!strcmp(cmd,"crypto:ispublic")&&n==1)return so_num(PY3_SOBJ_BOOL,x->kind==PY3_SOBJ_KEY&&!x->num&&py3_p256_is_ec(x->key));
    if(!strcmp(cmd,"crypto:sha")&&n==1&&x->kind==PY3_SOBJ_BYTES){char *hex=NULL;size_t size=0;if(!py3_sha(x->text,(size_t)x->num,&hex,&size))return 0;SORef r=so_text(PY3_SOBJ_STR,hex);free(hex);return r;}
    if(n&&x->kind==PY3_SOBJ_KEY){
        if((!strcmp(cmd,"crypto:der")||!strcmp(cmd,"crypto:pem")||!strcmp(cmd,"crypto:public"))&&n==1){unsigned char *p=NULL;size_t size=0;if(!py3_p256_export(x->key,strcmp(cmd,"crypto:der")!=0,&p,&size))return 0;SORef r=0;
            if(!strcmp(cmd,"crypto:public")){int error=0;r=so_key_new(py3_p256_load(p,size,&error),0);}else r=so_bytes_new(p,size);free(p);return r;}
        if(!strcmp(cmd,"crypto:sign")&&n==2&&x->num&&y->kind==PY3_SOBJ_BYTES){unsigned char *sig=NULL;size_t size=0;if(!py3_p256_sign(x->key,(unsigned char*)y->text,(size_t)y->num,&sig,&size))return 0;SORef r=so_bytes_new(sig,size);free(sig);return r;}
        if(!strcmp(cmd,"crypto:verify")&&n==3&&!x->num&&y->kind==PY3_SOBJ_BYTES&&z->kind==PY3_SOBJ_BYTES){int k=py3_p256_kind(x->key);if(k<0)return 0;if(!k)return so_err("ValueError","Expected P-256 ECDSA public key");int ok=py3_p256_verify(x->key,(unsigned char*)y->text,(size_t)y->num,(unsigned char*)z->text,(size_t)z->num);return ok<0?0:ok?so_new(PY3_SOBJ_NONE):so_err("InvalidSignature","");}
    }
    return so_err("TypeError","unsupported cryptographic operand");
}
/* Scoped regular-file handles. The caller emits context cleanup, and the
 * quiescent collector owns a final descriptor release as a last resort.
 * Tempfile uses exclusive POSIX creation, not a guessed filename. No Python
 * subprocess, no process-global cwd changes, no implicit deletion of a
 * delete=False file. */
static inline int so_pathlike(SOValue *v){return v&&(v->kind==PY3_SOBJ_PATH||v->kind==PY3_SOBJ_STR);}
static inline SORef so_file_error(int e,const char *message){return so_err(e==ENOENT?"FileNotFoundError":e==EEXIST?"FileExistsError":"OSError",message);}
static inline SORef so_file_handle(FILE *f,const char *path,int binary){
    SORef r=so_text(PY3_SOBJ_FILE,path);SOValue *v=so_get(r);if(!v||!v->text){fclose(f);return 0;}v->file=f;v->file_binary=binary;return r;
}
static inline SORef so_file_open(SOValue *path,int binary){
    if(!so_pathlike(path))return so_err("TypeError","expected path-like text");
    int fd=open(path->text,O_RDONLY|O_CLOEXEC|O_NONBLOCK);if(fd<0)return so_file_error(errno,"file open failed");
    struct stat st;if(fstat(fd,&st)||!S_ISREG(st.st_mode)){close(fd);return so_err("OSError","only regular files are supported");}
    FILE *f=fdopen(fd,"rb");if(!f){int e=errno;close(fd);return so_file_error(e,"file open failed");}
    return so_file_handle(f,path->text,binary);
}
static inline SORef so_tempfile(SOValue *dir,SOValue *prefix){
    if(!so_pathlike(dir)||!so_is_text(prefix)||strchr(prefix->text,'/'))return so_err("TypeError","invalid temporary file directory or prefix");
    char *cwd=NULL;SOBuf name={0};SORef r=0;
    if(dir->text[0]!='/'){cwd=getcwd(NULL,0);if(!cwd||!so_bs(&name,cwd)||!so_bc(&name,'/'))goto done;}
    if(!so_bs(&name,dir->text)||!so_bc(&name,'/')||!so_bs(&name,prefix->text)||!so_bs(&name,"XXXXXX"))goto done;
    int fd=mkstemp(name.p);if(fd<0){r=so_file_error(errno,"temporary file creation failed");goto done;}
    if(fcntl(fd,F_SETFD,FD_CLOEXEC)<0){int e=errno;close(fd);unlink(name.p);r=so_file_error(e,"temporary file creation failed");goto done;}
    FILE *f=fdopen(fd,"w+b");if(!f){int e=errno;close(fd);unlink(name.p);r=so_file_error(e,"temporary file creation failed");goto done;}
    r=so_file_handle(f,name.p,1);if(!r)unlink(name.p);
 done:free(cwd);free(name.p);return r;
}
static inline SORef so_file_close(SOValue *v){
    if(v->kind!=PY3_SOBJ_FILE)return so_err("TypeError","expected file");
    FILE *f=v->file;v->file=NULL;if(f&&fclose(f))return so_file_error(errno,"file close failed");return so_new(PY3_SOBJ_NONE);
}
static inline SORef so_file_read(SOValue *v){
    if(v->kind!=PY3_SOBJ_FILE)return so_err("TypeError","expected file");
    if(!v->file)return so_err("ValueError","I/O operation on closed file.");
    char *p=malloc(SO_MAX_TEXT+1);if(!p)return 0;size_t n=fread(p,1,SO_MAX_TEXT+1,v->file);SORef r=0;
    if(ferror(v->file)){r=so_file_error(errno,"file read failed");goto done;}
    if(n>SO_MAX_TEXT)goto done;
    if(v->file_binary)r=so_bytes_new(p,n);
    else if(py3_ascii(p,n)){size_t k=0;for(size_t i=0;i<n;i++){if(p[i]=='\r'){p[k++]='\n';if(i+1<n&&p[i+1]=='\n')i++;}else p[k++]=p[i];}p[k]=0;r=so_text(PY3_SOBJ_STR,p);}
 done:free(p);return r;
}
static inline SORef so_file_write(SOValue *v,SOValue *value){
    if(v->kind!=PY3_SOBJ_FILE)return so_err("TypeError","expected file");if(!v->file)return so_err("ValueError","I/O operation on closed file.");
    if(!v->file_binary||value->kind!=PY3_SOBJ_BYTES)return so_err("TypeError","expected binary data");
    size_t n=(size_t)value->num;if(fwrite(value->text,1,n,v->file)!=n)return so_file_error(errno,"file write failed");return so_num(PY3_SOBJ_INT,(long long)n);
}
#include "service_datetime.h"
static inline SORef so_primitive(const char *cmd,SORef *args,size_t n){
    SORef a=n?args[0]:0,b=n>1?args[1]:0,c=n>2?args[2]:0;SOValue *x=so_get(a),*y=so_get(b),*z=so_get(c);
    int dt_handled=0;SORef dt=so_dt_dispatch(cmd,args,n,&dt_handled);if(dt_handled)return dt;
    #define CMD(s) (!strcmp(cmd,s))
    #define PREFIX(s) (!strncmp(cmd,s,sizeof(s)-1))
    #define BOOL(v) so_num(PY3_SOBJ_BOOL,(v)!=0)
    if(CMD("compile_lab_id")&&n==1&&so_is_text(x)&&!strcmp(x->text,"[a-f0-9]{32}\\Z"))return so_new(PY3_SOBJ_LAB_ID_PATTERN);
    if(CMD("compiled_fullmatch")&&n==2&&x->kind==PY3_SOBJ_LAB_ID_PATTERN&&so_is_text(y)){size_t k=strlen(y->text);return BOOL(k==32&&strspn(y->text,"abcdef0123456789")==32);}
    if(CMD("type_name")&&n==1&&x->kind==PY3_SOBJ_EXC&&x->count){SOValue *err=so_get(x->items[0].v);return err&&err->kind==PY3_SOBJ_ERROR?so_text(PY3_SOBJ_STR,err->tag):0;}
    if(CMD("argparse_error")&&n==2&&x->kind==PY3_SOBJ_PARSER&&so_is_text(y))return so_err("ValueError",y->text);
    if(CMD("monotonic_seconds")&&!n){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))return so_err("OSError","monotonic clock failed");return so_real_new(PY3_SOBJ_FLOAT,(double)t.tv_sec+(double)t.tv_nsec/1e9,0);}
    if(CMD("identity")&&n==1)return so_num(PY3_SOBJ_INT,a);
    if(CMD("envlen")&&!n){extern char **environ;size_t k=0;for(char **p=environ;p&&*p;p++)k++;return so_num(PY3_SOBJ_INT,(long long)k);}
    if(CMD("open_text")&&n==1)return so_file_open(x,0);
    if(CMD("open_binary")&&n==1)return so_file_open(x,1);
    if(CMD("tempfile")&&n==2)return so_tempfile(x,y);
    if(CMD("file_close")&&n==1)return so_file_close(x);
    if(CMD("file_read")&&n==1)return so_file_read(x);
    if(CMD("file_write")&&n==2)return so_file_write(x,y);
    if((CMD("file_flush")||CMD("file_fsync"))&&n==1&&x->kind==PY3_SOBJ_FILE){if(!x->file)return so_err("ValueError","I/O operation on closed file.");int rc=CMD("file_flush")?fflush(x->file):fsync(fileno(x->file));return rc?so_file_error(errno,"file synchronization failed"):so_new(PY3_SOBJ_NONE);}
    if(CMD("read_bytes")&&n==1&&x->kind==PY3_SOBJ_PATH){SORef f=so_file_open(x,1);SOValue *v=so_get(f);if(!v||v->kind==PY3_SOBJ_ERROR)return f;SORef result=so_file_read(v),closed=so_file_close(v);SOValue *c=so_get(closed);return c&&c->kind==PY3_SOBJ_ERROR?closed:result;}
    if(CMD("unlink")&&n==2&&x->kind==PY3_SOBJ_PATH&&y->kind==PY3_SOBJ_BOOL){if(unlink(x->text)&&!(errno==ENOENT&&y->num))return so_file_error(errno,"unlink failed");return so_new(PY3_SOBJ_NONE);}
    if(CMD("os_replace")&&n==2&&so_pathlike(x)&&so_pathlike(y)){if(rename(x->text,y->text))return so_file_error(errno,"rename failed");return so_new(PY3_SOBJ_NONE);}
    if(PREFIX("crypto:"))return so_crypto(cmd,args,n);
    if(CMD("b64encode")&&n==1)return so_binary_encode(x,0);
    if(CMD("b64decode_strict")&&n==1){
        if(!x||(x->kind!=PY3_SOBJ_STR&&x->kind!=PY3_SOBJ_BYTES))return so_err("TypeError","expected base64 input");
        size_t k=x->kind==PY3_SOBJ_BYTES?(size_t)x->num:strlen(x->text);unsigned char *out=malloc(k+1);if(!out)return 0;
        size_t j=0;unsigned acc=0,digits=0,pad=0;int finished=0,valid=1;
        for(size_t i=0;i<k;i++){unsigned char ch=x->text[i];int d=bk_digit(ch);
            if(finished){valid=0;break;}
            if(d>=0&&!pad){acc=(acc<<6)|(unsigned)d;if(++digits==4){out[j++]=acc>>16;out[j++]=acc>>8;out[j++]=acc;digits=acc=0;}}
            else if(ch=='='&&digits>=2){if(++pad+digits==4){if(digits==2)out[j++]=acc>>4;else{out[j++]=acc>>10;out[j++]=acc>>2;}finished=1;}}
            else{valid=0;break;}}
        SORef r=valid&&(finished||!digits)?so_bytes_new(out,j):so_err("BinasciiError","invalid base64 padding or alphabet");free(out);return r;}
    if(CMD("b64urlencode")&&n==1)return so_binary_encode(x,1);
    if(CMD("b64urldecode")&&n==1)return so_binary_decode(x);
    if(CMD("encode")&&n==1&&so_is_text(x))return so_bytes_new(x->text,strlen(x->text));
    if(CMD("decode")&&n==1&&x->kind==PY3_SOBJ_BYTES){if(!py3_ascii(x->text,(size_t)x->num))return so_err("UnicodeDecodeError","non-ASCII bytes in native text domain");return so_text(PY3_SOBJ_STR,x->text);}
    if(CMD("rstrip")&&n==2&&x->kind==PY3_SOBJ_BYTES&&y->kind==PY3_SOBJ_BYTES){size_t k=(size_t)x->num;while(k&&memchr(y->text,(unsigned char)x->text[k-1],(size_t)y->num))k--;return so_bytes_new(x->text,k);}
    if(CMD("len")&&n==1&&x->kind==PY3_SOBJ_BYTES)return so_num(PY3_SOBJ_INT,x->num);
    if(PREFIX("scalar:")){unsigned op=(unsigned)strtoul(cmd+7,NULL,10);return so_scalar_adapter(op,args,n);}
    if(CMD("format_hex16")&&n==1)return so_format_hex16(x);
    if(CMD("intpair")&&(n==1||n==2))return BOOL(so_integer(x)&&(n==1||so_integer(y)));
    if(CMD("int")&&n==1){if(x->kind==PY3_SOBJ_BIGINT)return a;if(so_is_number(x))return so_num(PY3_SOBJ_INT,x->num);if(so_is_text(x))return so_parse_int(x->text);return 0;}
    if(CMD("argparser")&&n==3&&(x->kind==PY3_SOBJ_NONE||so_is_text(x))&&y->kind==PY3_SOBJ_BOOL&&z->kind==PY3_SOBJ_BOOL)return so_new(PY3_SOBJ_PARSER);
    if(CMD("argadd")&&n==7)return so_argadd(x,args);
    if(CMD("argparse")&&n==2)return so_argparse(x,y);
    if((CMD("queue")||CMD("deque"))&&n==1)return so_queue_new(x,CMD("deque"));
    if(x&&x->kind==PY3_SOBJ_QUEUE&&(!strcmp(cmd,"put_nowait")||!strcmp(cmd,"get_nowait")||!strcmp(cmd,"append")||!strcmp(cmd,"appendleft")||!strcmp(cmd,"pop")||!strcmp(cmd,"popleft")||!strcmp(cmd,"qsize")||!strcmp(cmd,"empty")||!strcmp(cmd,"full")||!strcmp(cmd,"task_done")||!strcmp(cmd,"len")))return so_queue_method(cmd,x,args,n);
    if(((CMD("collect_quiescent")&&n==1)||(CMD("collect_roots_quiescent")&&n>=1))&&x->kind==PY3_SOBJ_FRAME){if(so_pending_waits||so_active_tasks)return BOOL(0);return so_collect_roots_quiescent(args,n)?BOOL(1):0;}
    if(CMD("event")&&!n)return so_sync_object(PY3_SOBJ_EVENT);
    if(n&&x->kind==PY3_SOBJ_EVENT){if(CMD("is_set")&&n==1)return BOOL(x->held);if((CMD("set")||CMD("clear"))&&n==1){x->held=CMD("set");return so_new(PY3_SOBJ_NONE);}}
    if(CMD("thread_name")&&n==1)return x->kind==PY3_SOBJ_STR||x->kind==PY3_SOBJ_NONE?so_new(PY3_SOBJ_NONE):0;
    if(PREFIX("thread:" )&&n>=1&&x->kind==PY3_SOBJ_FRAME){SORef r=so_sync_object(PY3_SOBJ_THREAD);SOValue *v=so_get(r);if(!v)return 0;size_t k=strlen(cmd+7)+1;if(so_bytes+k>SO_MAX_HEAP_BYTES)return 0;v->tag=strdup(cmd+7);if(!v->tag)return 0;so_bytes+=k;for(size_t i=0;i<n;i++)if(!so_add(v,0,args[i]))return 0;return r;}
    if(n&&x->kind==PY3_SOBJ_THREAD){
        if(CMD("timer_configure")&&n==2&&!x->held&&!x->timer){double seconds,im;if(!so_real_parts(y,&seconds,&im)||im||!isfinite(seconds)||seconds<0||seconds>86400)return so_err("ValueError","invalid timer interval");x->timer=1;x->timer_ms=(long long)ceil(seconds*1000);return a;}
        if(CMD("timer_cancel")&&n==1&&x->timer){x->timer_cancelled=1;return so_new(PY3_SOBJ_NONE);}
        if(CMD("attrset:daemon")&&n==2&&x->timer&&!x->held&&y->kind==PY3_SOBJ_BOOL&&y->num)return so_new(PY3_SOBJ_NONE);
        if(PREFIX("thread_is:")&&n==1)return BOOL(!strcmp(x->tag,cmd+10));
        if(CMD("thread_arg")&&n==2&&so_is_number(y)&&y->num>=0&&(size_t)y->num<x->count)return x->items[y->num].v;
        if(CMD("thread_begin")&&n==1){pthread_mutex_lock(&x->lock);int started=x->held;if(!started){SORef context=so_new_task_context(x->items[0].v);if(!context){pthread_mutex_unlock(&x->lock);return 0;}x->items[0].v=context;if(x->timer)x->timer_due=so_ws_clock()+x->timer_ms;x->held=1;so_active_tasks++;}pthread_mutex_unlock(&x->lock);return started?so_err("RuntimeError","threads can only be started once"):so_new(PY3_SOBJ_NONE);}
        if(CMD("thread_done")&&n==2){pthread_mutex_lock(&x->lock);if(x->held!=1){pthread_mutex_unlock(&x->lock);return 0;}x->held=2;x->num=y->kind==PY3_SOBJ_ERROR;so_active_tasks--;pthread_cond_broadcast(&x->cond);pthread_mutex_unlock(&x->lock);return x->num?0:so_new(PY3_SOBJ_NONE);}
        if(CMD("is_alive")&&n==1){pthread_mutex_lock(&x->lock);int alive=x->held==1;pthread_mutex_unlock(&x->lock);return BOOL(alive);}
    }
    if(CMD("none")&&!n)return so_new(PY3_SOBJ_NONE);
    if(CMD("true")&&!n)return BOOL(1);
    if(CMD("false")&&!n)return BOOL(0);
    if(CMD("frame")&&n<=1){if(n&&x->kind!=PY3_SOBJ_FRAME)return 0;SORef r=so_new(PY3_SOBJ_FRAME);if(r)so_get(r)->num=a;return r;}
    if(PREFIX("callback:")&&n==1&&x->kind==PY3_SOBJ_FRAME){SORef r=so_new(PY3_SOBJ_CALLBACK);SOValue *v=so_get(r);if(!v)return 0;size_t k=strlen(cmd+9)+1;if(so_bytes+k>SO_MAX_HEAP_BYTES)return 0;v->tag=strdup(cmd+9);if(!v->tag)return 0;so_bytes+=k;return so_add(v,0,a)?r:0;}
    if(PREFIX("callback_is:")&&n==1)return BOOL(x->kind==PY3_SOBJ_CALLBACK&&x->tag&&!strcmp(x->tag,cmd+12));
    if(CMD("callback_frame")&&n==1&&x->kind==PY3_SOBJ_CALLBACK)return x->items[0].v;
    if(PREFIX("getcapture:")&&n==1&&x->kind==PY3_SOBJ_FRAME){SOValue *parent=so_get(so_named(x,"__so_parent"));if(!parent||parent->kind!=PY3_SOBJ_FRAME)return 0;SORef v=so_named(parent,cmd+11);return v?v:so_err("NameError","unbound free variable");}
    if(PREFIX("record:"))return so_record_new(cmd+7,args,n);
    if(CMD("record_replace")&&n>=1)return so_record_replace(x,args+1,n-1);
    if(CMD("record_default")&&n==1)return so_record_default_ok(x,0)?a:so_err("TypeError","unsupported frozen record default value");
    if(PREFIX("object:")&&!n){SORef r=so_new(PY3_SOBJ_OBJECT);if(r){SOValue *v=so_get(r);size_t k=strlen(cmd+7)+1;if(so_bytes+k>SO_MAX_HEAP_BYTES)return 0;v->tag=strdup(cmd+7);if(!v->tag)return 0;so_bytes+=k;}return r;}
    if(CMD("module")&&n==1&&x->kind==PY3_SOBJ_FRAME)return so_module_context(x);
    if(PREFIX("init:")&&n==1&&x->kind==PY3_SOBJ_FRAME){if(so_named(x,cmd))return BOOL(0);SORef flag=BOOL(1);return flag&&so_put_name(x,cmd,flag)?flag:0;}
    if((PREFIX("del:")||PREFIX("delg:"))&&n==1&&x->kind==PY3_SOBJ_FRAME){int global=cmd[3]=='g';SOValue *f=global?so_global_frame(x):x;if(!f)return 0;const char *name=cmd+(global?5:4);for(size_t i=0;i<f->count;i++){SOValue *key=so_get(f->items[i].k);if(key&&key->kind==PY3_SOBJ_STR&&!strcmp(key->text,name)){memmove(f->items+i,f->items+i+1,(f->count-i-1)*sizeof(SOPair));f->count--;f->version++;break;}}return so_new(PY3_SOBJ_NONE);}
    if((PREFIX("get:")||PREFIX("getg:"))&&n==1&&x->kind==PY3_SOBJ_FRAME){int global=cmd[3]=='g';SOValue *f=global?so_global_frame(x):x;if(!f)return 0;SORef r=so_named(f,cmd+(global?5:4));return r?r:so_err(global?"NameError":"UnboundLocalError","unbound name");}
    if((PREFIX("put:")||PREFIX("putg:"))&&n==2&&x->kind==PY3_SOBJ_FRAME){int global=cmd[3]=='g';SOValue *f=global?so_global_frame(x):x;if(!f)return 0;return so_put_name(f,cmd+(global?5:4),b)?so_new(PY3_SOBJ_NONE):0;}
    if(PREFIX("attr:")&&n==1){if(x->kind==PY3_SOBJ_OBJECT){SORef r=so_named(x,cmd+5);return r?r:so_err("AttributeError","missing attribute");}
        if(x->kind==PY3_SOBJ_FILE&&!strcmp(cmd+5,"name"))return so_text(PY3_SOBJ_STR,x->text);
        if(x->kind==PY3_SOBJ_FILE&&!strcmp(cmd+5,"closed"))return BOOL(!x->file);
        if(x->kind==PY3_SOBJ_PATH&&!strcmp(cmd+5,"parent"))return so_path_op(27,a,0);
        if(x->kind==PY3_SOBJ_PATH&&!strcmp(cmd+5,"name"))return so_path_op(33,a,0);return so_err("AttributeError","missing attribute");}
    if(PREFIX("attrset:")&&n==2&&x->kind==PY3_SOBJ_OBJECT){if(x->frozen_record){char msg[1024];if(snprintf(msg,sizeof(msg),"cannot assign to field '%s'",cmd+8)>=(int)sizeof(msg))return 0;return so_err("FrozenInstanceError",msg);}return so_put_name(x,cmd+8,b)?so_new(PY3_SOBJ_NONE):0;}
    if(PREFIX("isclass:")&&n==1)return BOOL(x->kind==PY3_SOBJ_OBJECT&&x->tag&&!strcmp(x->tag,cmd+8));
    if(CMD("catch")&&n==1&&x->kind==PY3_SOBJ_ERROR){SORef r=so_text(PY3_SOBJ_EXC,x->text);return r&&so_add(so_get(r),0,a)?r:0;}
    if(PREFIX("error_from:")&&n==2&&so_is_text(x)&&y->kind==PY3_SOBJ_EXC){SORef r=so_err(cmd+11,x->text);return r&&so_add(so_get(r),0,b)?r:0;}
    if(PREFIX("error:")&&n==1&&so_is_text(x))return so_err(cmd+6,x->text);
    if(PREFIX("erris:")&&n==1&&x->kind==PY3_SOBJ_ERROR){const char *k=cmd+6;return BOOL(!strcmp(k,x->tag)||!strcmp(k,"Exception")||!strcmp(k,"BaseException")||(!strcmp(k,"ConnectionClosed")&&(!strcmp(x->tag,"ConnectionClosedOK")||!strcmp(x->tag,"ConnectionClosedError")))||(!strcmp(k,"AttributeError")&&!strcmp(x->tag,"FrozenInstanceError"))||(!strcmp(k,"ValueError")&&(!strcmp(x->tag,"JSONDecodeError")||!strcmp(x->tag,"BinasciiError")||!strcmp(x->tag,"UnicodeDecodeError")))||(!strcmp(k,"UnicodeError")&&!strcmp(x->tag,"UnicodeDecodeError"))||(!strcmp(k,"OSError")&&(!strcmp(x->tag,"FileNotFoundError")||!strcmp(x->tag,"FileExistsError")||!strcmp(x->tag,"TimeoutError")||!strcmp(x->tag,"ConnectionError")||!strcmp(x->tag,"BrokenPipeError")||!strcmp(x->tag,"ConnectionResetError")||!strcmp(x->tag,"ConnectionAbortedError")||!strcmp(x->tag,"ConnectionRefusedError")))||(!strcmp(k,"ConnectionError")&&(!strcmp(x->tag,"BrokenPipeError")||!strcmp(x->tag,"ConnectionResetError")||!strcmp(x->tag,"ConnectionAbortedError")||!strcmp(x->tag,"ConnectionRefusedError"))));}
    if(CMD("str")&&n==1)return so_str(a,0);
    if(CMD("repr")&&n==1)return so_str(a,1);
    if(CMD("truth")&&n==1)return BOOL(so_truth(x));
    if(CMD("not")&&n==1)return BOOL(!so_truth(x));
    if(CMD("isnone")&&n==1)return BOOL(x->kind==PY3_SOBJ_NONE);
    if(CMD("is_thread")&&n==1)return BOOL(x->kind==PY3_SOBJ_THREAD);
    if(CMD("is_ws_connection")&&n==1)return BOOL(x->kind==PY3_SOBJ_WS_CONNECTION);
    if(CMD("is_ws_server")&&n==1)return BOOL(x->kind==PY3_SOBJ_WS_SERVER);
    if(CMD("is_file_handle")&&n==1)return BOOL(x->kind==PY3_SOBJ_FILE);
    if(PREFIX("isinstance:")&&n==1){const char *k=cmd+11;return BOOL((!strcmp(k,"str")&&x->kind==PY3_SOBJ_STR)||(!strcmp(k,"int")&&so_integer(x))||(!strcmp(k,"bool")&&x->kind==PY3_SOBJ_BOOL)||(!strcmp(k,"dict")&&x->kind==PY3_SOBJ_DICT)||(!strcmp(k,"list")&&x->kind==PY3_SOBJ_LIST)||(!strcmp(k,"tuple")&&x->kind==PY3_SOBJ_TUPLE)||(!strcmp(k,"Path")&&x->kind==PY3_SOBJ_PATH)||(!strcmp(k,"bytes")&&x->kind==PY3_SOBJ_BYTES)||(!strcmp(k,"float")&&x->kind==PY3_SOBJ_FLOAT)||(!strcmp(k,"complex")&&x->kind==PY3_SOBJ_COMPLEX));}
    if(CMD("is")&&n==2){if(a==b)return BOOL(1);if(x->kind==PY3_SOBJ_NONE||y->kind==PY3_SOBJ_NONE)return BOOL(x->kind==y->kind);if(x->kind==PY3_SOBJ_BOOL||y->kind==PY3_SOBJ_BOOL)return BOOL(x->kind==y->kind&&x->num==y->num);if(so_is_container(x)||x->kind==PY3_SOBJ_OBJECT||x->kind==PY3_SOBJ_LOCK||x->kind==PY3_SOBJ_QUEUE||x->kind==PY3_SOBJ_PARSER||x->kind==PY3_SOBJ_EVENT||x->kind==PY3_SOBJ_THREAD||x->kind==PY3_SOBJ_KEY||x->kind==PY3_SOBJ_CALLBACK||x->kind==PY3_SOBJ_WS_CONNECTION||x->kind==PY3_SOBJ_WS_SERVER||x->kind==PY3_SOBJ_FILE)return BOOL(a==b);return 0;}
    if((CMD("eq")||CMD("ne"))&&n==2){if(x->frozen_record||y->frozen_record){int eq=so_record_equal(a,b,0);return eq<0?0:BOOL(eq==CMD("eq"));}if(so_is_container(x)||so_is_container(y)){int eq=so_record_equal(a,b,0);return eq<0?0:BOOL(eq==CMD("eq"));}return BOOL(so_eq(a,b)==CMD("eq"));}
    if((CMD("lt")||CMD("le")||CMD("gt")||CMD("ge"))&&n==2){if(so_real_kind(x)||so_real_kind(y)){
        if(x->kind==PY3_SOBJ_COMPLEX||y->kind==PY3_SOBJ_COMPLEX)return 0;
        double a,b,c,d;if(!so_real_parts(x,&a,&b)||!so_real_parts(y,&c,&d))return 0;
        if(so_integer(x)&&!so_real_equal_integer(a,x)||so_integer(y)&&!so_real_equal_integer(c,y))return 0;
        return BOOL(CMD("lt")?a<c:CMD("le")?a<=c:CMD("gt")?a>c:a>=c);}
        int cmp;if(so_is_number(x)&&so_is_number(y))cmp=x->num<y->num?-1:x->num>y->num;else if(so_is_text(x)&&so_is_text(y))cmp=strcmp(x->text,y->text);else return so_err("TypeError","unsupported comparison");return BOOL(CMD("lt")?cmp<0:CMD("le")?cmp<=0:CMD("gt")?cmp>0:cmp>=0);}
    if((CMD("add")||CMD("sub")||CMD("mul"))&&n==2){if(so_real_kind(x)||so_real_kind(y))return so_real_arithmetic(cmd,x,y);if(so_is_number(x)&&so_is_number(y)){long long v;int bad=CMD("add")?__builtin_add_overflow(x->num,y->num,&v):CMD("sub")?__builtin_sub_overflow(x->num,y->num,&v):__builtin_mul_overflow(x->num,y->num,&v);return bad?0:so_num(PY3_SOBJ_INT,v);}
        if(CMD("mul")&&so_is_text(x)&&so_is_number(y)){size_t size=strlen(x->text);long long k=y->num;if(k<=0||!size)return so_text(PY3_SOBJ_STR,"");if((unsigned long long)k>SO_MAX_TEXT/size)return 0;char *buf=malloc(size*(size_t)k+1);if(!buf)return 0;for(long long i=0;i<k;i++)memcpy(buf+i*size,x->text,size);buf[size*k]=0;SORef r=so_text(PY3_SOBJ_STR,buf);free(buf);return r;}
        if(CMD("add")&&so_is_text(x)&&so_is_text(y)){SOBuf buf={0};SORef r=so_bs(&buf,x->text)&&so_bs(&buf,y->text)?so_text(PY3_SOBJ_STR,buf.p):0;free(buf.p);return r;}return so_err("TypeError","unsupported operands");}
    if(CMD("neg")&&n==1&&so_real_kind(x))return so_real_new(x->kind,-x->real,x->kind==PY3_SOBJ_COMPLEX?-x->imag:0);
    if(CMD("neg")&&n==1&&so_is_number(x))return x->num==LLONG_MIN?0:so_num(PY3_SOBJ_INT,-x->num);
    if((CMD("max")||CMD("min"))&&n==2&&so_is_number(x)&&so_is_number(y))return (CMD("max")?x->num>=y->num:x->num<=y->num)?a:b;
    if(CMD("len")&&n==1){if(so_is_text(x))return so_num(PY3_SOBJ_INT,(long long)strlen(x->text));if(so_is_container(x))return so_num(PY3_SOBJ_INT,(long long)x->count);if(x->kind==PY3_SOBJ_VIEW)return so_num(PY3_SOBJ_INT,(long long)so_get((SORef)x->num)->count);return so_err("TypeError","object has no length");}
    if(CMD("str_replace")&&n==3&&so_is_text(x)&&so_is_text(y)&&so_is_text(z)){
        if(!*y->text)return so_err("ValueError","empty replacement needle outside native subset");
        SOBuf out={0};const char *p=x->text,*hit;size_t needle=strlen(y->text);int good=1;
        while((hit=strstr(p,y->text))){for(;p<hit;p++)if(!so_bc(&out,*p)){good=0;break;}if(!good||!so_bs(&out,z->text)){good=0;break;}p=hit+needle;}
        SORef r=good&&so_bs(&out,p)?so_text(PY3_SOBJ_STR,out.p?out.p:""):0;free(out.p);return r;}
    if((CMD("lower")||CMD("upper"))&&n==1&&so_is_text(x)){char *t=strdup(x->text);if(!t)return 0;for(char *p=t;*p;p++){if(CMD("lower")&&*p>='A'&&*p<='Z')*p+=32;else if(CMD("upper")&&*p>='a'&&*p<='z')*p-=32;}SORef r=so_text(PY3_SOBJ_STR,t);free(t);return r;}
    if((CMD("startswith")||CMD("endswith"))&&n==2&&so_is_text(x)&&so_is_text(y)){size_t i=strlen(x->text),j=strlen(y->text);return BOOL(i>=j&&!memcmp(x->text+(CMD("endswith")?i-j:0),y->text,j));}
    if(CMD("slice")&&n==4&&(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE||so_is_text(x))){
        SOValue *step=so_get(args[3]);if(!step||(step->kind!=PY3_SOBJ_NONE&&!so_is_number(step)))return 0;
        long long k=step->kind==PY3_SOBJ_NONE?1:step->num;if(!k)return so_err("ValueError","slice step cannot be zero");
        long long size=so_is_text(x)?(long long)strlen(x->text):(long long)x->count;
        if((y->kind!=PY3_SOBJ_NONE&&!so_is_number(y))||(z->kind!=PY3_SOBJ_NONE&&!so_is_number(z)))return 0;
        long long lo=y->kind==PY3_SOBJ_NONE?(k>0?0:size-1):y->num,hi=z->kind==PY3_SOBJ_NONE?(k>0?size:-1):z->num;
        if(y->kind!=PY3_SOBJ_NONE&&lo<0)lo+=size;if(z->kind!=PY3_SOBJ_NONE&&hi<0)hi+=size;
        long long floor=k>0?0:-1,ceil=k>0?size:size-1;
        if(lo<floor)lo=floor;if(lo>ceil)lo=ceil;if(hi<floor)hi=floor;if(hi>ceil)hi=ceil;
        SORef r=so_is_text(x)?0:so_new(x->kind);SOValue *v=so_get(r);SOBuf out={0};
        for(long long i=lo;k>0?i<hi:i>hi;){if(so_is_text(x)){if(!so_bc(&out,x->text[i])){free(out.p);return 0;}}else if(!v||!so_add(v,0,x->items[i].v))return 0;
            if(__builtin_add_overflow(i,k,&i))break;}
        if(so_is_text(x)){r=so_text(PY3_SOBJ_STR,out.p?out.p:"");free(out.p);}return r;}
    if(CMD("range")&&n>=1&&n<=3&&so_is_number(x)&&(n<2||so_is_number(y))&&(n<3||so_is_number(z))){
        long long start=n==1?0:x->num,end=n==1?x->num:y->num,step=n==3?z->num:1;if(!step)return so_err("ValueError","range() arg 3 must not be zero");
        SORef r=so_new(PY3_SOBJ_LIST);SOValue *v=so_get(r);if(!v)return 0;
        for(long long i=start;step>0?i<end:i>end;){SORef item=so_num(PY3_SOBJ_INT,i);if(!item||!so_add(v,0,item))return 0;if(__builtin_add_overflow(i,step,&i))break;}return r;}
    if(CMD("enumerate")&&(n==1||n==2)&&(n==1||so_is_number(y))&&(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE||so_is_text(x))){
        SORef r=so_num(PY3_SOBJ_ENUMERATE,n==2?y->num:0);SOValue *v=so_get(r);return v&&so_add(v,0,a)?r:0;}
    if(CMD("setadd")&&n==2&&x->kind==PY3_SOBJ_SET){if(!so_hashable(y,0))return so_err("TypeError","unhashable set member");return (so_lookup(x,b)||so_add(x,b,b))?so_new(PY3_SOBJ_NONE):0;}
    if(PREFIX("print:")&&n==2&&y->kind==PY3_SOBJ_BOOL){SOValue *t=so_get(so_str(a,0));if(!t)return 0;FILE *f=!strcmp(cmd+6,"stderr")?stderr:stdout;if(fputs(t->text,f)<0||fputc('\n',f)==EOF||(y->num&&fflush(f)))return 0;return so_new(PY3_SOBJ_NONE);}
    if(PREFIX("write:")&&n==1&&so_is_text(x)){FILE *f=!strcmp(cmd+6,"stderr")?stderr:stdout;size_t len=strlen(x->text);return fwrite(x->text,1,len,f)==len?so_num(PY3_SOBJ_INT,(long long)len):0;}
    if(PREFIX("flush:")&&!n)return fflush(!strcmp(cmd+6,"stderr")?stderr:stdout)==0?so_new(PY3_SOBJ_NONE):0;
    if(CMD("strip")&&n==1&&so_is_text(x)){const char *p=x->text,*q=p+strlen(p);while(p<q&&(isspace((unsigned char)*p)||(*p>=28&&*p<=31)))p++;while(q>p&&(isspace((unsigned char)q[-1])||(q[-1]>=28&&q[-1]<=31)))q--;char *s=strndup(p,(size_t)(q-p));if(!s)return 0;SORef r=so_text(PY3_SOBJ_STR,s);free(s);return r;}
    if((CMD("list")||CMD("tuple")||CMD("dict")||CMD("set"))){enum SOKind k=CMD("list")?PY3_SOBJ_LIST:CMD("tuple")?PY3_SOBJ_TUPLE:CMD("dict")?PY3_SOBJ_DICT:PY3_SOBJ_SET;if(k==PY3_SOBJ_DICT&&n%2)return 0;SORef r=so_new(k);SOValue *v=so_get(r);if(!v)return 0;for(size_t i=0;i<n;i++){if(k==PY3_SOBJ_DICT){SORef key=args[i],val=args[++i];if(!so_hashable(so_get(key),0))return so_err("TypeError","unhashable key");if(!so_set(v,key,val))return 0;}else if(k!=PY3_SOBJ_SET||!so_lookup(v,args[i])){if(k==PY3_SOBJ_SET&&!so_hashable(so_get(args[i]),0))return so_err("TypeError","unhashable set member");if(!so_add(v,k==PY3_SOBJ_SET?args[i]:0,args[i]))return 0;}}return r;}
    if(CMD("index")&&n==2)return so_index(x,b);
    if(CMD("itemset")&&n==3){if(x->kind==PY3_SOBJ_DICT){if(!so_hashable(y,0))return so_err("TypeError","unhashable key");return so_set(x,b,c)?so_new(PY3_SOBJ_NONE):0;}if(x->kind==PY3_SOBJ_LIST&&so_is_number(y)){long long i=y->num;if(i<0)i+=(long long)x->count;if(i<0||(size_t)i>=x->count)return so_err("IndexError","index out of range");x->items[i].v=c;return so_new(PY3_SOBJ_NONE);}return so_err("TypeError","unsupported item assignment");}
    if(CMD("append")&&n==2&&x->kind==PY3_SOBJ_LIST)return so_add(x,0,b)?so_new(PY3_SOBJ_NONE):0;
    if(CMD("get")&&(n==2||n==3)&&x->kind==PY3_SOBJ_DICT){if(!so_hashable(y,0))return so_err("TypeError","unhashable key");SORef r=so_lookup(x,b);return r?r:n==3?c:so_new(PY3_SOBJ_NONE);}
    if(CMD("in")&&n==2){if(y->kind==PY3_SOBJ_DICT||y->kind==PY3_SOBJ_SET){if(!so_hashable(x,0))return so_err("TypeError","unhashable key");return BOOL(so_lookup(y,a)!=0);}if(y->kind==PY3_SOBJ_LIST||y->kind==PY3_SOBJ_TUPLE){for(size_t i=0;i<y->count;i++)if(so_eq(a,y->items[i].v))return BOOL(1);return BOOL(0);}if(so_is_text(x)&&so_is_text(y))return BOOL(strstr(y->text,x->text)!=NULL);return so_err("TypeError","not iterable");}
    if((CMD("list_from")||CMD("tuple_from")||CMD("set_from"))&&n==1){
        enum SOKind k=CMD("list_from")?PY3_SOBJ_LIST:CMD("tuple_from")?PY3_SOBJ_TUPLE:PY3_SOBJ_SET;
        if(x->kind!=PY3_SOBJ_LIST&&x->kind!=PY3_SOBJ_TUPLE&&x->kind!=PY3_SOBJ_SET&&x->kind!=PY3_SOBJ_DICT&&x->kind!=PY3_SOBJ_STR)return so_err("TypeError","iterable outside native materialization domain");
        if(k==PY3_SOBJ_TUPLE&&x->kind==k)return a;SORef r=so_new(k);SOValue *v=so_get(r);if(!v)return 0;
        size_t count=x->kind==PY3_SOBJ_STR?strlen(x->text):x->count;
        for(size_t i=0;i<count;i++){SORef value;if(x->kind==PY3_SOBJ_STR){char ch[2]={x->text[i],0};value=so_text(PY3_SOBJ_STR,ch);}else value=x->kind==PY3_SOBJ_DICT?x->items[i].k:x->items[i].v;
            if(!value)return 0;if(k==PY3_SOBJ_SET){if(!so_hashable(so_get(value),0))return so_err("TypeError","unhashable set member");if(so_lookup(v,value))continue;}
            if(!so_add(v,k==PY3_SOBJ_SET?value:0,value))return 0;}return r;}
    if((CMD("dict_pop")&&(n==2||n==3)&&x->kind==PY3_SOBJ_DICT)||(CMD("discard")&&n==2&&x->kind==PY3_SOBJ_SET)){
        if(!so_hashable(y,0))return so_err("TypeError","unhashable key");
        for(size_t i=0;i<x->count;i++)if(so_eq(x->items[i].k,b)){SORef r=x->items[i].v;memmove(x->items+i,x->items+i+1,(x->count-i-1)*sizeof(SOPair));x->count--;x->version++;return CMD("discard")?so_new(PY3_SOBJ_NONE):r;}
        return CMD("discard")?so_new(PY3_SOBJ_NONE):n==3?c:so_err("KeyError","missing key");}
    if(CMD("split")&&n==3&&x->kind==PY3_SOBJ_STR&&y->kind==PY3_SOBJ_STR&&so_is_number(z)){
        if(!*y->text)return so_err("ValueError","empty separator");SORef r=so_new(PY3_SOBJ_LIST);SOValue *v=so_get(r);if(!v)return 0;
        const char *p=x->text,*hit;long long remaining=z->num;size_t sep=strlen(y->text);
        while(remaining&&(hit=strstr(p,y->text))){char *part=strndup(p,(size_t)(hit-p));if(!part)return 0;SORef item=so_text(PY3_SOBJ_STR,part);free(part);if(!item||!so_add(v,0,item))return 0;p=hit+sep;if(remaining>0)remaining--;}
        SORef tail=so_text(PY3_SOBJ_STR,p);return tail&&so_add(v,0,tail)?r:0;}
    if(CMD("items")&&n==1&&x->kind==PY3_SOBJ_DICT)return so_num(PY3_SOBJ_VIEW,a);
    if(CMD("iter")&&n==1){if(x->kind==PY3_SOBJ_QUEUE&&x->queue&&x->queue->deque){SORef r=so_num(PY3_SOBJ_ITER,a);SOValue *v=so_get(r);if(v)v->version=x->version;return r;}if(x->kind==PY3_SOBJ_ENUMERATE||x->kind==PY3_SOBJ_WS_CONNECTION)return a;if(x->kind!=PY3_SOBJ_VIEW&&x->kind!=PY3_SOBJ_LIST&&x->kind!=PY3_SOBJ_TUPLE&&x->kind!=PY3_SOBJ_DICT&&x->kind!=PY3_SOBJ_SET&&x->kind!=PY3_SOBJ_STR)return 0;SORef r=so_num(PY3_SOBJ_ITER,a);SOValue *v=so_get(r);if(v)v->version=x->kind==PY3_SOBJ_VIEW?so_get((SORef)x->num)->version:x->version;return r;}
    if(CMD("unpack_star")&&n==3&&so_is_number(y)&&so_is_number(z)&&y->num>=0&&z->num>=0){
        if(x->kind!=PY3_SOBJ_TUPLE&&x->kind!=PY3_SOBJ_LIST)return so_err("TypeError","cannot unpack object");
        size_t left=(size_t)y->num,right=(size_t)z->num;if(left>x->count||right>x->count-left){char msg[128];snprintf(msg,sizeof(msg),"not enough values to unpack (expected at least %zu, got %zu)",left+right,x->count);return so_err("ValueError",msg);}
        SORef r=so_new(PY3_SOBJ_TUPLE),middle=so_new(PY3_SOBJ_LIST);SOValue *v=so_get(r),*m=so_get(middle);if(!v||!m)return 0;
        for(size_t i=0;i<left;i++)if(!so_add(v,0,x->items[i].v))return 0;
        for(size_t i=left;i<x->count-right;i++)if(!so_add(m,0,x->items[i].v))return 0;
        if(!so_add(v,0,middle))return 0;
        for(size_t i=x->count-right;i<x->count;i++)if(!so_add(v,0,x->items[i].v))return 0;
        return r;}
    if(CMD("unpack")&&n==2&&so_is_number(y)){if(x->kind!=PY3_SOBJ_TUPLE&&x->kind!=PY3_SOBJ_LIST)return so_err("TypeError","cannot unpack object");return x->count==(size_t)y->num?a:so_err("ValueError","wrong number of values to unpack");}
    if(CMD("dictcopy")&&n==1){SORef r=so_new(PY3_SOBJ_DICT);SOValue *v=so_get(r);if(!v)return 0;if(x->kind==PY3_SOBJ_DICT){for(size_t i=0;i<x->count;i++)if(!so_set(v,x->items[i].k,x->items[i].v))return 0;return r;}if(x->kind==PY3_SOBJ_VIEW){SOValue *d=so_get((SORef)x->num);for(size_t i=0;i<d->count;i++)if(!so_set(v,d->items[i].k,d->items[i].v))return 0;return r;}if(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE){for(size_t i=0;i<x->count;i++){SOValue *p=so_get(x->items[i].v);if(!p||(p->kind!=PY3_SOBJ_LIST&&p->kind!=PY3_SOBJ_TUPLE)||p->count!=2)return so_err("ValueError","invalid dict pair");if(!so_is_text(so_get(p->items[0].v))||!so_set(v,p->items[0].v,p->items[1].v))return 0;}return r;}return so_err("TypeError","dict input not iterable");}
    if(CMD("merge")&&n==2&&x->kind==PY3_SOBJ_DICT&&y->kind==PY3_SOBJ_DICT){for(size_t i=0;i<y->count;i++)if(!so_set(x,y->items[i].k,y->items[i].v))return 0;return a;}
    if(CMD("sorted")&&n==1&&(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE||x->kind==PY3_SOBJ_VIEW)){SORef r=so_new(PY3_SOBJ_LIST);SOValue *v=so_get(r);if(!v)return 0;if(x->kind==PY3_SOBJ_VIEW){SOValue *d=so_get((SORef)x->num);for(size_t i=0;i<d->count;i++){SORef t=so_new(PY3_SOBJ_TUPLE);SOValue *tv=so_get(t);if(!tv||!so_add(tv,0,d->items[i].k)||!so_add(tv,0,d->items[i].v)||!so_add(v,0,t))return 0;}}else for(size_t i=0;i<x->count;i++)if(!so_add(v,0,x->items[i].v))return 0;for(size_t i=1;i<v->count;i++){SOPair p=v->items[i];size_t j=i;SOValue *pv=so_get(p.v);if(pv->kind!=PY3_SOBJ_TUPLE||!pv->count||!so_is_text(so_get(pv->items[0].v)))return 0;while(j){SOValue *prior=so_get(v->items[j-1].v);if(prior->kind!=PY3_SOBJ_TUPLE||!prior->count||!so_is_text(so_get(prior->items[0].v)))return 0;if(strcmp(so_get(prior->items[0].v)->text,so_get(pv->items[0].v)->text)<=0)break;v->items[j]=v->items[j-1];j--;}v->items[j]=p;}return r;}
    if(CMD("path")&&n==1)return so_path_from(a);
    if(CMD("join")&&n==2)return so_path_op(26,a,b);
    if(CMD("with_name")&&n==2)return so_path_op(28,a,b);
    if(CMD("read_text")&&n==2&&x->kind==PY3_SOBJ_PATH&&so_is_text(y)){char *s=NULL;size_t k=0;int missing=0;if(!py3_path_read_impl(x->text,y->text,strlen(y->text),&s,&k,&missing))return missing?so_err("FileNotFoundError","file not found"):0;SORef r=so_text(PY3_SOBJ_STR,s);free(s);return r;}
    if(CMD("write_text")&&n==3&&x->kind==PY3_SOBJ_PATH&&so_is_text(y)&&so_is_text(z)&&!strcmp(z->text,"utf-8")){char *s=NULL;size_t k=0;if(!py3_path_write(x->text,y->text,strlen(y->text),&s,&k))return 0;free(s);return so_num(PY3_SOBJ_INT,(long long)strlen(y->text));}
    if(CMD("is_file")&&n==1&&x->kind==PY3_SOBJ_PATH){struct stat st;if(!stat(x->text,&st))return BOOL(S_ISREG(st.st_mode));if(errno==ENOENT||errno==ENOTDIR||errno==ELOOP||errno==EBADF)return BOOL(0);return 0;}
    if(CMD("mkdir")&&n==3&&x->kind==PY3_SOBJ_PATH&&y->kind==PY3_SOBJ_BOOL&&z->kind==PY3_SOBJ_BOOL)return so_mkdir(x->text,(int)y->num,(int)z->num);
    if(CMD("replace")&&n==2&&x->kind==PY3_SOBJ_PATH&&y->kind==PY3_SOBJ_PATH){if(rename(x->text,y->text))return so_err(errno==ENOENT?"FileNotFoundError":"OSError","rename failed");return b;}
    if(CMD("jsonloads")&&n==1&&so_is_text(x))return so_json_load(x->text);
    if(CMD("jsondumps")&&n==4&&so_is_number(y)&&y->num>=0&&y->num<=8&&z->kind==PY3_SOBJ_BOOL&&so_get(args[3])->kind==PY3_SOBJ_BOOL){SOBuf buf={0};SORef r=so_json_emit(&buf,a,0,(unsigned)y->num,(int)z->num,(int)so_get(args[3])->num)?so_text(PY3_SOBJ_STR,buf.p):0;free(buf.p);return r;}
    if(CMD("findall")&&n==2&&so_is_text(x)&&so_is_text(y)){regex_t re;if(regcomp(&re,x->text,REG_EXTENDED))return 0;SORef r=so_new(PY3_SOBJ_LIST);SOValue *v=so_get(r);const char *p=y->text;int good=v!=NULL;while(good&&*p){regmatch_t m;int rc=regexec(&re,p,1,&m,0);if(rc==REG_NOMATCH)break;if(rc||m.rm_so<0||m.rm_eo<=m.rm_so){good=0;break;}char *t=strndup(p+m.rm_so,(size_t)(m.rm_eo-m.rm_so));SORef item=t?so_text(PY3_SOBJ_STR,t):0;free(t);if(!item||!so_add(v,0,item)){good=0;break;}p+=m.rm_eo;}regfree(&re);return good?r:0;}
    if(CMD("fullmatch")&&n==2&&so_is_text(x)&&so_is_text(y)){regex_t re;int code=regcomp(&re,x->text,REG_EXTENDED);if(code)return 0;regmatch_t m;code=regexec(&re,y->text,1,&m,0);int ok=code==0&&m.rm_so==0&&(size_t)m.rm_eo==strlen(y->text);regfree(&re);if(code&&code!=REG_NOMATCH)return 0;return ok?BOOL(1):so_new(PY3_SOBJ_NONE);}
    if((CMD("lock")||CMD("rlock"))&&!n){SORef r=so_lock_new();SOValue *v=so_get(r);if(v)v->recursive_lock=CMD("rlock");return r;}
    #undef CMD
    #undef PREFIX
    #undef BOOL
    return 0;
}
static inline int py3_service_objects(const char *cmd,size_t n,const char *payload,size_t m,char **out,size_t *len){
    *out=NULL;*len=0;if(!py3_ascii(cmd,n)||!py3_ascii(payload,m)||n>1024)return 0;
    if(pthread_mutex_lock(&so_guard))return 0;int ok=0;SORef r=0;char *copy=NULL;
    if(!strcmp(cmd,"text")){r=so_text(PY3_SOBJ_STR,payload);goto result;}
    if(!strcmp(cmd,"integer")){r=so_exact_int(payload);goto result;}
    if(!strcmp(cmd,"float_bits")||!strcmp(cmd,"complex_bits")){
        int is_complex=!strcmp(cmd,"complex_bits");if(m!=(size_t)(is_complex?32:16)||sizeof(double)!=8)goto done;
        uint64_t bits[2]={0,0};for(size_t i=0;i<m;i++){int h=so_hex(payload[i]);if(h<0)goto done;bits[i/16]=(bits[i/16]<<4)|(unsigned)h;}
        double real,imag;memcpy(&real,bits,sizeof(real));memcpy(&imag,bits+1,sizeof(imag));r=so_real_new(is_complex?PY3_SOBJ_COMPLEX:PY3_SOBJ_FLOAT,real,imag);goto result;}

    if(!strcmp(cmd,"bytes")){if(m%2)goto done;unsigned char *p=malloc(m/2+1);if(!p)goto done;int valid=1;for(size_t i=0;i<m/2;i++){int a=so_hex(payload[i*2]),b=so_hex(payload[i*2+1]);if(a<0||b<0){valid=0;break;}p[i]=(unsigned char)(a*16+b);}if(valid)r=so_bytes_new(p,m/2);free(p);goto result;}
    /* Module metadata is resolved in the deployed runtime, not from a
     * Windows build-host or temporary staging path. */
    if(!strcmp(cmd,"module_file")){if(!*payload||*payload=='/'||strstr(payload,".."))goto done;const char *root=getenv("PY3_SERVICE_SOURCE_ROOT");char *cwd=NULL;if(!root){cwd=getcwd(NULL,0);root=cwd;}char *joined=NULL;size_t k=0;if(root&&*root=='/'&&py3_ascii(root,strlen(root))&&py3_path_join(root,strlen(root),payload,m,&joined,&k)){r=so_text(PY3_SOBJ_STR,joined);free(joined);}free(cwd);goto result;}
    copy=strdup(payload);if(!copy)goto done;SORef args[SO_MAX_SLOTS];size_t count;if(!so_parse_refs(copy,args,&count))goto done;
    if(!strcmp(cmd,"scalar_kind")&&count==1){SOValue *v=so_get(args[0]);const char *kind=v->kind==PY3_SOBJ_NONE?"n":v->kind==PY3_SOBJ_BOOL?"b":so_integer(v)?"i":so_is_text(v)?"s":NULL;if(kind)ok=py3_copy(kind,1,out,len);goto done;}
    if(!strcmp(cmd,"scalar_text")&&count==1){SOValue *v=so_get(args[0]);if(so_is_text(v))ok=py3_copy(v->text,strlen(v->text),out,len);goto done;}
    if(!strcmp(cmd,"inttext")&&count==1){SOValue *v=so_get(args[0]);if(so_integer(v)){char buf[32];const char *t=v->kind==PY3_SOBJ_BIGINT?v->text:buf;if(v->kind!=PY3_SOBJ_BIGINT)snprintf(buf,sizeof(buf),"%lld",v->num);ok=py3_copy(t,strlen(t),out,len);}goto done;}
    if(!strcmp(cmd,"next")&&count==1){SOValue *it=so_get(args[0]);if(it->kind==PY3_SOBJ_ENUMERATE){SOValue *v=so_get(it->items[0].v);size_t size=so_is_text(v)?strlen(v->text):v->count;size_t index=it->cursor;if(it->exhausted||index>=size){it->exhausted=1;ok=py3_copy("n",1,out,len);goto done;}
        long long counter;if(index>LLONG_MAX||__builtin_add_overflow(it->num,(long long)index,&counter))goto done;SORef item;if(so_is_text(v)){char t[2]={v->text[index],0};item=so_text(PY3_SOBJ_STR,t);}else item=v->items[index].v;
        r=so_new(PY3_SOBJ_TUPLE);SOValue *t=so_get(r);SORef number=so_num(PY3_SOBJ_INT,counter);if(!t||!number||!item||!so_add(t,0,number)||!so_add(t,0,item))r=0;else it->cursor++;goto result;}
        if(it->kind!=PY3_SOBJ_ITER)goto done;SOValue *v=so_get((SORef)it->num);int view=v->kind==PY3_SOBJ_VIEW;if(view)v=so_get((SORef)v->num);
        if(v->kind==PY3_SOBJ_QUEUE&&v->queue&&v->queue->deque){Py3Queue *q=v->queue;if(it->version!=v->version){r=so_err("RuntimeError","deque mutated during iteration");goto result;}pthread_mutex_lock(&q->lock);if(it->exhausted||it->cursor>=q->count){it->exhausted=1;pthread_mutex_unlock(&q->lock);ok=py3_copy("n",1,out,len);goto done;}PQItem *item=&q->items[(q->head+it->cursor++)%q->cap];int good=so_ref(item->data,&r);pthread_mutex_unlock(&q->lock);if(!good)r=0;goto result;}
        if(!it->exhausted&&(v->kind==PY3_SOBJ_DICT||v->kind==PY3_SOBJ_SET)&&it->version!=v->version){r=so_err("RuntimeError","dictionary changed during iteration");goto result;}
        size_t size=v->kind==PY3_SOBJ_STR?strlen(v->text):v->count;if(it->exhausted||it->cursor>=size){it->exhausted=1;ok=py3_copy("n",1,out,len);goto done;}size_t i=it->cursor++;
        if(view){r=so_new(PY3_SOBJ_TUPLE);SOValue *t=so_get(r);if(!t||!so_add(t,0,v->items[i].k)||!so_add(t,0,v->items[i].v))r=0;}
        else if(v->kind==PY3_SOBJ_DICT)r=v->items[i].k;else if(v->kind==PY3_SOBJ_STR){char b[2]={v->text[i],0};r=so_text(PY3_SOBJ_STR,b);}else r=v->items[i].v;goto result;}
    if(!strcmp(cmd,"probe")&&count==1){SOBuf buf={0};SOValue *v=so_get(args[0]);int good=v->kind==PY3_SOBJ_ERROR?so_bs(&buf,"ERR:")&&so_bs(&buf,v->tag)&&so_bc(&buf,':')&&so_bs(&buf,v->text):so_bs(&buf,"OK:")&&so_probe(&buf,args[0],0);if(good)ok=py3_copy(buf.p,buf.n,out,len);free(buf.p);goto done;}
    if(!strcmp(cmd,"flag")&&count==1){SOValue *v=so_get(args[0]);if(v->kind==PY3_SOBJ_BOOL)ok=py3_copy(v->num?"1":"0",1,out,len);goto done;}
    /* Scheduler-facing join poll. A pending result is a protocol marker, not
     * a Python value; the Bend continuation yields via its channel scheduler.
     * Never wait on a pthread condition from a Bend scheduler effect. */
    if(!strcmp(cmd,"queue_deadline")&&count==1){SOValue *v=so_get(args[0]);struct timespec now;
        if(v->kind!=PY3_SOBJ_INT||v->num<0||v->num>86400000||clock_gettime(CLOCK_MONOTONIC,&now))goto done;
        r=so_num(PY3_SOBJ_INT,(long long)now.tv_sec*1000+now.tv_nsec/1000000+v->num);goto result;}
    if(!strcmp(cmd,"queue_get_poll")&&count==2){SOValue *v=so_get(args[0]),*deadline=so_get(args[1]);
        if(v->kind!=PY3_SOBJ_QUEUE||!v->queue||v->queue->deque||deadline->kind!=PY3_SOBJ_INT)goto done;
        char *item=NULL;size_t size=0;PQStatus status=pq_get(v->queue,0,0,&item,&size);
        if(status==PQ_OK){if(!item||!so_ref(item,&r))r=0;free(item);goto result;}
        free(item);if(status!=PQ_EMPTY)goto done;
        struct timespec now;if(clock_gettime(CLOCK_MONOTONIC,&now))goto done;
        if((long long)now.tv_sec*1000+now.tv_nsec/1000000>=deadline->num){r=so_err("Empty","");goto result;}
        ok=py3_copy("n",1,out,len);goto done;}
    if(!strcmp(cmd,"duration_deadline")&&count==1){SOValue *v=so_get(args[0]);double sec,im;if(!so_real_parts(v,&sec,&im)||im||!isfinite(sec)||sec<0||sec>86400){r=so_err("ValueError","invalid duration");goto result;}r=so_num(PY3_SOBJ_INT,so_ws_clock()+(long long)ceil(sec*1000));goto result;}
    if(!strcmp(cmd,"sleep_poll")&&count==1){SOValue *d=so_get(args[0]);if(!so_is_number(d))goto done;if(so_ws_clock()<d->num){ok=py3_copy("n",1,out,len);goto done;}r=so_new(PY3_SOBJ_NONE);goto result;}
    if(!strcmp(cmd,"timer_poll")&&count==1){SOValue *t=so_get(args[0]);if(t->kind!=PY3_SOBJ_THREAD||t->held!=1)goto done;if(t->timer&&!t->timer_cancelled&&so_ws_clock()<t->timer_due){ok=py3_copy("n",1,out,len);goto done;}int fire=!t->timer||!t->timer_cancelled;t->timer_fired=fire;r=so_num(PY3_SOBJ_BOOL,fire);goto result;}
    if(!strcmp(cmd,"thread_join_until")&&count==2){SOValue *t=so_get(args[0]),*d=so_get(args[1]);if(t->kind!=PY3_SOBJ_THREAD||!so_is_number(d)){r=so_err("TypeError","expected thread and deadline");goto result;}if(!t->held){r=so_err("RuntimeError","cannot join thread before it is started");goto result;}if(t->held==1&&so_ws_clock()<d->num){ok=py3_copy("n",1,out,len);goto done;}r=so_new(PY3_SOBJ_NONE);goto result;}
    if((!strcmp(cmd,"lock_poll")||!strcmp(cmd,"task_lock_release"))&&count==2){SOValue *v=so_get(args[0]);SORef owner=so_module_context(so_get(args[1]));if(!v||v->kind!=PY3_SOBJ_LOCK||!owner){r=so_err("TypeError","expected lock and task frame");goto result;}
        int acquire=!strcmp(cmd,"lock_poll");pthread_mutex_lock(&v->lock);
        if(acquire){if(v->held&&(!v->recursive_lock||v->task_owner!=owner)){pthread_mutex_unlock(&v->lock);ok=py3_copy("n",1,out,len);goto done;}if(v->held==INT_MAX){pthread_mutex_unlock(&v->lock);goto done;}v->held++;v->task_owner=owner;}
        else{if(!v->held||(v->recursive_lock&&v->task_owner!=owner)){pthread_mutex_unlock(&v->lock);r=so_err("RuntimeError","release unowned lock");goto result;}if(!--v->held){v->task_owner=0;pthread_cond_signal(&v->cond);}}
        pthread_mutex_unlock(&v->lock);r=so_new(PY3_SOBJ_NONE);goto result;}
    if(!strcmp(cmd,"join_poll")&&count==1){SOValue *v=so_get(args[0]);int pending=0;
        if(v->kind==PY3_SOBJ_THREAD){pthread_mutex_lock(&v->lock);int state=v->held,failed=v->num;pthread_mutex_unlock(&v->lock);
            if(!state){r=so_err("RuntimeError","cannot join thread before it is started");goto result;}
            if(state==1)pending=1;else if(failed)goto done;
        }else if(v->kind==PY3_SOBJ_QUEUE&&v->queue&&!v->queue->deque){Py3Queue *q=v->queue;pthread_mutex_lock(&q->lock);pending=q->unfinished!=0;pthread_mutex_unlock(&q->lock);}
        else {r=so_err("TypeError","expected thread or queue");goto result;}
        if(pending){ok=py3_copy("n",1,out,len);goto done;}
        r=so_new(PY3_SOBJ_NONE);goto result;}
    if(!strcmp(cmd,"join_any")&&count==1&&so_get(args[0])->kind==PY3_SOBJ_THREAD){SOValue *v=so_get(args[0]);
        so_pending_waits++;pthread_mutex_unlock(&so_guard);pthread_mutex_lock(&v->lock);int started=v->held;while(v->held==1)pthread_cond_wait(&v->cond,&v->lock);int failed=v->num;pthread_mutex_unlock(&v->lock);
        if(pthread_mutex_lock(&so_guard)){free(copy);return 0;}so_pending_waits--;if(!started)r=so_err("RuntimeError","cannot join thread before it is started");else if(!failed)r=so_new(PY3_SOBJ_NONE);goto result;}
    if((!strcmp(cmd,"acquire")||!strcmp(cmd,"release"))&&count==1){SOValue *v=so_get(args[0]);if(v->kind!=PY3_SOBJ_LOCK||v->recursive_lock){r=so_err("TypeError","expected plain lock");goto result;}int acquire=!strcmp(cmd,"acquire");so_pending_waits++;pthread_mutex_unlock(&so_guard);int got=acquire?so_lock_acquire(v):so_lock_release(v);if(pthread_mutex_lock(&so_guard)) {free(copy);return 0;}so_pending_waits--;if(got==1)r=so_new(PY3_SOBJ_NONE);else if(!acquire&&!got)r=so_err("RuntimeError","release unlocked lock");goto result;}
    if((!strcmp(cmd,"queue_get")||!strcmp(cmd,"queue_put")||!strcmp(cmd,"queue_join")||!strcmp(cmd,"join_any"))&&count){
        SOValue *v=so_get(args[0]);if(v->kind!=PY3_SOBJ_QUEUE||!v->queue||v->queue->deque)goto done;
        int put=!strcmp(cmd,"queue_put"),join=!strcmp(cmd,"queue_join")||!strcmp(cmd,"join_any");Py3Queue *q=v->queue;int64_t ms=-1;
        if(count!=(join?1:put?4:3))goto done;
        if(!join){SOValue *block=so_get(args[put?2:1]),*timeout=so_get(args[put?3:2]);if(block->kind!=PY3_SOBJ_BOOL)goto done;if(!block->num)ms=0;else if(timeout->kind!=PY3_SOBJ_NONE){if(!so_is_number(timeout))goto done;if(timeout->num<0){r=so_err("ValueError","'timeout' must be a non-negative number");goto result;}ms=timeout->num;}}
        char ref[32];int z=put?snprintf(ref,sizeof(ref),"v%u",args[1]):0;char *out=NULL;size_t size=0;
        so_pending_waits++;pthread_mutex_unlock(&so_guard);PQStatus status=join?pq_join(q):put?pq_put_wait(q,ref,(size_t)z,0,ms):pq_get(q,0,ms,&out,&size);
        if(pthread_mutex_lock(&so_guard)){free(out);free(copy);return 0;}
        so_pending_waits--;if(status==PQ_OK){if(put||join)r=so_new(PY3_SOBJ_NONE);else if(!out||!so_ref(out,&r))r=0;}else if(status==PQ_EMPTY)r=so_err("Empty","");else if(status==PQ_FULL)r=so_err("Full","");free(out);goto result;
    }
    if((!strcmp(cmd,"getattr_default")||!strcmp(cmd,"getattr_close_field"))&&count==3){SOValue *name=so_get(args[1]);if(!so_is_text(name)||strlen(name->text)>200)goto done;
        if(!strcmp(cmd,"getattr_close_field")&&strcmp(name->text,"close_rcvd")&&strcmp(name->text,"close_sent")){r=so_err("TypeError","dynamic field outside reviewed protocol domain");goto result;}
        char attr[206];snprintf(attr,sizeof attr,"attr:%s",name->text);int handled=0,pending=0;
        r=so_ws_dispatch(attr,args,1,&handled,&pending);if(pending)goto done;if(!handled)r=so_primitive(attr,args,1);
        SOValue *v=so_get(r);if(v&&v->kind==PY3_SOBJ_ERROR&&!strcmp(v->tag,"AttributeError"))r=args[2];goto result;}
    /* Entry-listener safepoint: no active callback, pump, timer, or native
     * wait is allowed. Collection happens before accept creates a handle,
     * never between handing a connection to Bend and registering its task.
     * The emitter admits this command only at a proven entry-frame boundary. */
    if(!strcmp(cmd,"ws_accept_rooted_poll")&&count==2){
        SOValue *server=so_get(args[0]),*frame=so_get(args[1]);
        if(!server||server->kind!=PY3_SOBJ_WS_SERVER||!frame||frame->kind!=PY3_SOBJ_FRAME)goto done;
        if(!so_pending_waits&&!so_active_tasks&&(so_live_objects>=8192||so_bytes>=12u*1024u*1024u)){
            size_t before_objects=so_live_objects,before_bytes=so_bytes;
            if(!so_collect_roots_quiescent(args,2))goto done;
            const char *trace=getenv("PY3_SERVICE_GC_TRACE");
            if(trace&&!strcmp(trace,"1"))fprintf(stderr,"SEH_IDLE_GC %zu %zu %zu %zu\n",before_objects,so_live_objects,before_bytes,so_bytes);
        }
        int handled=0,pending=0;r=so_ws_dispatch("ws_accept_poll",args,1,&handled,&pending);
        if(pending){ok=py3_copy("n",1,out,len);goto done;}goto result;
    }
    {int handled=0,pending=0;r=so_ws_dispatch(cmd,args,count,&handled,&pending);if(pending){ok=py3_copy("n",1,out,len);goto done;}if(handled)goto result;}
    {int handled=0,pending=0;r=so_fdb_dispatch(cmd,args,count,&handled,&pending);if(pending){ok=py3_copy("n",1,out,len);goto done;}if(handled)goto result;}
    r=so_primitive(cmd,args,count);
result:if(r)ok=so_out(r,out,len);
done:free(copy);pthread_mutex_unlock(&so_guard);return ok;
}
#endif
