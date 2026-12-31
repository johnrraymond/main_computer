/* Shared native object store for generated Bend service programs.
 * Objects are addressed by opaque, monotonically assigned handles. Native
 * primitives implement object/protocol operations, NEVER application control
 * flow. Frames, globals and mutable objects are in the same store. A process
 * owns the bounded store. The instrumented service entry supports a
 * cooperative collector; all other entries retain quiescent-only collection.
 * The arena mutex protects primitive operations. User locks are distinct,
 * and are acquired outside the arena mutex so a waiter cannot stop other IO.
 */
#ifndef PY3_SERVICE_OBJECTS_H
#define PY3_SERVICE_OBJECTS_H
#include <pthread.h>
#include <limits.h>
#include <ctype.h>
#include <regex.h>
#include <glob.h>
#include <dirent.h>
#include <locale.h>
#include <fenv.h>
#include <fcntl.h>
#include <float.h>
#include <stdint.h>
#include <math.h>
#include <sys/utsname.h>
#define PY3_NATIVE_CRYPTO_EMBEDDED
#include "native_crypto.c"
#undef PY3_NATIVE_CRYPTO_EMBEDDED
#define SO_MAX_OBJECTS 65536u
/* Three secp256k1 field factors require up to 232 decimal digits. */
#define SO_MAX_INT_DIGITS 256u
#define SO_MAX_SLOTS 4096u
#define SO_MAX_TEXT (4u*1024u*1024u+16384u) /* SEH JSON/base64 envelope plus diagnostic encoding */
#define SO_MAX_HEAP_BYTES (64u*1024u*1024u)
typedef unsigned SORef;
enum SOKind { PY3_SOBJ_NONE, PY3_SOBJ_BOOL, PY3_SOBJ_INT, PY3_SOBJ_STR, PY3_SOBJ_PATH, PY3_SOBJ_LIST, PY3_SOBJ_TUPLE, PY3_SOBJ_DICT, PY3_SOBJ_SET, PY3_SOBJ_FRAME, PY3_SOBJ_OBJECT, PY3_SOBJ_LOCK, PY3_SOBJ_VIEW, PY3_SOBJ_ITER, PY3_SOBJ_EXC, PY3_SOBJ_ERROR, PY3_SOBJ_PARSER, PY3_SOBJ_QUEUE, PY3_SOBJ_BIGINT, PY3_SOBJ_ENUMERATE, PY3_SOBJ_BYTES, PY3_SOBJ_KEY, PY3_SOBJ_EVENT, PY3_SOBJ_THREAD, PY3_SOBJ_FILE, PY3_SOBJ_FLOAT, PY3_SOBJ_COMPLEX, PY3_SOBJ_CALLBACK, PY3_SOBJ_DATETIME, PY3_SOBJ_TIMEZONE, PY3_SOBJ_DURATION, PY3_SOBJ_WS_SERVER, PY3_SOBJ_WS_CONNECTION, PY3_SOBJ_WS_RESPONSE, PY3_SOBJ_FDB_DATABASE, PY3_SOBJ_FDB_TRANSACTION, PY3_SOBJ_FDB_FUTURE, PY3_SOBJ_WS_SEND, PY3_SOBJ_LAB_ID_PATTERN, PY3_SOBJ_FDB_MODULE, PY3_SOBJ_FDB_TUPLE_MODULE, PY3_SOBJ_TASK_LOCAL, PY3_SOBJ_FDB_METHOD, PY3_SOBJ_ENV, PY3_SOBJ_RANDOM, PY3_SOBJ_DECIMAL, PY3_SOBJ_GENERATOR, PY3_SOBJ_MODULE, PY3_SOBJ_CONDITION, PY3_SOBJ_SYNC_WAIT, PY3_SOBJ_REGEX, PY3_SOBJ_MATCH, PY3_SOBJ_BYTEARRAY, PY3_SOBJ_WTEXT, PY3_SOBJ_SQL_CONNECTION, PY3_SOBJ_SQL_CURSOR, PY3_SOBJ_SQL_ROW, PY3_SOBJ_SQL_ROW_FACTORY, PY3_SOBJ_UUID, PY3_SOBJ_STAT, PY3_SOBJ_TLS_CONTEXT, PY3_SOBJ_AESGCM, PY3_SOBJ_X509_NAME_ATTR, PY3_SOBJ_X509_NAME, PY3_SOBJ_X509_BASIC, PY3_SOBJ_X509_BUILDER, PY3_SOBJ_X509_CERT, PY3_SOBJ_CONTEXT_VAR, PY3_SOBJ_CONTEXT, PY3_SOBJ_CONTEXT_TOKEN, PY3_SOBJ_CONTEXT_ENTRY, PY3_SOBJ_WEAKREF, PY3_SOBJ_WEAK_VALUES, PY3_SOBJ_TCP_SOCKET, PY3_SOBJ_BOUNDED_SEMAPHORE, PY3_SOBJ_DATACLASS_FIELD, PY3_SOBJ_DATACLASS_MISSING, PY3_SOBJ_MAPPING_PROXY, PY3_SOBJ_TYPE_REF, PY3_SOBJ_ENUM_MEMBER, PY3_SOBJ_ANNOTATION, PY3_SOBJ_TYPEVAR, PY3_SOBJ_ELLIPSIS, PY3_SOBJ_FROZENSET, PY3_SOBJ_PURE_POSIX_PATH, PY3_SOBJ_PROCESS_IDENTITY, PY3_SOBJ_SHA256_STATE };
typedef struct { SORef k,v; } SOPair;
typedef struct { enum SOKind kind; long long num; double real, imag; char *text; char *tag; SOPair *items; size_t count,cap,version,cursor,binary_capacity; int exhausted; pthread_mutex_t lock; pthread_cond_t cond; int held; Py3Queue *queue; void *key; void *hash_ctx; FILE *file; int file_binary,file_ascii,file_descriptor_name; SORef identity; int mark; int sync_ready; int frozen_record,record_pending; int exception_record,slotted_record,enum_type; SORef exception_args,exception_message,exception_payload,exception_cause,exception_trace; unsigned exception_trace_frame; int exception_trace_truncated; SORef mapping_slots,ordinary_slots,dict_base,post_init_owner; int mapping_declared_hash,defaultdict_factory; void *transport; void *fdb_handle; void *tls_ctx; int tls_min; int tls_roots,tls_verify,tls_hostname; void *http_easy; int http_explicit,http_pin_mode,http_peer_observed; unsigned fdb_options, fdb_iteration; SORef task_owner, thread_descriptor, thread_name_ref; unsigned thread_ident; int thread_daemon,task_context,recursive_lock,timer,timer_cancelled,timer_fired; long long timer_ms,timer_due; } SOValue;
static SOValue *so_values[SO_MAX_OBJECTS];
static SORef so_next=1;
static size_t so_bytes=0,so_live_objects=0;
static size_t so_pending_waits=0,so_active_tasks=0,so_active_pumps=0;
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
/* Extended text stores validated UTF-8 with an explicit byte length. Legacy
 * ASCII-only primitives must not accept it through so_is_text. */
static inline int so_text_value(SOValue *v){return v&&(v->kind==PY3_SOBJ_STR||v->kind==PY3_SOBJ_WTEXT);}
static inline size_t so_text_size(SOValue *v){return v->kind==PY3_SOBJ_WTEXT?(size_t)v->num:strlen(v->text);}
static inline size_t so_message_size(SOValue *v){return v->binary_capacity?v->binary_capacity-1:strlen(v->text);}
static inline size_t so_codepoints(const char *p,size_t n){size_t k=0;for(size_t i=0;i<n;i++)if(((unsigned char)p[i]&0xc0)!=0x80)k++;return k;}
static inline SORef so_text_span(const char *p,size_t n){
    int extended=0;for(size_t i=0;i<n;i++)if(!p[i]||(unsigned char)p[i]>127){extended=1;break;}
    SORef r=so_bytes_new(p,n);SOValue *v=so_get(r);if(v){v->kind=extended?PY3_SOBJ_WTEXT:PY3_SOBJ_STR;if(!extended)v->num=0;}return r;
}
static inline SORef so_message_new(enum SOKind kind,const char *p,size_t n){SORef r=so_bytes_new(p,n);SOValue *v=so_get(r);if(v){v->kind=kind;v->num=0;v->binary_capacity=n+1;}return r;}
static inline int so_binary(SOValue *v){return v&&(v->kind==PY3_SOBJ_BYTES||v->kind==PY3_SOBJ_BYTEARRAY);}
static inline SORef so_key_new(void *key,int private_key){if(!key)return 0;SORef r=so_new(PY3_SOBJ_KEY);SOValue *v=so_get(r);if(!v){py3_p256_free(key);return 0;}v->key=key;v->num=private_key;return r;}
static inline SORef so_err(const char *kind,const char *msg){
    SORef id=so_text(PY3_SOBJ_ERROR,msg);if(!id)return 0;
    SOValue *v=so_get(id);size_t n=strlen(kind)+1;if(so_bytes+n>SO_MAX_HEAP_BYTES)return 0;
    v->tag=strdup(kind);if(!v->tag)return 0;so_bytes+=n;return id;
}
static inline SORef so_err_text(const char *kind,SOValue *msg){
    if(!so_text_value(msg))return 0;if(msg->kind==PY3_SOBJ_STR)return so_err(kind,msg->text);
    SORef r=so_message_new(PY3_SOBJ_ERROR,msg->text,so_text_size(msg));SOValue *v=so_get(r);if(!v)return 0;
    size_t n=strlen(kind)+1;if(so_bytes+n>SO_MAX_HEAP_BYTES)return 0;v->tag=strdup(kind);if(!v->tag)return 0;so_bytes+=n;return r;
}
/* Keccak-f[1600] with Ethereum's original Keccak domain byte 0x01.
 * Not SHA3-256 (which uses 0x06). No key material. */
static inline uint64_t so_rol64(uint64_t v,unsigned n){return n?(v<<n)|(v>>(64-n)):v;}
static inline void so_keccak_permute(uint64_t a[25]){
    static const uint64_t rc[24]={0x0000000000000001ULL,0x0000000000008082ULL,0x800000000000808aULL,0x8000000080008000ULL,0x000000000000808bULL,0x0000000080000001ULL,0x8000000080008081ULL,0x8000000000008009ULL,0x000000000000008aULL,0x0000000000000088ULL,0x0000000080008009ULL,0x000000008000000aULL,0x000000008000808bULL,0x800000000000008bULL,0x8000000000008089ULL,0x8000000000008003ULL,0x8000000000008002ULL,0x8000000000000080ULL,0x000000000000800aULL,0x800000008000000aULL,0x8000000080008081ULL,0x8000000000008080ULL,0x0000000080000001ULL,0x8000000080008008ULL};
    static const unsigned rot[25]={0,1,62,28,27,36,44,6,55,20,3,10,43,25,39,41,45,15,21,8,18,2,61,56,14};
    for(unsigned round=0;round<24;round++){
        uint64_t c[5],d[5],b[25];
        for(unsigned x=0;x<5;x++)c[x]=a[x]^a[x+5]^a[x+10]^a[x+15]^a[x+20];
        for(unsigned x=0;x<5;x++)d[x]=c[(x+4)%5]^so_rol64(c[(x+1)%5],1);
        for(unsigned y=0;y<5;y++)for(unsigned x=0;x<5;x++){a[x+5*y]^=d[x];b[y+5*((2*x+3*y)%5)]=so_rol64(a[x+5*y],rot[x+5*y]);}
        for(unsigned y=0;y<5;y++)for(unsigned x=0;x<5;x++)a[x+5*y]=b[x+5*y]^((~b[(x+1)%5+5*y])&b[(x+2)%5+5*y]);
        a[0]^=rc[round];
    }
}
static inline void so_keccak256(const unsigned char *p,size_t n,unsigned char out[32]){
    uint64_t a[25]={0};size_t k=0;
    while(n--){a[k/8]^=(uint64_t)*p++<<(8*(k%8));if(++k==136){so_keccak_permute(a);k=0;}}
    a[k/8]^=UINT64_C(1)<<(8*(k%8));a[16]^=UINT64_C(0x80)<<56;so_keccak_permute(a);
    for(size_t i=0;i<32;i++)out[i]=(unsigned char)(a[i/8]>>(8*(i%8)));
}
static inline SORef so_exact_int(const char *s){
    const char *p=s;int neg=*p=='-';if(*p=='-'||*p=='+')p++;
    if(!*p)return 0;for(const char *q=p;*q;q++)if(*q<'0'||*q>'9')return 0;
    while(*p=='0'&&p[1])p++;
    size_t digits=strlen(p);if(digits>SO_MAX_INT_DIGITS)return 0;
    char buf[SO_MAX_INT_DIGITS+2];snprintf(buf,sizeof(buf),"%s%s",neg&&strcmp(p,"0")?"-":"",p);
    errno=0;char *end;long long v=strtoll(buf,&end,10);
    if(!errno&&!*end)return so_num(PY3_SOBJ_INT,v);
    if(errno!=ERANGE)return 0;return so_text(PY3_SOBJ_BIGINT,buf);
}
static inline int so_integer(SOValue *v){return v&&(v->kind==PY3_SOBJ_INT||v->kind==PY3_SOBJ_BOOL||v->kind==PY3_SOBJ_BIGINT);}
/* The real SEH stream counter uses format(value, "016x"). Convert the
 * exact decimal integer to hex without narrowing through signed 64 bits. */
static inline SORef so_format_hex(SOValue *v,size_t width,int prefix){
    if(!so_integer(v))return 0;
    char small[32];const char *p=v->kind==PY3_SOBJ_BIGINT?v->text:small;
    if(v->kind!=PY3_SOBJ_BIGINT)snprintf(small,sizeof(small),"%lld",v->num);
    int neg=*p=='-';if(neg)p++;
    size_t n=strlen(p),first=0,k=0;unsigned char digits[SO_MAX_INT_DIGITS];char rev[SO_MAX_INT_DIGITS],out[1024];
    if(!n||n>sizeof(digits))return 0;
    for(size_t i=0;i<n;i++){if(p[i]<'0'||p[i]>'9')return 0;digits[i]=(unsigned char)(p[i]-'0');}
    static const char hex[]="0123456789abcdef";
    do{unsigned rem=0;for(size_t i=first;i<n;i++){unsigned d=rem*10+digits[i];digits[i]=(unsigned char)(d/16);rem=d%16;}
       if(k>=sizeof(rev))return 0;rev[k++]=hex[rem];while(first<n&&!digits[first])first++;
    }while(first<n);
    size_t j=0;if(neg)out[j++]='-';if(prefix){out[j++]='0';out[j++]='x';}while(j+k<width)out[j++]='0';while(k)out[j++]=rev[--k];out[j]=0;
    return so_text(PY3_SOBJ_STR,out);
}
/* Finite binary64 and complex arithmetic. Keep identity and exact IEEE bits
 * in the native object arena; the Bend continuation still owns evaluation.
 * Unsupported nonfinite operations fail the primitive, never silently narrow.
 * The native compiler target is IEEE-754 binary64 with nearest-even rounding. */
static inline SORef so_format_hex16(SOValue *v){return so_format_hex(v,16,0);}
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
/* Exact order for finite real numbers, including mixed binary64/integer.
 * Compare the integral part as decimal digits, not a rounded integer-to-double
 * conversion. Preserve the selected input handle (ties choose the first).
 * The native integer domain is bounded to 256 decimal digits. */
static inline int so_decimal_integer_cmp(const char *a,const char *b){
    int an=*a=='-',bn=*b=='-';if(an)a++;if(bn)b++;
    if(!strcmp(a,"0"))an=0;if(!strcmp(b,"0"))bn=0;
    if(an!=bn)return an?-1:1;
    size_t na=strlen(a),nb=strlen(b);int c=na<nb?-1:na>nb?1:strcmp(a,b);
    return an?-((c>0)-(c<0)):(c>0)-(c<0);
}
static inline const char *so_order_integer_text(SOValue *v,char buf[32]){
    if(v->kind==PY3_SOBJ_BIGINT)return v->text;
    snprintf(buf,32,"%lld",v->num);return buf;
}
static inline int so_numeric_extrema_order(SOValue *x,SOValue *y,int *cmp){
    if(!x||!y)return 0;
    int xi=so_integer(x),yi=so_integer(y),xf=x->kind==PY3_SOBJ_FLOAT,yf=y->kind==PY3_SOBJ_FLOAT;
    if(!(xi||xf)||!(yi||yf))return 0;
    if(xi&&yi){char a[32],b[32];*cmp=so_decimal_integer_cmp(so_order_integer_text(x,a),so_order_integer_text(y,b));return 1;}
    if(xf&&yf){if(!isfinite(x->real)||!isfinite(y->real))return 0;*cmp=(x->real>y->real)-(x->real<y->real);return 1;}
    SOValue *f=xf?x:y,*i=xf?y:x;if(!isfinite(f->real))return 0;
    double integral;double fraction=modf(f->real,&integral);
    char a[384],b[32];int n=snprintf(a,sizeof a,"%.0f",integral==0?0.0:integral);
    if(n<=0||(size_t)n>=sizeof a)return 0;
    int c=so_decimal_integer_cmp(a,so_order_integer_text(i,b));
    if(!c)c=(fraction>0)-(fraction<0);
    *cmp=xf?c:-c;return 1;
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
static inline int so_set_kind(SOValue *v){return v&&(v->kind==PY3_SOBJ_SET||v->kind==PY3_SOBJ_FROZENSET);}
static inline int so_lexical_path(SOValue *v){return v&&(v->kind==PY3_SOBJ_PATH||v->kind==PY3_SOBJ_PURE_POSIX_PATH);}
static inline int so_eq(SORef a,SORef b){
    if(a==b)return 1;
    SOValue *x=so_get(a),*y=so_get(b);if(!x||!y)return 0;
    if(so_real_kind(x)||so_real_kind(y))return so_real_eq(x,y);
    if((x->kind==PY3_SOBJ_INT||x->kind==PY3_SOBJ_BOOL)&&(y->kind==PY3_SOBJ_INT||y->kind==PY3_SOBJ_BOOL))return x->num==y->num;
    if(so_binary(x)&&so_binary(y))return x->num==y->num&&!memcmp(x->text,y->text,(size_t)x->num);
    if(so_text_value(x)&&so_text_value(y))return so_text_size(x)==so_text_size(y)&&!memcmp(x->text,y->text,so_text_size(x));
    if(so_set_kind(x)&&so_set_kind(y)){if(x->count!=y->count)return 0;for(size_t i=0;i<x->count;i++){int found=0;for(size_t j=0;j<y->count;j++)if(so_eq(x->items[i].v,y->items[j].v)){found=1;break;}if(!found)return 0;}return 1;}
    if(so_lexical_path(x)&&so_lexical_path(y))return !strcmp(x->text,y->text);
    if(x->kind!=y->kind)return 0;
    if(x->kind==PY3_SOBJ_WEAKREF)return x->num&&y->num&&x->num==y->num;
    if(x->kind==PY3_SOBJ_NONE)return 1;
    if(x->kind==PY3_SOBJ_BYTES)return x->num==y->num&&!memcmp(x->text,y->text,(size_t)x->num);
    if(x->kind==PY3_SOBJ_BIGINT||x->kind==PY3_SOBJ_STR||x->kind==PY3_SOBJ_PATH||x->kind==PY3_SOBJ_UUID)return !strcmp(x->text,y->text);
    if(x->kind==PY3_SOBJ_ANNOTATION){
        if(x->count!=2||y->count!=2||x->items[0].v!=y->items[0].v)return 0;
        SOValue *origin=so_get(x->items[0].v),*xa=so_get(x->items[1].v),*ya=so_get(y->items[1].v);
        if(!origin||!xa||!ya||xa->count!=ya->count)return 0;
        if(!strcmp(origin->text,"types.UnionType")||!strcmp(origin->text,"typing.Union")){
            for(size_t i=0;i<xa->count;i++){int found=0;for(size_t j=0;j<ya->count;j++)if(so_eq(xa->items[i].v,ya->items[j].v)){found=1;break;}if(!found)return 0;}return 1;
        }
        return so_eq(x->items[1].v,y->items[1].v);
    }
    if(x->kind==PY3_SOBJ_TUPLE){if(x->count!=y->count)return 0;for(size_t i=0;i<x->count;i++)if(!so_eq(x->items[i].v,y->items[i].v))return 0;return 1;}
    return 0;
}
static inline int so_hashable(SOValue *v,unsigned depth){
    if(!v||depth>64)return 0;
    if(v->kind==PY3_SOBJ_ANNOTATION)return v->count==2&&so_hashable(so_get(v->items[0].v),depth+1)&&so_hashable(so_get(v->items[1].v),depth+1);
    if(v->kind==PY3_SOBJ_TUPLE||v->kind==PY3_SOBJ_FROZENSET){for(size_t i=0;i<v->count;i++)if(!so_hashable(so_get(v->items[i].v),depth+1))return 0;return 1;}
    return v->kind==PY3_SOBJ_NONE||so_text_value(v)||so_lexical_path(v)||v->kind==PY3_SOBJ_BYTES||v->kind==PY3_SOBJ_UUID||v->kind==PY3_SOBJ_TYPE_REF||v->kind==PY3_SOBJ_ENUM_MEMBER||v->kind==PY3_SOBJ_ELLIPSIS||v->kind==PY3_SOBJ_TYPEVAR||so_integer(v)||so_real_kind(v);
}
static inline SORef so_named(SOValue *v,const char *k);
/* A source Mapping delegate is an ordinary object with a checked native
 * backing field. Slot metadata is owned by the object and traced by GC. */
static inline const char *so_mapping_backing_name(SOValue *v){
    SOValue *slots=v&&v->mapping_slots?so_get(v->mapping_slots):NULL;
    SOValue *name=slots&&slots->count?so_get(slots->items[0].v):NULL;
    return name?name->text:NULL;
}
static inline SORef so_mapping_storage(SOValue *v){
    if(v&&v->dict_base)return v->dict_base;
    const char *name=so_mapping_backing_name(v);return name?so_named(v,name):0;
}
static inline SOValue *so_mapping_dict(SOValue *v){
    SOValue *d=so_get(so_mapping_storage(v));
    if(d&&d->kind==PY3_SOBJ_MAPPING_PROXY)d=so_get((SORef)d->num);
    return d&&d->kind==PY3_SOBJ_DICT?d:NULL;
}
static inline int so_truth(SOValue *v){
    if(v->dict_base){SOValue *seq=so_get(so_named(v,so_mapping_backing_name(v)));return seq&&seq->count!=0;}
    if(v->mapping_slots){SOValue *d=so_mapping_dict(v);return d&&d->count!=0;}
    if(v->kind==PY3_SOBJ_NONE)return 0;
    if(v->kind==PY3_SOBJ_WEAK_VALUES)return v->count!=0;
    if(v->kind==PY3_SOBJ_MAPPING_PROXY){SOValue *d=so_get((SORef)v->num);return d&&d->count!=0;}
    if(v->kind==PY3_SOBJ_DECIMAL)return v->count==2&&so_truth(so_get(v->items[0].v));
    if(so_real_kind(v))return v->real!=0||v->imag!=0;
    if(so_binary(v)||v->kind==PY3_SOBJ_WTEXT)return v->num!=0;
    if(v->kind==PY3_SOBJ_QUEUE&&v->queue&&v->queue->deque)return pq_count(v->queue)!=0;
    if(v->kind==PY3_SOBJ_INT||v->kind==PY3_SOBJ_BOOL)return v->num!=0;
    if(v->kind==PY3_SOBJ_BIGINT||v->kind==PY3_SOBJ_STR)return *v->text!=0;
    if(v->kind==PY3_SOBJ_VIEW)return so_get((SORef)v->num)->count!=0;
    if(v->kind==PY3_SOBJ_LIST||v->kind==PY3_SOBJ_TUPLE||v->kind==PY3_SOBJ_DICT||so_set_kind(v))return v->count!=0;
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
/* Weak values have ordinary strong keys but never own their referents.
 * All operations and collection run under the existing object-store guard.
 * SORef includes monotonic identity, so a reclaimed slot cannot alias a
 * later object. Expiration follows successful tracing, not reference counts. */
static inline int so_weakable(SOValue *v){
    if(!v)return 0;
    return (v->kind==PY3_SOBJ_OBJECT&&!v->slotted_record&&v->tag&&strcmp(v->tag,"builtins.object"))||
        v->kind==PY3_SOBJ_LOCK||v->kind==PY3_SOBJ_EVENT||v->kind==PY3_SOBJ_CONDITION||v->kind==PY3_SOBJ_THREAD;
}
static inline void so_weak_prune_marked(void){
    for(size_t i=0;i<SO_MAX_OBJECTS;i++){
        SOValue *v=so_values[i];if(!v||!v->mark)continue;
        if(v->kind==PY3_SOBJ_WEAKREF){
            SOValue *target=so_get((SORef)v->num);if(!target||!target->mark)v->num=0;
        }else if(v->kind==PY3_SOBJ_WEAK_VALUES){
            size_t kept=0;
            for(size_t j=0;j<v->count;j++){
                SOValue *target=so_get(v->items[j].v);
                if(target&&target->mark)v->items[kept++]=v->items[j];
            }
            if(kept!=v->count){v->count=kept;v->version++;}
        }
    }
}
static inline SORef so_named(SOValue *v,const char *k){if(!v)return 0;for(size_t i=0;i<v->count;i++){SOValue *key=so_get(v->items[i].k);if(key&&key->kind==PY3_SOBJ_STR&&!strcmp(key->text,k))return v->items[i].v;}return 0;}
static inline int so_put_name(SOValue *v,const char *k,SORef x){
    if(!v||!so_get(x))return 0;
    for(size_t i=0;i<v->count;i++){SOValue *key=so_get(v->items[i].k);if(key&&key->kind==PY3_SOBJ_STR&&!strcmp(key->text,k)){v->items[i].v=x;return 1;}}
    SORef key=so_text(PY3_SOBJ_STR,k);return key&&so_add(v,key,x);
}
/* Plain records have a closed schema. The compiler invokes reviewed
 * post-init methods after construction and shallow reconstruction. */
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
    if(v->exception_record)return so_err("TypeError","exception record replacement requires constructor linkage");
    if(n%2||v->count>SO_MAX_SLOTS/2)return 0;
    SORef fields[SO_MAX_SLOTS];
    for(size_t i=0;i<v->count;i++){fields[2*i]=v->items[i].k;fields[2*i+1]=v->items[i].v;}
    for(size_t i=0;i<n;i+=2){SOValue *key=so_get(args[i]);if(!key||key->kind!=PY3_SOBJ_STR)return 0;
        size_t j=0;while(j<v->count&&!so_eq(fields[2*j],args[i]))j++;
        if(j==v->count){char msg[1024];const char *name=strrchr(v->tag,'.');name=name?name+1:v->tag;
            if(snprintf(msg,sizeof(msg),"%s.__init__() got an unexpected keyword argument '%s'",name,key->text)>=(int)sizeof(msg))return 0;
            return so_err("TypeError",msg);}
        fields[2*j+1]=args[i+1];}
    SORef r=so_record_new(v->tag,fields,2*v->count);if(r){so_get(r)->frozen_record=v->frozen_record;so_get(r)->slotted_record=v->slotted_record;}return r;
}
/* dataclasses.asdict for reviewed frozen record and builtin container
 * graphs. No arbitrary deepcopy hooks, descriptor calls or cyclic objects.
 * Every mutable output container is fresh, including repeated references. */
static inline SORef so_record_dict_copy(SORef ref,unsigned depth,size_t *budget){
    SOValue *v=so_get(ref);if(!v||depth>64||!*budget)return 0;--*budget;
    enum SOKind kind=v->kind;
    switch(kind){
    case PY3_SOBJ_NONE:case PY3_SOBJ_BOOL:case PY3_SOBJ_INT:case PY3_SOBJ_BIGINT:
    case PY3_SOBJ_WTEXT:case PY3_SOBJ_STR:case PY3_SOBJ_BYTES:case PY3_SOBJ_FLOAT:case PY3_SOBJ_COMPLEX:case PY3_SOBJ_UUID:return ref;
    case PY3_SOBJ_PATH:case PY3_SOBJ_PURE_POSIX_PATH:return so_text(kind,v->text);
    case PY3_SOBJ_OBJECT:if(!v->frozen_record)return 0;kind=PY3_SOBJ_DICT;break;
    case PY3_SOBJ_LIST:case PY3_SOBJ_TUPLE:case PY3_SOBJ_DICT:break;
    default:return 0;
    }
    SORef out=so_new(kind);SOValue *dest=so_get(out);if(!dest)return 0;
    for(size_t i=0;i<v->count;i++){
        SORef key=0;
        if(kind==PY3_SOBJ_DICT){key=so_record_dict_copy(v->items[i].k,depth+1,budget);if(!key||!so_hashable(so_get(key),0))return 0;}
        SORef val=so_record_dict_copy(v->items[i].v,depth+1,budget);
        if(!val||!so_add(dest,key,val))return 0;
    }
    return out;
}
static inline SORef so_record_asdict(SORef ref){
    SOValue *v=so_get(ref);if(!v||v->kind!=PY3_SOBJ_OBJECT||!v->frozen_record)return so_err("TypeError","asdict() should be called on dataclass instances");
    size_t budget=SO_MAX_OBJECTS;return so_record_dict_copy(ref,0,&budget);
}
/* The singleton and descriptor metadata belong to the existing module root
 * and are traced through ordinary object-store edges. */
static inline SORef so_dataclass_missing(SOValue *frame){
    SOValue *root=so_global_frame(frame);if(!root)return 0;
    const char *key="__so_dataclass_missing";SORef prior=so_named(root,key);
    if(prior)return prior;
    SORef r=so_new(PY3_SOBJ_DATACLASS_MISSING);
    return r&&so_put_name(root,key,r)?r:0;
}
/* Reflected type identity for the admitted builtins and linked record types. */
static inline SORef so_type_ref(SOValue *frame,const char *name){
    SOValue *root=so_global_frame(frame);char key[1024];
    if(!root||!name||snprintf(key,sizeof key,"__so_type_ref:%s",name)>=(int)sizeof key)return 0;
    SORef r=so_named(root,key);if(r)return r;
    r=so_text(PY3_SOBJ_TYPE_REF,name);return r&&so_put_name(root,key,r)?r:0;
}
static inline const char *so_type_key(SOValue *x){
    if(!x)return NULL;
    switch(x->kind){
    case PY3_SOBJ_NONE:return "builtins.NoneType";
    case PY3_SOBJ_BOOL:return "builtins.bool";
    case PY3_SOBJ_INT:case PY3_SOBJ_BIGINT:return "builtins.int";
    case PY3_SOBJ_STR:case PY3_SOBJ_WTEXT:return "builtins.str";
    case PY3_SOBJ_FLOAT:return "builtins.float";
    case PY3_SOBJ_COMPLEX:return "builtins.complex";
    case PY3_SOBJ_BYTES:return "builtins.bytes";
    case PY3_SOBJ_BYTEARRAY:return "builtins.bytearray";
    case PY3_SOBJ_DICT:return x->defaultdict_factory?"collections.defaultdict":"builtins.dict";
    case PY3_SOBJ_LIST:return "builtins.list";
    case PY3_SOBJ_TUPLE:return "builtins.tuple";
    case PY3_SOBJ_SET:return "builtins.set";
    case PY3_SOBJ_FROZENSET:return "builtins.frozenset";
    case PY3_SOBJ_MAPPING_PROXY:return "builtins.mappingproxy";
    case PY3_SOBJ_PATH:return "pathlib.PosixPath";
    case PY3_SOBJ_PURE_POSIX_PATH:return "pathlib.PurePosixPath";
    case PY3_SOBJ_ELLIPSIS:return "builtins.ellipsis";
    case PY3_SOBJ_TYPEVAR:return "typing.TypeVar";
    case PY3_SOBJ_ANNOTATION:{SOValue *origin=x->count==2?so_get(x->items[0].v):NULL;if(!origin)return NULL;if(!strcmp(origin->text,"types.UnionType"))return "types.UnionType";if(!strcmp(origin->text,"typing.Union"))return "typing._UnionGenericAlias";return !strncmp(origin->text,"typing.",7)?"typing._GenericAlias":"types.GenericAlias";}
    case PY3_SOBJ_TYPE_REF:return x->enum_type||!strcmp(x->text,"enum.Enum")?"enum.EnumType":"builtins.type";
    case PY3_SOBJ_ENUM_MEMBER:return x->tag;
    case PY3_SOBJ_CALLBACK:return so_named(x,"__name__")?"builtins.function":NULL;
    case PY3_SOBJ_OBJECT:if(x->frozen_record||x->mapping_slots||x->tag&&!strcmp(x->tag,"builtins.object"))return x->tag;return NULL;
    default:return NULL;
    }
}
/* CPython-shaped AttributeError naming the object type and attribute, so a
 * missing-attribute failure is self-diagnosing instead of generic. */
static inline SORef so_attr_error(SOValue *x,const char *name){
    char message[1024];
    if(x&&x->kind==PY3_SOBJ_MODULE){snprintf(message,sizeof message,"module '%s' has no attribute '%s'",x->tag?x->tag:"?",name?name:"?");return so_err("AttributeError",message);}
    const char *type=x?so_type_key(x):NULL;
    if(!type&&x&&x->tag)type=x->tag;
    if(!type&&x&&x->kind==PY3_SOBJ_STAT)type="os.stat_result";
    if(!type&&x&&x->kind==PY3_SOBJ_FILE)type="io.TextIOWrapper";
    if(!type&&x&&x->kind==PY3_SOBJ_PARSER)type="argparse.ArgumentParser";
    if(!type&&x&&x->kind==PY3_SOBJ_EVENT)type="threading.Event";
    if(!type&&x&&x->kind==PY3_SOBJ_LOCK)type="threading.Lock";
    if(!type&&x&&x->kind==PY3_SOBJ_THREAD)type="threading.Thread";
    if(!type&&x&&x->kind==PY3_SOBJ_CALLBACK)type="builtins.function";
    if(!type)type="builtins.object";
    snprintf(message,sizeof message,"'%s' object has no attribute '%s'",type,name?name:"?");
    return so_err("AttributeError",message);
}
/* A literal Enum is a type descriptor with strongly owned, immutable members.
 * Equal scalar values are aliases of the first declaration, as in CPython. */
static inline int so_enum_is(SOValue *t){return t&&t->kind==PY3_SOBJ_TYPE_REF&&t->enum_type;}
static inline SORef so_enum_declare(SOValue *frame,const char *tag,SORef *args,size_t n){
    if(n%2||!n)return so_err("TypeError","enum members required");
    SORef id=so_type_ref(frame,tag);SOValue *t=so_get(id);if(!t||t->num||t->enum_type||t->count)return so_err("RuntimeError","enum type already declared");
    for(size_t i=0;i<n;i+=2){
        SOValue *name=so_get(args[i]),*value=so_get(args[i+1]);
        if(!name||name->kind!=PY3_SOBJ_STR||!value||!(so_text_value(value)||so_integer(value)||value->kind==PY3_SOBJ_NONE))return so_err("TypeError","enum literal member required");
        if(so_named(t,name->text))return so_err("TypeError","duplicate enum member");
        SORef member=0;
        for(size_t j=0;j<t->count;j++){SOValue *m=so_get(t->items[j].v);if(m&&so_eq(so_named(m,"value"),args[i+1])){member=t->items[j].v;break;}}
        if(!member){member=so_new(PY3_SOBJ_ENUM_MEMBER);SOValue *m=so_get(member);if(!m||strlen(tag)+1>SO_MAX_HEAP_BYTES-so_bytes||!(m->tag=strdup(tag)))return 0;so_bytes+=strlen(tag)+1;if(!so_put_name(m,"name",args[i])||!so_put_name(m,"value",args[i+1]))return 0;}
        if(!so_add(t,args[i],member))return 0;
    }
    t->enum_type=1;return so_new(PY3_SOBJ_NONE);
}
static inline SORef so_enum_convert(SOValue *t,SORef value){
    if(!so_enum_is(t))return so_err("TypeError","not an enum type");
    for(size_t i=0;i<t->count;i++){SORef m=t->items[i].v;if(m==value||so_eq(so_named(so_get(m),"value"),value))return m;}
    return so_err("ValueError","value not in enum");
}
/* Generic aliases and unions are ordinary traced objects. Their type and
 * argument references are stable, not string approximations of the types. */
static inline int so_annotation_class(SOValue *v){return v&&v->kind==PY3_SOBJ_TYPE_REF&&strcmp(v->text,"typing.Mapping")&&strcmp(v->text,"typing.ClassVar")&&strcmp(v->text,"typing.Union");}
static inline SORef so_annotation_ellipsis(SOValue *frame){SOValue *root=so_global_frame(frame);if(!root)return 0;SORef r=so_named(root,"__so_annotation_ellipsis");if(r)return r;r=so_new(PY3_SOBJ_ELLIPSIS);return r&&so_put_name(root,"__so_annotation_ellipsis",r)?r:0;}
static inline SORef so_annotation_new(SORef origin,SORef *args,size_t n){
    SOValue *o=so_get(origin);if(!o||o->kind!=PY3_SOBJ_TYPE_REF||!n)return so_err("TypeError","invalid generic origin");
    SORef tuple=so_new(PY3_SOBJ_TUPLE);SOValue *t=so_get(tuple);if(!t)return 0;
    for(size_t i=0;i<n;i++){SOValue *v=so_get(args[i]);if(!v||(v->kind!=PY3_SOBJ_TYPE_REF&&v->kind!=PY3_SOBJ_ANNOTATION&&v->kind!=PY3_SOBJ_TYPEVAR&&v->kind!=PY3_SOBJ_ELLIPSIS))return so_err("TypeError","unsupported generic argument");if(!so_add(t,0,args[i]))return 0;}
    SORef r=so_new(PY3_SOBJ_ANNOTATION);SOValue *v=so_get(r);return v&&so_add(v,0,origin)&&so_add(v,0,tuple)?r:0;
}
static inline SORef so_annotation_union(SOValue *frame,SORef a,SORef b){
    SORef parts[SO_MAX_SLOTS];size_t count=0;int typing=0;SORef values[]={a,b};
    for(size_t k=0;k<2;k++){
        SOValue *v=so_get(values[k]);if(!v)return 0;
        SOValue *origin=v->kind==PY3_SOBJ_ANNOTATION&&v->count==2?so_get(v->items[0].v):NULL;
        int union_type=origin&&(!strcmp(origin->text,"types.UnionType")||!strcmp(origin->text,"typing.Union"));
        if(!so_annotation_class(v)&&!origin)return so_err("TypeError","union requires admitted type or generic alias");
        if(origin&&!strncmp(origin->text,"typing.",7))typing=1;
        SOValue *seq=union_type?so_get(v->items[1].v):NULL;size_t n=seq?seq->count:1;
        for(size_t i=0;i<n;i++){SORef item=seq?seq->items[i].v:values[k];int found=0;for(size_t j=0;j<count;j++)if(so_eq(parts[j],item)){found=1;break;}if(!found){if(count>=SO_MAX_SLOTS)return so_err("OverflowError","too many union arguments");parts[count++]=item;}}
    }
    if(count==1)return parts[0];SORef origin=so_type_ref(frame,typing?"typing.Union":"types.UnionType");return origin?so_annotation_new(origin,parts,count):0;
}
static inline SORef so_type_fields(SOValue *frame,const char *tag){
    SOValue *root=so_global_frame(frame);char key[1024];
    if(!root||!tag||snprintf(key,sizeof key,"__so_record_fields:%s",tag)>=(int)sizeof key)return 0;
    return so_named(root,key);
}
/* Stable field descriptors; every fields() result is a fresh tuple. */
static inline SORef so_record_fields(SOValue *frame,const char *tag,SORef *names,size_t count){
    SOValue *root=so_global_frame(frame);char key[1024];
    if(!root||!tag||count>SO_MAX_SLOTS||snprintf(key,sizeof key,"__so_record_fields:%s",tag)>=(int)sizeof key)return 0;
    SORef cached=so_named(root,key);SOValue *schema=so_get(cached);
    if(!schema){
        cached=so_new(PY3_SOBJ_TUPLE);schema=so_get(cached);if(!schema)return 0;
        for(size_t i=0;i<count;i++){
            SOValue *name=so_get(names[i]);if(!name||name->kind!=PY3_SOBJ_STR)return 0;
            SORef field=so_text(PY3_SOBJ_DATACLASS_FIELD,name->text);
            if(!field||!so_add(schema,0,field))return 0;
        }
        if(!so_put_name(root,key,cached))return 0;
    }
    if(schema->kind!=PY3_SOBJ_TUPLE||schema->count!=count)return so_err("RuntimeError","dataclass schema mismatch");
    SORef r=so_new(PY3_SOBJ_TUPLE);SOValue *out=so_get(r);if(!out)return 0;
    for(size_t i=0;i<count;i++){
        SOValue *field=so_get(schema->items[i].v),*name=so_get(names[i]);
        if(!field||field->kind!=PY3_SOBJ_DATACLASS_FIELD||!name||name->kind!=PY3_SOBJ_STR||strcmp(field->text,name->text))return so_err("RuntimeError","dataclass schema mismatch");
        if(!so_add(out,0,field->identity))return 0;
    }
    return r;
}
/* Register actual declaration metadata. The schema uses the same cache as
 * instance and class fields() queries. A null factory marker means that an
 * actual factory exists but its first-class representation is unavailable. */
static inline SORef so_record_fields_declare(SOValue *frame,const char *tag,SORef *args,size_t count){
    if(count%4||count>SO_MAX_SLOTS)return so_err("RuntimeError","invalid field metadata");
    size_t n=count/4;SORef names[SO_MAX_SLOTS];
    for(size_t i=0;i<n;i++)names[i]=args[4*i];
    SORef schema_ref=so_record_fields(frame,tag,names,n);SOValue *schema=so_get(schema_ref);
    if(!schema||schema->kind!=PY3_SOBJ_TUPLE)return schema_ref;
    for(size_t i=0;i<n;i++){
        SOValue *field=so_get(schema->items[i].v),*factory=so_get(args[4*i+2]);
        if(!field||!so_get(args[4*i+1])||!factory||!so_text_value(so_get(args[4*i+3])))return 0;
        if(field->count)return so_err("RuntimeError","field metadata already declared");
        if(!so_put_name(field,"default",args[4*i+1]))return 0;
        if(factory->kind!=PY3_SOBJ_NONE&&!so_put_name(field,"default_factory",args[4*i+2]))return 0;
        if(!so_put_name(field,"type",args[4*i+3]))return 0;
        SORef yes=so_num(PY3_SOBJ_BOOL,1),no=so_num(PY3_SOBJ_BOOL,0),nil=so_new(PY3_SOBJ_NONE);
        if(!yes||!no||!nil||!so_put_name(field,"init",yes)||!so_put_name(field,"repr",yes)||!so_put_name(field,"compare",yes)||!so_put_name(field,"kw_only",no)||!so_put_name(field,"hash",nil))return 0;
    }
    return so_new(PY3_SOBJ_NONE);
}
/* Hashability check for the admitted default domain; mutable default objects
 * cannot silently become shared defaults. Frozen records are intentionally
 * excluded until their hash protocol has been implemented. */
static inline int so_record_default_ok(SOValue *v,unsigned depth){
    if(!v||depth>64)return 0;
    if(v->mapping_slots)return v->mapping_declared_hash;
    switch(v->kind){
    case PY3_SOBJ_DATACLASS_MISSING:case PY3_SOBJ_ENUM_MEMBER:
    case PY3_SOBJ_NONE:case PY3_SOBJ_BOOL:case PY3_SOBJ_INT:case PY3_SOBJ_BIGINT:
    case PY3_SOBJ_WTEXT:case PY3_SOBJ_STR:case PY3_SOBJ_PATH:case PY3_SOBJ_PURE_POSIX_PATH:case PY3_SOBJ_BYTES:case PY3_SOBJ_FLOAT:case PY3_SOBJ_COMPLEX:case PY3_SOBJ_UUID:return 1;
    case PY3_SOBJ_FROZENSET:return so_hashable(v,depth);
    case PY3_SOBJ_TUPLE:for(size_t i=0;i<v->count;i++)if(!so_record_default_ok(so_get(v->items[i].v),depth+1))return 0;return 1;
    default:return 0;}
}
/* Existing scalar identity/equality authority. Extend only the record field
 * comparison path, with a bounded walk; unsupported/cyclic values fail
 * closed rather than silently returning unequal. */
static inline int so_record_equal(SORef a,SORef b,unsigned depth){
    if(a==b)return 1;if(depth>64)return -1;
    SOValue *x=so_get(a),*y=so_get(b);if(!x||!y)return -1;
    if(x->mapping_slots||y->mapping_slots){
        SORef left=x->mapping_slots?so_mapping_storage(x):a,right=y->mapping_slots?so_mapping_storage(y):b;
        if(!left||!right)return -1;
        return so_record_equal(left,right,depth+1);
    }
    if(x->kind==PY3_SOBJ_MAPPING_PROXY||y->kind==PY3_SOBJ_MAPPING_PROXY)return so_record_equal(x->kind==PY3_SOBJ_MAPPING_PROXY?(SORef)x->num:a,y->kind==PY3_SOBJ_MAPPING_PROXY?(SORef)y->num:b,depth+1);
    if(x->kind==PY3_SOBJ_ANNOTATION||y->kind==PY3_SOBJ_ANNOTATION)return so_eq(a,b);
    if(x->kind==PY3_SOBJ_TYPEVAR||y->kind==PY3_SOBJ_TYPEVAR||x->kind==PY3_SOBJ_ELLIPSIS||y->kind==PY3_SOBJ_ELLIPSIS||x->kind==PY3_SOBJ_TYPE_REF||y->kind==PY3_SOBJ_TYPE_REF||x->kind==PY3_SOBJ_ENUM_MEMBER||y->kind==PY3_SOBJ_ENUM_MEMBER)return a==b;
    if(x->frozen_record||y->frozen_record){
        if(!x->frozen_record||!y->frozen_record||strcmp(x->tag,y->tag)||x->count!=y->count)return 0;
        for(size_t i=0;i<x->count;i++){SORef right=so_lookup(y,x->items[i].k);if(!right)return 0;int eq=so_record_equal(x->items[i].v,right,depth+1);if(eq!=1)return eq;}return 1;
    }
    if(so_set_kind(x)||so_set_kind(y))return so_set_kind(x)&&so_set_kind(y)&&so_eq(a,b);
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
/* Service values have a larger, independently bounded domain than scalar
 * effects. Base64 of a legal 1 MiB relay frame is 1,398,104 bytes. */
static inline int so_ascii(const char *p,size_t n){
    if(n>SO_MAX_TEXT)return 0;
    for(size_t i=0;i<n;i++)if((unsigned char)p[i]>127||!p[i])return 0;
    return 1;
}
static inline int so_ascii_text(const char *s){return so_ascii(s,strlen(s));}
static inline int so_copy(const char *p,size_t n,char **out,size_t *len){
    if(n>SO_MAX_TEXT)return 0;char *r=malloc(n+1);if(!r)return 0;
    memcpy(r,p,n);r[n]=0;*out=r;*len=n;return 1;
}
static inline SORef so_decimal_text(SOValue *v,int fixed,int repr);
static inline SORef so_str(SORef id,int repr){
    SOValue *v=so_get(id);if(!v)return 0;char buf[64];
    if(v->kind==PY3_SOBJ_ELLIPSIS)return so_text(PY3_SOBJ_STR,"Ellipsis");
    if(v->kind==PY3_SOBJ_TYPEVAR){char *msg=NULL;if(asprintf(&msg,"~%s",v->text)<0)return 0;SORef r=so_text(PY3_SOBJ_STR,msg);free(msg);return r;}
    if(v->kind==PY3_SOBJ_TYPE_REF){
        if(!strncmp(v->text,"typing.",7)&&(!strcmp(v->text,"typing.Any")||!strcmp(v->text,"typing.Mapping")||!strcmp(v->text,"typing.Union")||!strcmp(v->text,"typing.ClassVar")))return so_text(PY3_SOBJ_STR,v->text);
        const char *name=!strncmp(v->text,"builtins.",9)?v->text+9:v->text;char *msg=NULL;if(asprintf(&msg,"<class '%s'>",name)<0)return 0;SORef r=so_text(PY3_SOBJ_STR,msg);free(msg);return r;
    }
    if(v->kind==PY3_SOBJ_ENUM_MEMBER){SOValue *name=so_get(so_named(v,"name"));const char *dot=strrchr(v->tag,'.');if(!name)return 0;char *msg=NULL;
        if(repr){SOValue *val=so_get(so_str(so_named(v,"value"),1));if(!val||!so_text_value(val)||asprintf(&msg,"<%s.%s: %s>",dot?dot+1:v->tag,name->text,val->text)<0)return 0;}
        else if(asprintf(&msg,"%s.%s",dot?dot+1:v->tag,name->text)<0)return 0;
        SORef r=so_text(PY3_SOBJ_STR,msg);free(msg);return r;
    }
    if(v->kind==PY3_SOBJ_ANNOTATION){
        SOValue *origin=so_get(v->items[0].v),*args=so_get(v->items[1].v);if(!origin||!args)return 0;
        int pep604=!strcmp(origin->text,"types.UnionType");const char *base=!strncmp(origin->text,"builtins.",9)?origin->text+9:origin->text;
        char *msg=strdup(pep604?"":base);if(!msg)return 0;if(!pep604){char *next=NULL;if(asprintf(&next,"%s[",msg)<0){free(msg);return 0;}free(msg);msg=next;}
        for(size_t i=0;i<args->count;i++){SOValue *arg=so_get(args->items[i].v);if(!arg){free(msg);return 0;}const char *value=NULL;
            if(arg->kind==PY3_SOBJ_ELLIPSIS)value="...";else if(arg->kind==PY3_SOBJ_TYPE_REF){value=!strcmp(arg->text,"builtins.NoneType")&&pep604?"None":!strncmp(arg->text,"builtins.",9)?arg->text+9:arg->text;}
            else{SOValue *rendered=so_get(so_str(args->items[i].v,1));if(rendered&&so_text_value(rendered))value=rendered->text;}
            char *next=NULL;if(!value||strlen(msg)+strlen(value)>SO_MAX_TEXT-8||asprintf(&next,"%s%s%s",msg,i?(pep604?" | ":", "):"",value)<0){free(msg);return 0;}free(msg);msg=next;}
        if(!pep604){char *next=NULL;if(asprintf(&next,"%s]",msg)<0){free(msg);return 0;}free(msg);msg=next;}SORef r=so_text(PY3_SOBJ_STR,msg);free(msg);return r;
    }
    if(v->kind==PY3_SOBJ_DECIMAL)return so_decimal_text(v,0,repr);
    if(v->kind==PY3_SOBJ_UUID){
        char canonical[37];const char *h=v->text;
        snprintf(canonical,sizeof canonical,"%.8s-%.4s-%.4s-%.4s-%.12s",h,h+8,h+12,h+16,h+20);
        if(!repr)return so_text(PY3_SOBJ_STR,canonical);
        snprintf(buf,sizeof buf,"UUID('%s')",canonical);return so_text(PY3_SOBJ_STR,buf);
    }
    if(!repr&&v->kind==PY3_SOBJ_OBJECT&&v->tag&&!strcmp(v->tag,"native.ip.address"))return so_named(v,"compressed");
    if(v->kind==PY3_SOBJ_NONE)return so_text(PY3_SOBJ_STR,"None");
    if(v->kind==PY3_SOBJ_BOOL)return so_text(PY3_SOBJ_STR,v->num?"True":"False");
    if(v->kind==PY3_SOBJ_BIGINT)return so_text(PY3_SOBJ_STR,v->text);
    if(v->kind==PY3_SOBJ_INT){snprintf(buf,sizeof(buf),"%lld",v->num);return so_text(PY3_SOBJ_STR,buf);}
    if(v->exception_record&&!repr)return v->exception_message?v->exception_message:so_err("RuntimeError","exception record not initialized");
    if(v->kind==PY3_SOBJ_ERROR||v->kind==PY3_SOBJ_EXC)return so_text_span(v->text,so_message_size(v));
    if(v->kind==PY3_SOBJ_WTEXT)return repr?0:id;
    if(v->kind==PY3_SOBJ_STR||so_lexical_path(v)){if(!repr)return so_text(PY3_SOBJ_STR,v->text);if(v->kind!=PY3_SOBJ_STR)return 0;
        size_t n=strlen(v->text);if(n>SO_MAX_TEXT/4)return 0;char *s=malloc(n*4+3);if(!s)return 0;
        char quote=strchr(v->text,'\'')&&!strchr(v->text,'"')?'"':'\'';size_t j=0;s[j++]=quote;
        for(size_t i=0;i<n;i++){unsigned char c=v->text[i];if(c==quote||c=='\\'){s[j++]='\\';s[j++]=c;}else if(c=='\n'||c=='\r'||c=='\t'){s[j++]='\\';s[j++]=c=='\n'?'n':c=='\r'?'r':'t';}else if(c<32||c==127){static const char hex[]="0123456789abcdef";s[j++]='\\';s[j++]='x';s[j++]=hex[c>>4];s[j++]=hex[c&15];}else s[j++]=c;}
        s[j++]=quote;s[j]=0;SORef out=so_text(PY3_SOBJ_STR,s);free(s);return out;}
    return 0; /* arbitrary container/instance repr is outside this ABI */
}
static inline SORef so_path_from_kind(SORef id,enum SOKind kind){SOValue *v=so_get(id);if(!v||(v->kind!=PY3_SOBJ_STR&&!so_lexical_path(v)))return so_err("TypeError","expected path-like text");char *s=NULL;size_t n=0;if(!py3_path(v->text,strlen(v->text),0,&s,&n))return 0;SORef r=so_text(kind,s);free(s);return r;}
static inline SORef so_path_op(unsigned op,SORef a,SORef b){
    SOValue *v=so_get(a),*w=so_get(b);if(!so_lexical_path(v))return so_err("TypeError","expected Path");
    if(b&&(!w||(w->kind!=PY3_SOBJ_STR&&!so_lexical_path(w))))return so_err("TypeError","expected path text");
    char *s=NULL;size_t n=0;unsigned native_op=op;
    if(!py3_scalar(native_op,v->text,strlen(v->text),w?w->text:"",w?strlen(w->text):0,&s,&n))return 0;
    SORef r=so_text(op==33?PY3_SOBJ_STR:v->kind,s);free(s);return r;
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
/* Explicit hash() for native immutable scalar/tuple values. This does not
 * enable source-defined objects as native dictionary keys: that requires
 * source callbacks on equality and hash, not a C approximation. */
static inline int so_builtin_hash(SOValue *v,unsigned depth,long long *out){
    if(!v||depth>64)return 0;
    const uint64_t prime=(UINT64_C(1)<<61)-1;
    if(v->kind==PY3_SOBJ_INT||v->kind==PY3_SOBJ_BOOL||v->kind==PY3_SOBJ_BIGINT){
        char buf[64];const char *p=v->text;
        if(v->kind!=PY3_SOBJ_BIGINT){snprintf(buf,sizeof buf,"%lld",v->num);p=buf;}
        int negative=*p=='-';if(negative)p++;
        uint64_t h=0;for(;*p;p++)h=(uint64_t)(((__uint128_t)h*10+(*p-'0'))%prime);
        *out=negative?-(long long)h:(long long)h;if(*out==-1)*out=-2;return 1;
    }
    if(v->kind==PY3_SOBJ_FLOAT){
        if(!isfinite(v->real))return 0;
        double a=fabs(v->real);int e=0;double m=frexp(a,&e);uint64_t h=0;
        while(m){h=((h<<28)&prime)|(h>>(61-28));m*=268435456.0;e-=28;uint64_t y=(uint64_t)m;m-=y;h+=y;if(h>=prime)h-=prime;}
        e=e>=0?e%61:60-((-1-e)%61);h=((h<<e)&prime)|(h>>(61-e));*out=v->real<0?-(long long)h:(long long)h;if(*out==-1)*out=-2;return 1;
    }
    if(v->kind==PY3_SOBJ_COMPLEX){
        SOValue re={0},im={0};re.kind=im.kind=PY3_SOBJ_FLOAT;re.real=v->real;im.real=v->imag;long long a,b;
        if(!so_builtin_hash(&re,depth+1,&a)||!so_builtin_hash(&im,depth+1,&b))return 0;
        uint64_t h=(uint64_t)a+UINT64_C(1000003)*(uint64_t)b;*out=(long long)h;if(*out==-1)*out=-2;return 1;
    }
    if(v->kind==PY3_SOBJ_FROZENSET){
        /* Order-independent hash over the same member hashes used by tuples. */
        uint64_t h=0;for(size_t i=0;i<v->count;i++){long long part;if(!so_builtin_hash(so_get(v->items[i].v),depth+1,&part))return 0;uint64_t x=(uint64_t)part;h^=(x^UINT64_C(89869747)^(x<<16))*UINT64_C(3644798167);}
        h^=(v->count+1)*UINT64_C(1927868237);h^=(h>>11)^(h>>25);h=h*UINT64_C(69069)+UINT64_C(907133923);*out=h==UINT64_MAX?590923713:(long long)h;return 1;
    }
    if(v->kind==PY3_SOBJ_TUPLE){
        uint64_t h=UINT64_C(2870177450012600261);
        for(size_t i=0;i<v->count;i++){long long part;if(!so_builtin_hash(so_get(v->items[i].v),depth+1,&part))return 0;h+=(uint64_t)part*UINT64_C(14029467366897019727);h=(h<<31)|(h>>33);h*=UINT64_C(11400714785074694791);}
        h+=v->count^(UINT64_C(2870177450012600261)^UINT64_C(3527539));*out=h==UINT64_MAX?1546275796:(long long)h;return 1;
    }
    if(v->kind==PY3_SOBJ_NONE){*out=0x4e6f6e65;return 1;}
    if(v->kind==PY3_SOBJ_ENUM_MEMBER||v->kind==PY3_SOBJ_TYPE_REF){*out=(long long)v->identity;return 1;}
    if(so_text_value(v)||v->kind==PY3_SOBJ_BYTES||so_lexical_path(v)||v->kind==PY3_SOBJ_UUID){
        size_t n=so_text_value(v)?so_text_size(v):v->kind==PY3_SOBJ_BYTES?(size_t)v->num:strlen(v->text);
        uint64_t h=UINT64_C(14695981039346656037);for(size_t i=0;i<n;i++){h^=(unsigned char)v->text[i];h*=UINT64_C(1099511628211);}*out=(long long)h;if(*out==-1)*out=-2;return 1;
    }
    return 0;
}
static inline int so_container_repr(SOBuf *buf,SORef ref,SORef *ancestors,unsigned depth){
    SOValue *v=so_get(ref);if(!v||depth>=64)return 0;
    int dict=v->kind==PY3_SOBJ_DICT,tuple=v->kind==PY3_SOBJ_TUPLE,list=v->kind==PY3_SOBJ_LIST;
    if(!(dict||tuple||list)){
        SOValue *text=so_get(so_str(ref,1));return text&&so_text_value(text)&&so_buf(buf,text->text,so_text_size(text));
    }
    for(unsigned i=0;i<depth;i++)if(ancestors[i]==ref)return so_bs(buf,dict?"{...}":tuple?"(...)":"[...]");
    ancestors[depth]=ref;
    if(dict&&v->defaultdict_factory){
        static const char *factories[]={"None","int","list","dict","set","str","tuple","bool","float"};
        unsigned f=(unsigned)v->defaultdict_factory-1;if(f>=sizeof(factories)/sizeof(factories[0]))return 0;
        if(!so_bs(buf,"defaultdict("))return 0;
        if(f&&(!so_bs(buf,"<class '")||!so_bs(buf,factories[f])||!so_bs(buf,"'>")))return 0;
        if(!f&&!so_bs(buf,"None"))return 0;
        if(!so_bs(buf,", "))return 0;
    }
    if(!so_bs(buf,dict?"{":tuple?"(":"["))return 0;
    for(size_t i=0;i<v->count;i++){
        if(i&&!so_bs(buf,", "))return 0;
        if(dict&&(!so_container_repr(buf,v->items[i].k,ancestors,depth+1)||!so_bs(buf,": ")))return 0;
        if(!so_container_repr(buf,v->items[i].v,ancestors,depth+1))return 0;
    }
    if(tuple&&v->count==1&&!so_bs(buf,","))return 0;
    return so_bs(buf,dict?"}":tuple?")":"]")&&(!dict||!v->defaultdict_factory||so_bs(buf,")"));
}

/* Decode maximal valid prefixes on malformed UTF-8, matching Python's
 * replacement policy. A bad continuation is reprocessed as a new lead. */
static inline size_t so_utf8_one(const unsigned char *p,size_t n,uint32_t *cp,int *valid){
    unsigned char a=p[0];*valid=1;if(a<128){*cp=a;return 1;}
    unsigned need=a>=0xc2&&a<=0xdf?2:a>=0xe0&&a<=0xef?3:a>=0xf0&&a<=0xf4?4:0;
    *cp=0xfffd;*valid=0;if(!need)return 1;
    uint32_t c=a&((1u<<(7-need))-1);size_t i=1;
    for(;i<need;i++){if(i>=n)return i;unsigned b=p[i];if(b<0x80||b>0xbf||(i==1&&((a==0xe0&&b<0xa0)||(a==0xed&&b>=0xa0)||(a==0xf0&&b<0x90)||(a==0xf4&&b>=0x90))))return i;c=(c<<6)|(b&63);}
    *valid=1;*cp=c;return need;
}
static inline SORef so_utf8_decode(const char *p,size_t n,int replace){
    SOBuf b={0};size_t i=0;SORef r=0;
    while(i<n){uint32_t cp;int valid;size_t k=so_utf8_one((const unsigned char*)p+i,n-i,&cp,&valid);
        if(!valid&&!replace){r=so_err("UnicodeDecodeError","invalid UTF-8 sequence");goto done;}
        if(!so_buf(&b,valid?p+i:"\xef\xbf\xbd",valid?k:3))goto done;i+=k;}
    r=so_text_span(b.p?b.p:"",b.n);
 done:free(b.p);return r;
}
static inline int so_unicode_space(uint32_t c){return (c>=9&&c<=13)||(c>=28&&c<=32)||c==0x85||c==0xa0||c==0x1680||(c>=0x2000&&c<=0x200a)||c==0x2028||c==0x2029||c==0x202f||c==0x205f||c==0x3000;}
/* Python trim operates on a set of characters, not a suffix, and on
 * Unicode codepoints for text versus individual octets for binary values. */
static inline SORef so_text_trim(SOValue *v,SOValue *chars,int left,int right){
    if(chars&&chars->kind!=PY3_SOBJ_NONE&&!so_text_value(chars))return so_err("TypeError","strip characters must be str or None");
    int explicit_chars=chars&&chars->kind!=PY3_SOBJ_NONE;
    unsigned char small[32]={0},*set=small;
    if(explicit_chars){
        if(chars->kind==PY3_SOBJ_WTEXT){set=calloc(0x110000u/8u,1);if(!set)return 0;}
        size_t m=so_text_size(chars);
        for(size_t j=0;j<m;){uint32_t cp;int valid;size_t k=so_utf8_one((unsigned char*)chars->text+j,m-j,&cp,&valid);if(!valid||(set==small&&cp>=256)){if(set!=small)free(set);return 0;}set[cp>>3]|=(unsigned char)(1u<<(cp&7));j+=k;}
    }
    size_t n=so_text_size(v),start=n,end=0;int found=0;
    for(size_t i=0;i<n;){uint32_t cp;int valid;size_t k=so_utf8_one((unsigned char*)v->text+i,n-i,&cp,&valid);if(!valid){if(set!=small)free(set);return 0;}
        int trim=explicit_chars?((set!=small||cp<256)&&((set[cp>>3]>>(cp&7))&1)):so_unicode_space(cp);
        if(!trim){if(!found)start=i;end=i+k;found=1;}i+=k;
    }
    if(set!=small)free(set);
    size_t lo=left?start:0,hi=right?end:n;if(hi<lo)hi=lo;
    return so_text_span(v->text+lo,hi-lo);
}
static inline SORef so_binary_trim(SOValue *v,SOValue *chars,int left,int right){
    if(chars&&chars->kind!=PY3_SOBJ_NONE&&!so_binary(chars))return so_err("TypeError","strip characters must be bytes-like or None");
    unsigned char set[256]={0};
    if(chars&&chars->kind!=PY3_SOBJ_NONE){for(size_t i=0;i<(size_t)chars->num;i++)set[(unsigned char)chars->text[i]]=1;}
    else {for(unsigned i=9;i<=13;i++)set[i]=1;set[32]=1;}
    size_t lo=0,hi=(size_t)v->num;
    if(left)while(lo<hi&&set[(unsigned char)v->text[lo]])lo++;
    if(right)while(hi>lo&&set[(unsigned char)v->text[hi-1]])hi--;
    SORef r=so_bytes_new(v->text+lo,hi-lo);SOValue *out=so_get(r);
    if(out&&v->kind==PY3_SOBJ_BYTEARRAY){out->kind=PY3_SOBJ_BYTEARRAY;out->binary_capacity=(size_t)out->num;}
    return r;
}
static inline int so_bc(SOBuf *b,char c){return so_buf(b,&c,1);}
static inline int so_bnum(SOBuf *b,long long x){char t[64];int n=snprintf(t,sizeof(t),"%lld",x);return n>0&&so_buf(b,t,(size_t)n);}
static inline int so_quote_opt(SOBuf *b,const char *s,int ascii){
    if(!so_bc(b,'"'))return 0;
    for(;*s;s++){unsigned char c=*s;const char *esc=c=='"'?"\\\"":c=='\\'?"\\\\":c=='\b'?"\\b":c=='\f'?"\\f":c=='\n'?"\\n":c=='\r'?"\\r":c=='\t'?"\\t":NULL;
        if(esc){if(!so_bs(b,esc))return 0;}
        else if(c<32||(ascii&&c==127)){char t[7];snprintf(t,sizeof(t),"\\u%04x",c);if(!so_bs(b,t))return 0;}
        else if(c>127||!so_bc(b,(char)c))return 0;
    }return so_bc(b,'"');
}
static inline int so_quote(SOBuf *b,const char *s){return so_quote_opt(b,s,1);}
static inline int so_indent(SOBuf *b,unsigned depth,unsigned indent){if(!indent)return 1;if(!so_bc(b,'\n'))return 0;for(unsigned i=0;i<depth*indent;i++)if(!so_bc(b,' '))return 0;return 1;}
static inline int so_keycmp(const void *aa,const void *bb){const SOPair *a=aa,*b=bb;return strcmp(so_get(a->k)->text,so_get(b->k)->text);}
static inline int so_json_emit_opts(SOBuf *b,SORef ref,unsigned depth,unsigned indent,int sort,int compact,int ascii,int default_str){
    if(depth>64)return 0;SOValue *v=so_get(ref);if(!v)return 0;
    switch(v->kind){
    case PY3_SOBJ_NONE:return so_bs(b,"null");case PY3_SOBJ_BOOL:return so_bs(b,v->num?"true":"false");case PY3_SOBJ_INT:return so_bnum(b,v->num);case PY3_SOBJ_BIGINT:return so_bs(b,v->text);case PY3_SOBJ_STR:return so_quote_opt(b,v->text,ascii);
    case PY3_SOBJ_PATH:case PY3_SOBJ_EXC:return default_str&&(v->kind!=PY3_SOBJ_EXC||so_message_size(v)==strlen(v->text))&&so_quote_opt(b,v->text,ascii);
    case PY3_SOBJ_LIST:case PY3_SOBJ_TUPLE:case PY3_SOBJ_DICT:{int dict=v->kind==PY3_SOBJ_DICT;SOPair *items=v->items,*copy=NULL;int ok=0;
        if(dict){for(size_t i=0;i<v->count;i++)if(so_get(items[i].k)->kind!=PY3_SOBJ_STR)return 0;
            if(sort&&v->count){copy=malloc(v->count*sizeof(*copy));if(!copy)return 0;memcpy(copy,items,v->count*sizeof(*copy));qsort(copy,v->count,sizeof(*copy),so_keycmp);items=copy;}}
        if(!so_bc(b,dict?'{':'['))goto done;
        for(size_t i=0;i<v->count;i++){if(i&&!so_bs(b,indent||compact?",":", "))goto done;
            if(indent&&!so_indent(b,depth+1,indent))goto done;
            if(dict&&(!so_quote_opt(b,so_get(items[i].k)->text,ascii)||!so_bs(b,compact?":":": ")))goto done;
            if(!so_json_emit_opts(b,items[i].v,depth+1,indent,sort,compact,ascii,default_str))goto done;
        }
        if(indent&&v->count&&!so_indent(b,depth,indent))goto done;
        ok=so_bc(b,dict?'}':']');done:free(copy);return ok;}
    default:return 0;
    }
}
static inline int so_json_emit(SOBuf *b,SORef ref,unsigned depth,unsigned indent,int sort,int compact){return so_json_emit_opts(b,ref,depth,indent,sort,compact,1,0);}
typedef struct {const char *start,*p;const char *message;int unsupported;} SOParse;
static inline void so_ws(SOParse *p){while(*p->p==' '||*p->p=='\t'||*p->p=='\r'||*p->p=='\n')p->p++;}
static inline SORef so_parse_error(SOParse *p,const char *m){if(!p->message)p->message=m;return 0;}
static inline int so_hex(int c){if(c>='0'&&c<='9')return c-'0';if(c>='a'&&c<='f')return c-'a'+10;if(c>='A'&&c<='F')return c-'A'+10;return -1;}
/* JSON's supported text domain is Unicode scalar values in UTF-8.
 * Keep escaped NUL length-bearing; never truncate a document or string. */
static inline int so_json_hex4(SOParse *p,uint32_t *out){
    const char *pos=p->p-1;uint32_t u=0;
    for(int i=0;i<4;i++){int h=so_hex((unsigned char)*p->p);if(h<0){p->p=pos;so_parse_error(p,"Invalid \\uXXXX escape");return 0;}u=u*16+(unsigned)h;p->p++;}
    *out=u;return 1;
}
static inline int so_json_utf8(SOBuf *b,uint32_t u){
    unsigned char t[4];size_t n;
    if(u<0x80){t[0]=(unsigned char)u;n=1;}
    else if(u<0x800){t[0]=0xc0|(u>>6);t[1]=0x80|(u&63);n=2;}
    else if(u<0x10000){t[0]=0xe0|(u>>12);t[1]=0x80|((u>>6)&63);t[2]=0x80|(u&63);n=3;}
    else{t[0]=0xf0|(u>>18);t[1]=0x80|((u>>12)&63);t[2]=0x80|((u>>6)&63);t[3]=0x80|(u&63);n=4;}
    return so_buf(b,(const char*)t,n);
}
/* Unicode 15.1.0 canonical normalization tables. Generated from CPython
 * unicodedata 15.1.0: canonical decompositions, nonzero combining classes,
 * and two-codepoint compositions accepted by NFC (exclusions omitted).
 * Hangul is handled algorithmically. No compatibility decomposition.
 * Native text is restricted to Unicode scalar values. The data version is
 * pinned independently of host locale and installed Python version. */
static const struct { uint32_t cp,a,b; } so_nfc_decomp[]={
    {0xc0,0x41,0x300},{0xc1,0x41,0x301},{0xc2,0x41,0x302},{0xc3,0x41,0x303},{0xc4,0x41,0x308},
    {0xc5,0x41,0x30a},{0xc7,0x43,0x327},{0xc8,0x45,0x300},{0xc9,0x45,0x301},{0xca,0x45,0x302},
    {0xcb,0x45,0x308},{0xcc,0x49,0x300},{0xcd,0x49,0x301},{0xce,0x49,0x302},{0xcf,0x49,0x308},
    {0xd1,0x4e,0x303},{0xd2,0x4f,0x300},{0xd3,0x4f,0x301},{0xd4,0x4f,0x302},{0xd5,0x4f,0x303},
    {0xd6,0x4f,0x308},{0xd9,0x55,0x300},{0xda,0x55,0x301},{0xdb,0x55,0x302},{0xdc,0x55,0x308},
    {0xdd,0x59,0x301},{0xe0,0x61,0x300},{0xe1,0x61,0x301},{0xe2,0x61,0x302},{0xe3,0x61,0x303},
    {0xe4,0x61,0x308},{0xe5,0x61,0x30a},{0xe7,0x63,0x327},{0xe8,0x65,0x300},{0xe9,0x65,0x301},
    {0xea,0x65,0x302},{0xeb,0x65,0x308},{0xec,0x69,0x300},{0xed,0x69,0x301},{0xee,0x69,0x302},
    {0xef,0x69,0x308},{0xf1,0x6e,0x303},{0xf2,0x6f,0x300},{0xf3,0x6f,0x301},{0xf4,0x6f,0x302},
    {0xf5,0x6f,0x303},{0xf6,0x6f,0x308},{0xf9,0x75,0x300},{0xfa,0x75,0x301},{0xfb,0x75,0x302},
    {0xfc,0x75,0x308},{0xfd,0x79,0x301},{0xff,0x79,0x308},{0x100,0x41,0x304},{0x101,0x61,0x304},
    {0x102,0x41,0x306},{0x103,0x61,0x306},{0x104,0x41,0x328},{0x105,0x61,0x328},{0x106,0x43,0x301},
    {0x107,0x63,0x301},{0x108,0x43,0x302},{0x109,0x63,0x302},{0x10a,0x43,0x307},{0x10b,0x63,0x307},
    {0x10c,0x43,0x30c},{0x10d,0x63,0x30c},{0x10e,0x44,0x30c},{0x10f,0x64,0x30c},{0x112,0x45,0x304},
    {0x113,0x65,0x304},{0x114,0x45,0x306},{0x115,0x65,0x306},{0x116,0x45,0x307},{0x117,0x65,0x307},
    {0x118,0x45,0x328},{0x119,0x65,0x328},{0x11a,0x45,0x30c},{0x11b,0x65,0x30c},{0x11c,0x47,0x302},
    {0x11d,0x67,0x302},{0x11e,0x47,0x306},{0x11f,0x67,0x306},{0x120,0x47,0x307},{0x121,0x67,0x307},
    {0x122,0x47,0x327},{0x123,0x67,0x327},{0x124,0x48,0x302},{0x125,0x68,0x302},{0x128,0x49,0x303},
    {0x129,0x69,0x303},{0x12a,0x49,0x304},{0x12b,0x69,0x304},{0x12c,0x49,0x306},{0x12d,0x69,0x306},
    {0x12e,0x49,0x328},{0x12f,0x69,0x328},{0x130,0x49,0x307},{0x134,0x4a,0x302},{0x135,0x6a,0x302},
    {0x136,0x4b,0x327},{0x137,0x6b,0x327},{0x139,0x4c,0x301},{0x13a,0x6c,0x301},{0x13b,0x4c,0x327},
    {0x13c,0x6c,0x327},{0x13d,0x4c,0x30c},{0x13e,0x6c,0x30c},{0x143,0x4e,0x301},{0x144,0x6e,0x301},
    {0x145,0x4e,0x327},{0x146,0x6e,0x327},{0x147,0x4e,0x30c},{0x148,0x6e,0x30c},{0x14c,0x4f,0x304},
    {0x14d,0x6f,0x304},{0x14e,0x4f,0x306},{0x14f,0x6f,0x306},{0x150,0x4f,0x30b},{0x151,0x6f,0x30b},
    {0x154,0x52,0x301},{0x155,0x72,0x301},{0x156,0x52,0x327},{0x157,0x72,0x327},{0x158,0x52,0x30c},
    {0x159,0x72,0x30c},{0x15a,0x53,0x301},{0x15b,0x73,0x301},{0x15c,0x53,0x302},{0x15d,0x73,0x302},
    {0x15e,0x53,0x327},{0x15f,0x73,0x327},{0x160,0x53,0x30c},{0x161,0x73,0x30c},{0x162,0x54,0x327},
    {0x163,0x74,0x327},{0x164,0x54,0x30c},{0x165,0x74,0x30c},{0x168,0x55,0x303},{0x169,0x75,0x303},
    {0x16a,0x55,0x304},{0x16b,0x75,0x304},{0x16c,0x55,0x306},{0x16d,0x75,0x306},{0x16e,0x55,0x30a},
    {0x16f,0x75,0x30a},{0x170,0x55,0x30b},{0x171,0x75,0x30b},{0x172,0x55,0x328},{0x173,0x75,0x328},
    {0x174,0x57,0x302},{0x175,0x77,0x302},{0x176,0x59,0x302},{0x177,0x79,0x302},{0x178,0x59,0x308},
    {0x179,0x5a,0x301},{0x17a,0x7a,0x301},{0x17b,0x5a,0x307},{0x17c,0x7a,0x307},{0x17d,0x5a,0x30c},
    {0x17e,0x7a,0x30c},{0x1a0,0x4f,0x31b},{0x1a1,0x6f,0x31b},{0x1af,0x55,0x31b},{0x1b0,0x75,0x31b},
    {0x1cd,0x41,0x30c},{0x1ce,0x61,0x30c},{0x1cf,0x49,0x30c},{0x1d0,0x69,0x30c},{0x1d1,0x4f,0x30c},
    {0x1d2,0x6f,0x30c},{0x1d3,0x55,0x30c},{0x1d4,0x75,0x30c},{0x1d5,0xdc,0x304},{0x1d6,0xfc,0x304},
    {0x1d7,0xdc,0x301},{0x1d8,0xfc,0x301},{0x1d9,0xdc,0x30c},{0x1da,0xfc,0x30c},{0x1db,0xdc,0x300},
    {0x1dc,0xfc,0x300},{0x1de,0xc4,0x304},{0x1df,0xe4,0x304},{0x1e0,0x226,0x304},{0x1e1,0x227,0x304},
    {0x1e2,0xc6,0x304},{0x1e3,0xe6,0x304},{0x1e6,0x47,0x30c},{0x1e7,0x67,0x30c},{0x1e8,0x4b,0x30c},
    {0x1e9,0x6b,0x30c},{0x1ea,0x4f,0x328},{0x1eb,0x6f,0x328},{0x1ec,0x1ea,0x304},{0x1ed,0x1eb,0x304},
    {0x1ee,0x1b7,0x30c},{0x1ef,0x292,0x30c},{0x1f0,0x6a,0x30c},{0x1f4,0x47,0x301},{0x1f5,0x67,0x301},
    {0x1f8,0x4e,0x300},{0x1f9,0x6e,0x300},{0x1fa,0xc5,0x301},{0x1fb,0xe5,0x301},{0x1fc,0xc6,0x301},
    {0x1fd,0xe6,0x301},{0x1fe,0xd8,0x301},{0x1ff,0xf8,0x301},{0x200,0x41,0x30f},{0x201,0x61,0x30f},
    {0x202,0x41,0x311},{0x203,0x61,0x311},{0x204,0x45,0x30f},{0x205,0x65,0x30f},{0x206,0x45,0x311},
    {0x207,0x65,0x311},{0x208,0x49,0x30f},{0x209,0x69,0x30f},{0x20a,0x49,0x311},{0x20b,0x69,0x311},
    {0x20c,0x4f,0x30f},{0x20d,0x6f,0x30f},{0x20e,0x4f,0x311},{0x20f,0x6f,0x311},{0x210,0x52,0x30f},
    {0x211,0x72,0x30f},{0x212,0x52,0x311},{0x213,0x72,0x311},{0x214,0x55,0x30f},{0x215,0x75,0x30f},
    {0x216,0x55,0x311},{0x217,0x75,0x311},{0x218,0x53,0x326},{0x219,0x73,0x326},{0x21a,0x54,0x326},
    {0x21b,0x74,0x326},{0x21e,0x48,0x30c},{0x21f,0x68,0x30c},{0x226,0x41,0x307},{0x227,0x61,0x307},
    {0x228,0x45,0x327},{0x229,0x65,0x327},{0x22a,0xd6,0x304},{0x22b,0xf6,0x304},{0x22c,0xd5,0x304},
    {0x22d,0xf5,0x304},{0x22e,0x4f,0x307},{0x22f,0x6f,0x307},{0x230,0x22e,0x304},{0x231,0x22f,0x304},
    {0x232,0x59,0x304},{0x233,0x79,0x304},{0x340,0x300,0x0},{0x341,0x301,0x0},{0x343,0x313,0x0},
    {0x344,0x308,0x301},{0x374,0x2b9,0x0},{0x37e,0x3b,0x0},{0x385,0xa8,0x301},{0x386,0x391,0x301},
    {0x387,0xb7,0x0},{0x388,0x395,0x301},{0x389,0x397,0x301},{0x38a,0x399,0x301},{0x38c,0x39f,0x301},
    {0x38e,0x3a5,0x301},{0x38f,0x3a9,0x301},{0x390,0x3ca,0x301},{0x3aa,0x399,0x308},{0x3ab,0x3a5,0x308},
    {0x3ac,0x3b1,0x301},{0x3ad,0x3b5,0x301},{0x3ae,0x3b7,0x301},{0x3af,0x3b9,0x301},{0x3b0,0x3cb,0x301},
    {0x3ca,0x3b9,0x308},{0x3cb,0x3c5,0x308},{0x3cc,0x3bf,0x301},{0x3cd,0x3c5,0x301},{0x3ce,0x3c9,0x301},
    {0x3d3,0x3d2,0x301},{0x3d4,0x3d2,0x308},{0x400,0x415,0x300},{0x401,0x415,0x308},{0x403,0x413,0x301},
    {0x407,0x406,0x308},{0x40c,0x41a,0x301},{0x40d,0x418,0x300},{0x40e,0x423,0x306},{0x419,0x418,0x306},
    {0x439,0x438,0x306},{0x450,0x435,0x300},{0x451,0x435,0x308},{0x453,0x433,0x301},{0x457,0x456,0x308},
    {0x45c,0x43a,0x301},{0x45d,0x438,0x300},{0x45e,0x443,0x306},{0x476,0x474,0x30f},{0x477,0x475,0x30f},
    {0x4c1,0x416,0x306},{0x4c2,0x436,0x306},{0x4d0,0x410,0x306},{0x4d1,0x430,0x306},{0x4d2,0x410,0x308},
    {0x4d3,0x430,0x308},{0x4d6,0x415,0x306},{0x4d7,0x435,0x306},{0x4da,0x4d8,0x308},{0x4db,0x4d9,0x308},
    {0x4dc,0x416,0x308},{0x4dd,0x436,0x308},{0x4de,0x417,0x308},{0x4df,0x437,0x308},{0x4e2,0x418,0x304},
    {0x4e3,0x438,0x304},{0x4e4,0x418,0x308},{0x4e5,0x438,0x308},{0x4e6,0x41e,0x308},{0x4e7,0x43e,0x308},
    {0x4ea,0x4e8,0x308},{0x4eb,0x4e9,0x308},{0x4ec,0x42d,0x308},{0x4ed,0x44d,0x308},{0x4ee,0x423,0x304},
    {0x4ef,0x443,0x304},{0x4f0,0x423,0x308},{0x4f1,0x443,0x308},{0x4f2,0x423,0x30b},{0x4f3,0x443,0x30b},
    {0x4f4,0x427,0x308},{0x4f5,0x447,0x308},{0x4f8,0x42b,0x308},{0x4f9,0x44b,0x308},{0x622,0x627,0x653},
    {0x623,0x627,0x654},{0x624,0x648,0x654},{0x625,0x627,0x655},{0x626,0x64a,0x654},{0x6c0,0x6d5,0x654},
    {0x6c2,0x6c1,0x654},{0x6d3,0x6d2,0x654},{0x929,0x928,0x93c},{0x931,0x930,0x93c},{0x934,0x933,0x93c},
    {0x958,0x915,0x93c},{0x959,0x916,0x93c},{0x95a,0x917,0x93c},{0x95b,0x91c,0x93c},{0x95c,0x921,0x93c},
    {0x95d,0x922,0x93c},{0x95e,0x92b,0x93c},{0x95f,0x92f,0x93c},{0x9cb,0x9c7,0x9be},{0x9cc,0x9c7,0x9d7},
    {0x9dc,0x9a1,0x9bc},{0x9dd,0x9a2,0x9bc},{0x9df,0x9af,0x9bc},{0xa33,0xa32,0xa3c},{0xa36,0xa38,0xa3c},
    {0xa59,0xa16,0xa3c},{0xa5a,0xa17,0xa3c},{0xa5b,0xa1c,0xa3c},{0xa5e,0xa2b,0xa3c},{0xb48,0xb47,0xb56},
    {0xb4b,0xb47,0xb3e},{0xb4c,0xb47,0xb57},{0xb5c,0xb21,0xb3c},{0xb5d,0xb22,0xb3c},{0xb94,0xb92,0xbd7},
    {0xbca,0xbc6,0xbbe},{0xbcb,0xbc7,0xbbe},{0xbcc,0xbc6,0xbd7},{0xc48,0xc46,0xc56},{0xcc0,0xcbf,0xcd5},
    {0xcc7,0xcc6,0xcd5},{0xcc8,0xcc6,0xcd6},{0xcca,0xcc6,0xcc2},{0xccb,0xcca,0xcd5},{0xd4a,0xd46,0xd3e},
    {0xd4b,0xd47,0xd3e},{0xd4c,0xd46,0xd57},{0xdda,0xdd9,0xdca},{0xddc,0xdd9,0xdcf},{0xddd,0xddc,0xdca},
    {0xdde,0xdd9,0xddf},{0xf43,0xf42,0xfb7},{0xf4d,0xf4c,0xfb7},{0xf52,0xf51,0xfb7},{0xf57,0xf56,0xfb7},
    {0xf5c,0xf5b,0xfb7},{0xf69,0xf40,0xfb5},{0xf73,0xf71,0xf72},{0xf75,0xf71,0xf74},{0xf76,0xfb2,0xf80},
    {0xf78,0xfb3,0xf80},{0xf81,0xf71,0xf80},{0xf93,0xf92,0xfb7},{0xf9d,0xf9c,0xfb7},{0xfa2,0xfa1,0xfb7},
    {0xfa7,0xfa6,0xfb7},{0xfac,0xfab,0xfb7},{0xfb9,0xf90,0xfb5},{0x1026,0x1025,0x102e},{0x1b06,0x1b05,0x1b35},
    {0x1b08,0x1b07,0x1b35},{0x1b0a,0x1b09,0x1b35},{0x1b0c,0x1b0b,0x1b35},{0x1b0e,0x1b0d,0x1b35},{0x1b12,0x1b11,0x1b35},
    {0x1b3b,0x1b3a,0x1b35},{0x1b3d,0x1b3c,0x1b35},{0x1b40,0x1b3e,0x1b35},{0x1b41,0x1b3f,0x1b35},{0x1b43,0x1b42,0x1b35},
    {0x1e00,0x41,0x325},{0x1e01,0x61,0x325},{0x1e02,0x42,0x307},{0x1e03,0x62,0x307},{0x1e04,0x42,0x323},
    {0x1e05,0x62,0x323},{0x1e06,0x42,0x331},{0x1e07,0x62,0x331},{0x1e08,0xc7,0x301},{0x1e09,0xe7,0x301},
    {0x1e0a,0x44,0x307},{0x1e0b,0x64,0x307},{0x1e0c,0x44,0x323},{0x1e0d,0x64,0x323},{0x1e0e,0x44,0x331},
    {0x1e0f,0x64,0x331},{0x1e10,0x44,0x327},{0x1e11,0x64,0x327},{0x1e12,0x44,0x32d},{0x1e13,0x64,0x32d},
    {0x1e14,0x112,0x300},{0x1e15,0x113,0x300},{0x1e16,0x112,0x301},{0x1e17,0x113,0x301},{0x1e18,0x45,0x32d},
    {0x1e19,0x65,0x32d},{0x1e1a,0x45,0x330},{0x1e1b,0x65,0x330},{0x1e1c,0x228,0x306},{0x1e1d,0x229,0x306},
    {0x1e1e,0x46,0x307},{0x1e1f,0x66,0x307},{0x1e20,0x47,0x304},{0x1e21,0x67,0x304},{0x1e22,0x48,0x307},
    {0x1e23,0x68,0x307},{0x1e24,0x48,0x323},{0x1e25,0x68,0x323},{0x1e26,0x48,0x308},{0x1e27,0x68,0x308},
    {0x1e28,0x48,0x327},{0x1e29,0x68,0x327},{0x1e2a,0x48,0x32e},{0x1e2b,0x68,0x32e},{0x1e2c,0x49,0x330},
    {0x1e2d,0x69,0x330},{0x1e2e,0xcf,0x301},{0x1e2f,0xef,0x301},{0x1e30,0x4b,0x301},{0x1e31,0x6b,0x301},
    {0x1e32,0x4b,0x323},{0x1e33,0x6b,0x323},{0x1e34,0x4b,0x331},{0x1e35,0x6b,0x331},{0x1e36,0x4c,0x323},
    {0x1e37,0x6c,0x323},{0x1e38,0x1e36,0x304},{0x1e39,0x1e37,0x304},{0x1e3a,0x4c,0x331},{0x1e3b,0x6c,0x331},
    {0x1e3c,0x4c,0x32d},{0x1e3d,0x6c,0x32d},{0x1e3e,0x4d,0x301},{0x1e3f,0x6d,0x301},{0x1e40,0x4d,0x307},
    {0x1e41,0x6d,0x307},{0x1e42,0x4d,0x323},{0x1e43,0x6d,0x323},{0x1e44,0x4e,0x307},{0x1e45,0x6e,0x307},
    {0x1e46,0x4e,0x323},{0x1e47,0x6e,0x323},{0x1e48,0x4e,0x331},{0x1e49,0x6e,0x331},{0x1e4a,0x4e,0x32d},
    {0x1e4b,0x6e,0x32d},{0x1e4c,0xd5,0x301},{0x1e4d,0xf5,0x301},{0x1e4e,0xd5,0x308},{0x1e4f,0xf5,0x308},
    {0x1e50,0x14c,0x300},{0x1e51,0x14d,0x300},{0x1e52,0x14c,0x301},{0x1e53,0x14d,0x301},{0x1e54,0x50,0x301},
    {0x1e55,0x70,0x301},{0x1e56,0x50,0x307},{0x1e57,0x70,0x307},{0x1e58,0x52,0x307},{0x1e59,0x72,0x307},
    {0x1e5a,0x52,0x323},{0x1e5b,0x72,0x323},{0x1e5c,0x1e5a,0x304},{0x1e5d,0x1e5b,0x304},{0x1e5e,0x52,0x331},
    {0x1e5f,0x72,0x331},{0x1e60,0x53,0x307},{0x1e61,0x73,0x307},{0x1e62,0x53,0x323},{0x1e63,0x73,0x323},
    {0x1e64,0x15a,0x307},{0x1e65,0x15b,0x307},{0x1e66,0x160,0x307},{0x1e67,0x161,0x307},{0x1e68,0x1e62,0x307},
    {0x1e69,0x1e63,0x307},{0x1e6a,0x54,0x307},{0x1e6b,0x74,0x307},{0x1e6c,0x54,0x323},{0x1e6d,0x74,0x323},
    {0x1e6e,0x54,0x331},{0x1e6f,0x74,0x331},{0x1e70,0x54,0x32d},{0x1e71,0x74,0x32d},{0x1e72,0x55,0x324},
    {0x1e73,0x75,0x324},{0x1e74,0x55,0x330},{0x1e75,0x75,0x330},{0x1e76,0x55,0x32d},{0x1e77,0x75,0x32d},
    {0x1e78,0x168,0x301},{0x1e79,0x169,0x301},{0x1e7a,0x16a,0x308},{0x1e7b,0x16b,0x308},{0x1e7c,0x56,0x303},
    {0x1e7d,0x76,0x303},{0x1e7e,0x56,0x323},{0x1e7f,0x76,0x323},{0x1e80,0x57,0x300},{0x1e81,0x77,0x300},
    {0x1e82,0x57,0x301},{0x1e83,0x77,0x301},{0x1e84,0x57,0x308},{0x1e85,0x77,0x308},{0x1e86,0x57,0x307},
    {0x1e87,0x77,0x307},{0x1e88,0x57,0x323},{0x1e89,0x77,0x323},{0x1e8a,0x58,0x307},{0x1e8b,0x78,0x307},
    {0x1e8c,0x58,0x308},{0x1e8d,0x78,0x308},{0x1e8e,0x59,0x307},{0x1e8f,0x79,0x307},{0x1e90,0x5a,0x302},
    {0x1e91,0x7a,0x302},{0x1e92,0x5a,0x323},{0x1e93,0x7a,0x323},{0x1e94,0x5a,0x331},{0x1e95,0x7a,0x331},
    {0x1e96,0x68,0x331},{0x1e97,0x74,0x308},{0x1e98,0x77,0x30a},{0x1e99,0x79,0x30a},{0x1e9b,0x17f,0x307},
    {0x1ea0,0x41,0x323},{0x1ea1,0x61,0x323},{0x1ea2,0x41,0x309},{0x1ea3,0x61,0x309},{0x1ea4,0xc2,0x301},
    {0x1ea5,0xe2,0x301},{0x1ea6,0xc2,0x300},{0x1ea7,0xe2,0x300},{0x1ea8,0xc2,0x309},{0x1ea9,0xe2,0x309},
    {0x1eaa,0xc2,0x303},{0x1eab,0xe2,0x303},{0x1eac,0x1ea0,0x302},{0x1ead,0x1ea1,0x302},{0x1eae,0x102,0x301},
    {0x1eaf,0x103,0x301},{0x1eb0,0x102,0x300},{0x1eb1,0x103,0x300},{0x1eb2,0x102,0x309},{0x1eb3,0x103,0x309},
    {0x1eb4,0x102,0x303},{0x1eb5,0x103,0x303},{0x1eb6,0x1ea0,0x306},{0x1eb7,0x1ea1,0x306},{0x1eb8,0x45,0x323},
    {0x1eb9,0x65,0x323},{0x1eba,0x45,0x309},{0x1ebb,0x65,0x309},{0x1ebc,0x45,0x303},{0x1ebd,0x65,0x303},
    {0x1ebe,0xca,0x301},{0x1ebf,0xea,0x301},{0x1ec0,0xca,0x300},{0x1ec1,0xea,0x300},{0x1ec2,0xca,0x309},
    {0x1ec3,0xea,0x309},{0x1ec4,0xca,0x303},{0x1ec5,0xea,0x303},{0x1ec6,0x1eb8,0x302},{0x1ec7,0x1eb9,0x302},
    {0x1ec8,0x49,0x309},{0x1ec9,0x69,0x309},{0x1eca,0x49,0x323},{0x1ecb,0x69,0x323},{0x1ecc,0x4f,0x323},
    {0x1ecd,0x6f,0x323},{0x1ece,0x4f,0x309},{0x1ecf,0x6f,0x309},{0x1ed0,0xd4,0x301},{0x1ed1,0xf4,0x301},
    {0x1ed2,0xd4,0x300},{0x1ed3,0xf4,0x300},{0x1ed4,0xd4,0x309},{0x1ed5,0xf4,0x309},{0x1ed6,0xd4,0x303},
    {0x1ed7,0xf4,0x303},{0x1ed8,0x1ecc,0x302},{0x1ed9,0x1ecd,0x302},{0x1eda,0x1a0,0x301},{0x1edb,0x1a1,0x301},
    {0x1edc,0x1a0,0x300},{0x1edd,0x1a1,0x300},{0x1ede,0x1a0,0x309},{0x1edf,0x1a1,0x309},{0x1ee0,0x1a0,0x303},
    {0x1ee1,0x1a1,0x303},{0x1ee2,0x1a0,0x323},{0x1ee3,0x1a1,0x323},{0x1ee4,0x55,0x323},{0x1ee5,0x75,0x323},
    {0x1ee6,0x55,0x309},{0x1ee7,0x75,0x309},{0x1ee8,0x1af,0x301},{0x1ee9,0x1b0,0x301},{0x1eea,0x1af,0x300},
    {0x1eeb,0x1b0,0x300},{0x1eec,0x1af,0x309},{0x1eed,0x1b0,0x309},{0x1eee,0x1af,0x303},{0x1eef,0x1b0,0x303},
    {0x1ef0,0x1af,0x323},{0x1ef1,0x1b0,0x323},{0x1ef2,0x59,0x300},{0x1ef3,0x79,0x300},{0x1ef4,0x59,0x323},
    {0x1ef5,0x79,0x323},{0x1ef6,0x59,0x309},{0x1ef7,0x79,0x309},{0x1ef8,0x59,0x303},{0x1ef9,0x79,0x303},
    {0x1f00,0x3b1,0x313},{0x1f01,0x3b1,0x314},{0x1f02,0x1f00,0x300},{0x1f03,0x1f01,0x300},{0x1f04,0x1f00,0x301},
    {0x1f05,0x1f01,0x301},{0x1f06,0x1f00,0x342},{0x1f07,0x1f01,0x342},{0x1f08,0x391,0x313},{0x1f09,0x391,0x314},
    {0x1f0a,0x1f08,0x300},{0x1f0b,0x1f09,0x300},{0x1f0c,0x1f08,0x301},{0x1f0d,0x1f09,0x301},{0x1f0e,0x1f08,0x342},
    {0x1f0f,0x1f09,0x342},{0x1f10,0x3b5,0x313},{0x1f11,0x3b5,0x314},{0x1f12,0x1f10,0x300},{0x1f13,0x1f11,0x300},
    {0x1f14,0x1f10,0x301},{0x1f15,0x1f11,0x301},{0x1f18,0x395,0x313},{0x1f19,0x395,0x314},{0x1f1a,0x1f18,0x300},
    {0x1f1b,0x1f19,0x300},{0x1f1c,0x1f18,0x301},{0x1f1d,0x1f19,0x301},{0x1f20,0x3b7,0x313},{0x1f21,0x3b7,0x314},
    {0x1f22,0x1f20,0x300},{0x1f23,0x1f21,0x300},{0x1f24,0x1f20,0x301},{0x1f25,0x1f21,0x301},{0x1f26,0x1f20,0x342},
    {0x1f27,0x1f21,0x342},{0x1f28,0x397,0x313},{0x1f29,0x397,0x314},{0x1f2a,0x1f28,0x300},{0x1f2b,0x1f29,0x300},
    {0x1f2c,0x1f28,0x301},{0x1f2d,0x1f29,0x301},{0x1f2e,0x1f28,0x342},{0x1f2f,0x1f29,0x342},{0x1f30,0x3b9,0x313},
    {0x1f31,0x3b9,0x314},{0x1f32,0x1f30,0x300},{0x1f33,0x1f31,0x300},{0x1f34,0x1f30,0x301},{0x1f35,0x1f31,0x301},
    {0x1f36,0x1f30,0x342},{0x1f37,0x1f31,0x342},{0x1f38,0x399,0x313},{0x1f39,0x399,0x314},{0x1f3a,0x1f38,0x300},
    {0x1f3b,0x1f39,0x300},{0x1f3c,0x1f38,0x301},{0x1f3d,0x1f39,0x301},{0x1f3e,0x1f38,0x342},{0x1f3f,0x1f39,0x342},
    {0x1f40,0x3bf,0x313},{0x1f41,0x3bf,0x314},{0x1f42,0x1f40,0x300},{0x1f43,0x1f41,0x300},{0x1f44,0x1f40,0x301},
    {0x1f45,0x1f41,0x301},{0x1f48,0x39f,0x313},{0x1f49,0x39f,0x314},{0x1f4a,0x1f48,0x300},{0x1f4b,0x1f49,0x300},
    {0x1f4c,0x1f48,0x301},{0x1f4d,0x1f49,0x301},{0x1f50,0x3c5,0x313},{0x1f51,0x3c5,0x314},{0x1f52,0x1f50,0x300},
    {0x1f53,0x1f51,0x300},{0x1f54,0x1f50,0x301},{0x1f55,0x1f51,0x301},{0x1f56,0x1f50,0x342},{0x1f57,0x1f51,0x342},
    {0x1f59,0x3a5,0x314},{0x1f5b,0x1f59,0x300},{0x1f5d,0x1f59,0x301},{0x1f5f,0x1f59,0x342},{0x1f60,0x3c9,0x313},
    {0x1f61,0x3c9,0x314},{0x1f62,0x1f60,0x300},{0x1f63,0x1f61,0x300},{0x1f64,0x1f60,0x301},{0x1f65,0x1f61,0x301},
    {0x1f66,0x1f60,0x342},{0x1f67,0x1f61,0x342},{0x1f68,0x3a9,0x313},{0x1f69,0x3a9,0x314},{0x1f6a,0x1f68,0x300},
    {0x1f6b,0x1f69,0x300},{0x1f6c,0x1f68,0x301},{0x1f6d,0x1f69,0x301},{0x1f6e,0x1f68,0x342},{0x1f6f,0x1f69,0x342},
    {0x1f70,0x3b1,0x300},{0x1f71,0x3ac,0x0},{0x1f72,0x3b5,0x300},{0x1f73,0x3ad,0x0},{0x1f74,0x3b7,0x300},
    {0x1f75,0x3ae,0x0},{0x1f76,0x3b9,0x300},{0x1f77,0x3af,0x0},{0x1f78,0x3bf,0x300},{0x1f79,0x3cc,0x0},
    {0x1f7a,0x3c5,0x300},{0x1f7b,0x3cd,0x0},{0x1f7c,0x3c9,0x300},{0x1f7d,0x3ce,0x0},{0x1f80,0x1f00,0x345},
    {0x1f81,0x1f01,0x345},{0x1f82,0x1f02,0x345},{0x1f83,0x1f03,0x345},{0x1f84,0x1f04,0x345},{0x1f85,0x1f05,0x345},
    {0x1f86,0x1f06,0x345},{0x1f87,0x1f07,0x345},{0x1f88,0x1f08,0x345},{0x1f89,0x1f09,0x345},{0x1f8a,0x1f0a,0x345},
    {0x1f8b,0x1f0b,0x345},{0x1f8c,0x1f0c,0x345},{0x1f8d,0x1f0d,0x345},{0x1f8e,0x1f0e,0x345},{0x1f8f,0x1f0f,0x345},
    {0x1f90,0x1f20,0x345},{0x1f91,0x1f21,0x345},{0x1f92,0x1f22,0x345},{0x1f93,0x1f23,0x345},{0x1f94,0x1f24,0x345},
    {0x1f95,0x1f25,0x345},{0x1f96,0x1f26,0x345},{0x1f97,0x1f27,0x345},{0x1f98,0x1f28,0x345},{0x1f99,0x1f29,0x345},
    {0x1f9a,0x1f2a,0x345},{0x1f9b,0x1f2b,0x345},{0x1f9c,0x1f2c,0x345},{0x1f9d,0x1f2d,0x345},{0x1f9e,0x1f2e,0x345},
    {0x1f9f,0x1f2f,0x345},{0x1fa0,0x1f60,0x345},{0x1fa1,0x1f61,0x345},{0x1fa2,0x1f62,0x345},{0x1fa3,0x1f63,0x345},
    {0x1fa4,0x1f64,0x345},{0x1fa5,0x1f65,0x345},{0x1fa6,0x1f66,0x345},{0x1fa7,0x1f67,0x345},{0x1fa8,0x1f68,0x345},
    {0x1fa9,0x1f69,0x345},{0x1faa,0x1f6a,0x345},{0x1fab,0x1f6b,0x345},{0x1fac,0x1f6c,0x345},{0x1fad,0x1f6d,0x345},
    {0x1fae,0x1f6e,0x345},{0x1faf,0x1f6f,0x345},{0x1fb0,0x3b1,0x306},{0x1fb1,0x3b1,0x304},{0x1fb2,0x1f70,0x345},
    {0x1fb3,0x3b1,0x345},{0x1fb4,0x3ac,0x345},{0x1fb6,0x3b1,0x342},{0x1fb7,0x1fb6,0x345},{0x1fb8,0x391,0x306},
    {0x1fb9,0x391,0x304},{0x1fba,0x391,0x300},{0x1fbb,0x386,0x0},{0x1fbc,0x391,0x345},{0x1fbe,0x3b9,0x0},
    {0x1fc1,0xa8,0x342},{0x1fc2,0x1f74,0x345},{0x1fc3,0x3b7,0x345},{0x1fc4,0x3ae,0x345},{0x1fc6,0x3b7,0x342},
    {0x1fc7,0x1fc6,0x345},{0x1fc8,0x395,0x300},{0x1fc9,0x388,0x0},{0x1fca,0x397,0x300},{0x1fcb,0x389,0x0},
    {0x1fcc,0x397,0x345},{0x1fcd,0x1fbf,0x300},{0x1fce,0x1fbf,0x301},{0x1fcf,0x1fbf,0x342},{0x1fd0,0x3b9,0x306},
    {0x1fd1,0x3b9,0x304},{0x1fd2,0x3ca,0x300},{0x1fd3,0x390,0x0},{0x1fd6,0x3b9,0x342},{0x1fd7,0x3ca,0x342},
    {0x1fd8,0x399,0x306},{0x1fd9,0x399,0x304},{0x1fda,0x399,0x300},{0x1fdb,0x38a,0x0},{0x1fdd,0x1ffe,0x300},
    {0x1fde,0x1ffe,0x301},{0x1fdf,0x1ffe,0x342},{0x1fe0,0x3c5,0x306},{0x1fe1,0x3c5,0x304},{0x1fe2,0x3cb,0x300},
    {0x1fe3,0x3b0,0x0},{0x1fe4,0x3c1,0x313},{0x1fe5,0x3c1,0x314},{0x1fe6,0x3c5,0x342},{0x1fe7,0x3cb,0x342},
    {0x1fe8,0x3a5,0x306},{0x1fe9,0x3a5,0x304},{0x1fea,0x3a5,0x300},{0x1feb,0x38e,0x0},{0x1fec,0x3a1,0x314},
    {0x1fed,0xa8,0x300},{0x1fee,0x385,0x0},{0x1fef,0x60,0x0},{0x1ff2,0x1f7c,0x345},{0x1ff3,0x3c9,0x345},
    {0x1ff4,0x3ce,0x345},{0x1ff6,0x3c9,0x342},{0x1ff7,0x1ff6,0x345},{0x1ff8,0x39f,0x300},{0x1ff9,0x38c,0x0},
    {0x1ffa,0x3a9,0x300},{0x1ffb,0x38f,0x0},{0x1ffc,0x3a9,0x345},{0x1ffd,0xb4,0x0},{0x2000,0x2002,0x0},
    {0x2001,0x2003,0x0},{0x2126,0x3a9,0x0},{0x212a,0x4b,0x0},{0x212b,0xc5,0x0},{0x219a,0x2190,0x338},
    {0x219b,0x2192,0x338},{0x21ae,0x2194,0x338},{0x21cd,0x21d0,0x338},{0x21ce,0x21d4,0x338},{0x21cf,0x21d2,0x338},
    {0x2204,0x2203,0x338},{0x2209,0x2208,0x338},{0x220c,0x220b,0x338},{0x2224,0x2223,0x338},{0x2226,0x2225,0x338},
    {0x2241,0x223c,0x338},{0x2244,0x2243,0x338},{0x2247,0x2245,0x338},{0x2249,0x2248,0x338},{0x2260,0x3d,0x338},
    {0x2262,0x2261,0x338},{0x226d,0x224d,0x338},{0x226e,0x3c,0x338},{0x226f,0x3e,0x338},{0x2270,0x2264,0x338},
    {0x2271,0x2265,0x338},{0x2274,0x2272,0x338},{0x2275,0x2273,0x338},{0x2278,0x2276,0x338},{0x2279,0x2277,0x338},
    {0x2280,0x227a,0x338},{0x2281,0x227b,0x338},{0x2284,0x2282,0x338},{0x2285,0x2283,0x338},{0x2288,0x2286,0x338},
    {0x2289,0x2287,0x338},{0x22ac,0x22a2,0x338},{0x22ad,0x22a8,0x338},{0x22ae,0x22a9,0x338},{0x22af,0x22ab,0x338},
    {0x22e0,0x227c,0x338},{0x22e1,0x227d,0x338},{0x22e2,0x2291,0x338},{0x22e3,0x2292,0x338},{0x22ea,0x22b2,0x338},
    {0x22eb,0x22b3,0x338},{0x22ec,0x22b4,0x338},{0x22ed,0x22b5,0x338},{0x2329,0x3008,0x0},{0x232a,0x3009,0x0},
    {0x2adc,0x2add,0x338},{0x304c,0x304b,0x3099},{0x304e,0x304d,0x3099},{0x3050,0x304f,0x3099},{0x3052,0x3051,0x3099},
    {0x3054,0x3053,0x3099},{0x3056,0x3055,0x3099},{0x3058,0x3057,0x3099},{0x305a,0x3059,0x3099},{0x305c,0x305b,0x3099},
    {0x305e,0x305d,0x3099},{0x3060,0x305f,0x3099},{0x3062,0x3061,0x3099},{0x3065,0x3064,0x3099},{0x3067,0x3066,0x3099},
    {0x3069,0x3068,0x3099},{0x3070,0x306f,0x3099},{0x3071,0x306f,0x309a},{0x3073,0x3072,0x3099},{0x3074,0x3072,0x309a},
    {0x3076,0x3075,0x3099},{0x3077,0x3075,0x309a},{0x3079,0x3078,0x3099},{0x307a,0x3078,0x309a},{0x307c,0x307b,0x3099},
    {0x307d,0x307b,0x309a},{0x3094,0x3046,0x3099},{0x309e,0x309d,0x3099},{0x30ac,0x30ab,0x3099},{0x30ae,0x30ad,0x3099},
    {0x30b0,0x30af,0x3099},{0x30b2,0x30b1,0x3099},{0x30b4,0x30b3,0x3099},{0x30b6,0x30b5,0x3099},{0x30b8,0x30b7,0x3099},
    {0x30ba,0x30b9,0x3099},{0x30bc,0x30bb,0x3099},{0x30be,0x30bd,0x3099},{0x30c0,0x30bf,0x3099},{0x30c2,0x30c1,0x3099},
    {0x30c5,0x30c4,0x3099},{0x30c7,0x30c6,0x3099},{0x30c9,0x30c8,0x3099},{0x30d0,0x30cf,0x3099},{0x30d1,0x30cf,0x309a},
    {0x30d3,0x30d2,0x3099},{0x30d4,0x30d2,0x309a},{0x30d6,0x30d5,0x3099},{0x30d7,0x30d5,0x309a},{0x30d9,0x30d8,0x3099},
    {0x30da,0x30d8,0x309a},{0x30dc,0x30db,0x3099},{0x30dd,0x30db,0x309a},{0x30f4,0x30a6,0x3099},{0x30f7,0x30ef,0x3099},
    {0x30f8,0x30f0,0x3099},{0x30f9,0x30f1,0x3099},{0x30fa,0x30f2,0x3099},{0x30fe,0x30fd,0x3099},{0xf900,0x8c48,0x0},
    {0xf901,0x66f4,0x0},{0xf902,0x8eca,0x0},{0xf903,0x8cc8,0x0},{0xf904,0x6ed1,0x0},{0xf905,0x4e32,0x0},
    {0xf906,0x53e5,0x0},{0xf907,0x9f9c,0x0},{0xf908,0x9f9c,0x0},{0xf909,0x5951,0x0},{0xf90a,0x91d1,0x0},
    {0xf90b,0x5587,0x0},{0xf90c,0x5948,0x0},{0xf90d,0x61f6,0x0},{0xf90e,0x7669,0x0},{0xf90f,0x7f85,0x0},
    {0xf910,0x863f,0x0},{0xf911,0x87ba,0x0},{0xf912,0x88f8,0x0},{0xf913,0x908f,0x0},{0xf914,0x6a02,0x0},
    {0xf915,0x6d1b,0x0},{0xf916,0x70d9,0x0},{0xf917,0x73de,0x0},{0xf918,0x843d,0x0},{0xf919,0x916a,0x0},
    {0xf91a,0x99f1,0x0},{0xf91b,0x4e82,0x0},{0xf91c,0x5375,0x0},{0xf91d,0x6b04,0x0},{0xf91e,0x721b,0x0},
    {0xf91f,0x862d,0x0},{0xf920,0x9e1e,0x0},{0xf921,0x5d50,0x0},{0xf922,0x6feb,0x0},{0xf923,0x85cd,0x0},
    {0xf924,0x8964,0x0},{0xf925,0x62c9,0x0},{0xf926,0x81d8,0x0},{0xf927,0x881f,0x0},{0xf928,0x5eca,0x0},
    {0xf929,0x6717,0x0},{0xf92a,0x6d6a,0x0},{0xf92b,0x72fc,0x0},{0xf92c,0x90ce,0x0},{0xf92d,0x4f86,0x0},
    {0xf92e,0x51b7,0x0},{0xf92f,0x52de,0x0},{0xf930,0x64c4,0x0},{0xf931,0x6ad3,0x0},{0xf932,0x7210,0x0},
    {0xf933,0x76e7,0x0},{0xf934,0x8001,0x0},{0xf935,0x8606,0x0},{0xf936,0x865c,0x0},{0xf937,0x8def,0x0},
    {0xf938,0x9732,0x0},{0xf939,0x9b6f,0x0},{0xf93a,0x9dfa,0x0},{0xf93b,0x788c,0x0},{0xf93c,0x797f,0x0},
    {0xf93d,0x7da0,0x0},{0xf93e,0x83c9,0x0},{0xf93f,0x9304,0x0},{0xf940,0x9e7f,0x0},{0xf941,0x8ad6,0x0},
    {0xf942,0x58df,0x0},{0xf943,0x5f04,0x0},{0xf944,0x7c60,0x0},{0xf945,0x807e,0x0},{0xf946,0x7262,0x0},
    {0xf947,0x78ca,0x0},{0xf948,0x8cc2,0x0},{0xf949,0x96f7,0x0},{0xf94a,0x58d8,0x0},{0xf94b,0x5c62,0x0},
    {0xf94c,0x6a13,0x0},{0xf94d,0x6dda,0x0},{0xf94e,0x6f0f,0x0},{0xf94f,0x7d2f,0x0},{0xf950,0x7e37,0x0},
    {0xf951,0x964b,0x0},{0xf952,0x52d2,0x0},{0xf953,0x808b,0x0},{0xf954,0x51dc,0x0},{0xf955,0x51cc,0x0},
    {0xf956,0x7a1c,0x0},{0xf957,0x7dbe,0x0},{0xf958,0x83f1,0x0},{0xf959,0x9675,0x0},{0xf95a,0x8b80,0x0},
    {0xf95b,0x62cf,0x0},{0xf95c,0x6a02,0x0},{0xf95d,0x8afe,0x0},{0xf95e,0x4e39,0x0},{0xf95f,0x5be7,0x0},
    {0xf960,0x6012,0x0},{0xf961,0x7387,0x0},{0xf962,0x7570,0x0},{0xf963,0x5317,0x0},{0xf964,0x78fb,0x0},
    {0xf965,0x4fbf,0x0},{0xf966,0x5fa9,0x0},{0xf967,0x4e0d,0x0},{0xf968,0x6ccc,0x0},{0xf969,0x6578,0x0},
    {0xf96a,0x7d22,0x0},{0xf96b,0x53c3,0x0},{0xf96c,0x585e,0x0},{0xf96d,0x7701,0x0},{0xf96e,0x8449,0x0},
    {0xf96f,0x8aaa,0x0},{0xf970,0x6bba,0x0},{0xf971,0x8fb0,0x0},{0xf972,0x6c88,0x0},{0xf973,0x62fe,0x0},
    {0xf974,0x82e5,0x0},{0xf975,0x63a0,0x0},{0xf976,0x7565,0x0},{0xf977,0x4eae,0x0},{0xf978,0x5169,0x0},
    {0xf979,0x51c9,0x0},{0xf97a,0x6881,0x0},{0xf97b,0x7ce7,0x0},{0xf97c,0x826f,0x0},{0xf97d,0x8ad2,0x0},
    {0xf97e,0x91cf,0x0},{0xf97f,0x52f5,0x0},{0xf980,0x5442,0x0},{0xf981,0x5973,0x0},{0xf982,0x5eec,0x0},
    {0xf983,0x65c5,0x0},{0xf984,0x6ffe,0x0},{0xf985,0x792a,0x0},{0xf986,0x95ad,0x0},{0xf987,0x9a6a,0x0},
    {0xf988,0x9e97,0x0},{0xf989,0x9ece,0x0},{0xf98a,0x529b,0x0},{0xf98b,0x66c6,0x0},{0xf98c,0x6b77,0x0},
    {0xf98d,0x8f62,0x0},{0xf98e,0x5e74,0x0},{0xf98f,0x6190,0x0},{0xf990,0x6200,0x0},{0xf991,0x649a,0x0},
    {0xf992,0x6f23,0x0},{0xf993,0x7149,0x0},{0xf994,0x7489,0x0},{0xf995,0x79ca,0x0},{0xf996,0x7df4,0x0},
    {0xf997,0x806f,0x0},{0xf998,0x8f26,0x0},{0xf999,0x84ee,0x0},{0xf99a,0x9023,0x0},{0xf99b,0x934a,0x0},
    {0xf99c,0x5217,0x0},{0xf99d,0x52a3,0x0},{0xf99e,0x54bd,0x0},{0xf99f,0x70c8,0x0},{0xf9a0,0x88c2,0x0},
    {0xf9a1,0x8aaa,0x0},{0xf9a2,0x5ec9,0x0},{0xf9a3,0x5ff5,0x0},{0xf9a4,0x637b,0x0},{0xf9a5,0x6bae,0x0},
    {0xf9a6,0x7c3e,0x0},{0xf9a7,0x7375,0x0},{0xf9a8,0x4ee4,0x0},{0xf9a9,0x56f9,0x0},{0xf9aa,0x5be7,0x0},
    {0xf9ab,0x5dba,0x0},{0xf9ac,0x601c,0x0},{0xf9ad,0x73b2,0x0},{0xf9ae,0x7469,0x0},{0xf9af,0x7f9a,0x0},
    {0xf9b0,0x8046,0x0},{0xf9b1,0x9234,0x0},{0xf9b2,0x96f6,0x0},{0xf9b3,0x9748,0x0},{0xf9b4,0x9818,0x0},
    {0xf9b5,0x4f8b,0x0},{0xf9b6,0x79ae,0x0},{0xf9b7,0x91b4,0x0},{0xf9b8,0x96b8,0x0},{0xf9b9,0x60e1,0x0},
    {0xf9ba,0x4e86,0x0},{0xf9bb,0x50da,0x0},{0xf9bc,0x5bee,0x0},{0xf9bd,0x5c3f,0x0},{0xf9be,0x6599,0x0},
    {0xf9bf,0x6a02,0x0},{0xf9c0,0x71ce,0x0},{0xf9c1,0x7642,0x0},{0xf9c2,0x84fc,0x0},{0xf9c3,0x907c,0x0},
    {0xf9c4,0x9f8d,0x0},{0xf9c5,0x6688,0x0},{0xf9c6,0x962e,0x0},{0xf9c7,0x5289,0x0},{0xf9c8,0x677b,0x0},
    {0xf9c9,0x67f3,0x0},{0xf9ca,0x6d41,0x0},{0xf9cb,0x6e9c,0x0},{0xf9cc,0x7409,0x0},{0xf9cd,0x7559,0x0},
    {0xf9ce,0x786b,0x0},{0xf9cf,0x7d10,0x0},{0xf9d0,0x985e,0x0},{0xf9d1,0x516d,0x0},{0xf9d2,0x622e,0x0},
    {0xf9d3,0x9678,0x0},{0xf9d4,0x502b,0x0},{0xf9d5,0x5d19,0x0},{0xf9d6,0x6dea,0x0},{0xf9d7,0x8f2a,0x0},
    {0xf9d8,0x5f8b,0x0},{0xf9d9,0x6144,0x0},{0xf9da,0x6817,0x0},{0xf9db,0x7387,0x0},{0xf9dc,0x9686,0x0},
    {0xf9dd,0x5229,0x0},{0xf9de,0x540f,0x0},{0xf9df,0x5c65,0x0},{0xf9e0,0x6613,0x0},{0xf9e1,0x674e,0x0},
    {0xf9e2,0x68a8,0x0},{0xf9e3,0x6ce5,0x0},{0xf9e4,0x7406,0x0},{0xf9e5,0x75e2,0x0},{0xf9e6,0x7f79,0x0},
    {0xf9e7,0x88cf,0x0},{0xf9e8,0x88e1,0x0},{0xf9e9,0x91cc,0x0},{0xf9ea,0x96e2,0x0},{0xf9eb,0x533f,0x0},
    {0xf9ec,0x6eba,0x0},{0xf9ed,0x541d,0x0},{0xf9ee,0x71d0,0x0},{0xf9ef,0x7498,0x0},{0xf9f0,0x85fa,0x0},
    {0xf9f1,0x96a3,0x0},{0xf9f2,0x9c57,0x0},{0xf9f3,0x9e9f,0x0},{0xf9f4,0x6797,0x0},{0xf9f5,0x6dcb,0x0},
    {0xf9f6,0x81e8,0x0},{0xf9f7,0x7acb,0x0},{0xf9f8,0x7b20,0x0},{0xf9f9,0x7c92,0x0},{0xf9fa,0x72c0,0x0},
    {0xf9fb,0x7099,0x0},{0xf9fc,0x8b58,0x0},{0xf9fd,0x4ec0,0x0},{0xf9fe,0x8336,0x0},{0xf9ff,0x523a,0x0},
    {0xfa00,0x5207,0x0},{0xfa01,0x5ea6,0x0},{0xfa02,0x62d3,0x0},{0xfa03,0x7cd6,0x0},{0xfa04,0x5b85,0x0},
    {0xfa05,0x6d1e,0x0},{0xfa06,0x66b4,0x0},{0xfa07,0x8f3b,0x0},{0xfa08,0x884c,0x0},{0xfa09,0x964d,0x0},
    {0xfa0a,0x898b,0x0},{0xfa0b,0x5ed3,0x0},{0xfa0c,0x5140,0x0},{0xfa0d,0x55c0,0x0},{0xfa10,0x585a,0x0},
    {0xfa12,0x6674,0x0},{0xfa15,0x51de,0x0},{0xfa16,0x732a,0x0},{0xfa17,0x76ca,0x0},{0xfa18,0x793c,0x0},
    {0xfa19,0x795e,0x0},{0xfa1a,0x7965,0x0},{0xfa1b,0x798f,0x0},{0xfa1c,0x9756,0x0},{0xfa1d,0x7cbe,0x0},
    {0xfa1e,0x7fbd,0x0},{0xfa20,0x8612,0x0},{0xfa22,0x8af8,0x0},{0xfa25,0x9038,0x0},{0xfa26,0x90fd,0x0},
    {0xfa2a,0x98ef,0x0},{0xfa2b,0x98fc,0x0},{0xfa2c,0x9928,0x0},{0xfa2d,0x9db4,0x0},{0xfa2e,0x90de,0x0},
    {0xfa2f,0x96b7,0x0},{0xfa30,0x4fae,0x0},{0xfa31,0x50e7,0x0},{0xfa32,0x514d,0x0},{0xfa33,0x52c9,0x0},
    {0xfa34,0x52e4,0x0},{0xfa35,0x5351,0x0},{0xfa36,0x559d,0x0},{0xfa37,0x5606,0x0},{0xfa38,0x5668,0x0},
    {0xfa39,0x5840,0x0},{0xfa3a,0x58a8,0x0},{0xfa3b,0x5c64,0x0},{0xfa3c,0x5c6e,0x0},{0xfa3d,0x6094,0x0},
    {0xfa3e,0x6168,0x0},{0xfa3f,0x618e,0x0},{0xfa40,0x61f2,0x0},{0xfa41,0x654f,0x0},{0xfa42,0x65e2,0x0},
    {0xfa43,0x6691,0x0},{0xfa44,0x6885,0x0},{0xfa45,0x6d77,0x0},{0xfa46,0x6e1a,0x0},{0xfa47,0x6f22,0x0},
    {0xfa48,0x716e,0x0},{0xfa49,0x722b,0x0},{0xfa4a,0x7422,0x0},{0xfa4b,0x7891,0x0},{0xfa4c,0x793e,0x0},
    {0xfa4d,0x7949,0x0},{0xfa4e,0x7948,0x0},{0xfa4f,0x7950,0x0},{0xfa50,0x7956,0x0},{0xfa51,0x795d,0x0},
    {0xfa52,0x798d,0x0},{0xfa53,0x798e,0x0},{0xfa54,0x7a40,0x0},{0xfa55,0x7a81,0x0},{0xfa56,0x7bc0,0x0},
    {0xfa57,0x7df4,0x0},{0xfa58,0x7e09,0x0},{0xfa59,0x7e41,0x0},{0xfa5a,0x7f72,0x0},{0xfa5b,0x8005,0x0},
    {0xfa5c,0x81ed,0x0},{0xfa5d,0x8279,0x0},{0xfa5e,0x8279,0x0},{0xfa5f,0x8457,0x0},{0xfa60,0x8910,0x0},
    {0xfa61,0x8996,0x0},{0xfa62,0x8b01,0x0},{0xfa63,0x8b39,0x0},{0xfa64,0x8cd3,0x0},{0xfa65,0x8d08,0x0},
    {0xfa66,0x8fb6,0x0},{0xfa67,0x9038,0x0},{0xfa68,0x96e3,0x0},{0xfa69,0x97ff,0x0},{0xfa6a,0x983b,0x0},
    {0xfa6b,0x6075,0x0},{0xfa6c,0x242ee,0x0},{0xfa6d,0x8218,0x0},{0xfa70,0x4e26,0x0},{0xfa71,0x51b5,0x0},
    {0xfa72,0x5168,0x0},{0xfa73,0x4f80,0x0},{0xfa74,0x5145,0x0},{0xfa75,0x5180,0x0},{0xfa76,0x52c7,0x0},
    {0xfa77,0x52fa,0x0},{0xfa78,0x559d,0x0},{0xfa79,0x5555,0x0},{0xfa7a,0x5599,0x0},{0xfa7b,0x55e2,0x0},
    {0xfa7c,0x585a,0x0},{0xfa7d,0x58b3,0x0},{0xfa7e,0x5944,0x0},{0xfa7f,0x5954,0x0},{0xfa80,0x5a62,0x0},
    {0xfa81,0x5b28,0x0},{0xfa82,0x5ed2,0x0},{0xfa83,0x5ed9,0x0},{0xfa84,0x5f69,0x0},{0xfa85,0x5fad,0x0},
    {0xfa86,0x60d8,0x0},{0xfa87,0x614e,0x0},{0xfa88,0x6108,0x0},{0xfa89,0x618e,0x0},{0xfa8a,0x6160,0x0},
    {0xfa8b,0x61f2,0x0},{0xfa8c,0x6234,0x0},{0xfa8d,0x63c4,0x0},{0xfa8e,0x641c,0x0},{0xfa8f,0x6452,0x0},
    {0xfa90,0x6556,0x0},{0xfa91,0x6674,0x0},{0xfa92,0x6717,0x0},{0xfa93,0x671b,0x0},{0xfa94,0x6756,0x0},
    {0xfa95,0x6b79,0x0},{0xfa96,0x6bba,0x0},{0xfa97,0x6d41,0x0},{0xfa98,0x6edb,0x0},{0xfa99,0x6ecb,0x0},
    {0xfa9a,0x6f22,0x0},{0xfa9b,0x701e,0x0},{0xfa9c,0x716e,0x0},{0xfa9d,0x77a7,0x0},{0xfa9e,0x7235,0x0},
    {0xfa9f,0x72af,0x0},{0xfaa0,0x732a,0x0},{0xfaa1,0x7471,0x0},{0xfaa2,0x7506,0x0},{0xfaa3,0x753b,0x0},
    {0xfaa4,0x761d,0x0},{0xfaa5,0x761f,0x0},{0xfaa6,0x76ca,0x0},{0xfaa7,0x76db,0x0},{0xfaa8,0x76f4,0x0},
    {0xfaa9,0x774a,0x0},{0xfaaa,0x7740,0x0},{0xfaab,0x78cc,0x0},{0xfaac,0x7ab1,0x0},{0xfaad,0x7bc0,0x0},
    {0xfaae,0x7c7b,0x0},{0xfaaf,0x7d5b,0x0},{0xfab0,0x7df4,0x0},{0xfab1,0x7f3e,0x0},{0xfab2,0x8005,0x0},
    {0xfab3,0x8352,0x0},{0xfab4,0x83ef,0x0},{0xfab5,0x8779,0x0},{0xfab6,0x8941,0x0},{0xfab7,0x8986,0x0},
    {0xfab8,0x8996,0x0},{0xfab9,0x8abf,0x0},{0xfaba,0x8af8,0x0},{0xfabb,0x8acb,0x0},{0xfabc,0x8b01,0x0},
    {0xfabd,0x8afe,0x0},{0xfabe,0x8aed,0x0},{0xfabf,0x8b39,0x0},{0xfac0,0x8b8a,0x0},{0xfac1,0x8d08,0x0},
    {0xfac2,0x8f38,0x0},{0xfac3,0x9072,0x0},{0xfac4,0x9199,0x0},{0xfac5,0x9276,0x0},{0xfac6,0x967c,0x0},
    {0xfac7,0x96e3,0x0},{0xfac8,0x9756,0x0},{0xfac9,0x97db,0x0},{0xfaca,0x97ff,0x0},{0xfacb,0x980b,0x0},
    {0xfacc,0x983b,0x0},{0xfacd,0x9b12,0x0},{0xface,0x9f9c,0x0},{0xfacf,0x2284a,0x0},{0xfad0,0x22844,0x0},
    {0xfad1,0x233d5,0x0},{0xfad2,0x3b9d,0x0},{0xfad3,0x4018,0x0},{0xfad4,0x4039,0x0},{0xfad5,0x25249,0x0},
    {0xfad6,0x25cd0,0x0},{0xfad7,0x27ed3,0x0},{0xfad8,0x9f43,0x0},{0xfad9,0x9f8e,0x0},{0xfb1d,0x5d9,0x5b4},
    {0xfb1f,0x5f2,0x5b7},{0xfb2a,0x5e9,0x5c1},{0xfb2b,0x5e9,0x5c2},{0xfb2c,0xfb49,0x5c1},{0xfb2d,0xfb49,0x5c2},
    {0xfb2e,0x5d0,0x5b7},{0xfb2f,0x5d0,0x5b8},{0xfb30,0x5d0,0x5bc},{0xfb31,0x5d1,0x5bc},{0xfb32,0x5d2,0x5bc},
    {0xfb33,0x5d3,0x5bc},{0xfb34,0x5d4,0x5bc},{0xfb35,0x5d5,0x5bc},{0xfb36,0x5d6,0x5bc},{0xfb38,0x5d8,0x5bc},
    {0xfb39,0x5d9,0x5bc},{0xfb3a,0x5da,0x5bc},{0xfb3b,0x5db,0x5bc},{0xfb3c,0x5dc,0x5bc},{0xfb3e,0x5de,0x5bc},
    {0xfb40,0x5e0,0x5bc},{0xfb41,0x5e1,0x5bc},{0xfb43,0x5e3,0x5bc},{0xfb44,0x5e4,0x5bc},{0xfb46,0x5e6,0x5bc},
    {0xfb47,0x5e7,0x5bc},{0xfb48,0x5e8,0x5bc},{0xfb49,0x5e9,0x5bc},{0xfb4a,0x5ea,0x5bc},{0xfb4b,0x5d5,0x5b9},
    {0xfb4c,0x5d1,0x5bf},{0xfb4d,0x5db,0x5bf},{0xfb4e,0x5e4,0x5bf},{0x1109a,0x11099,0x110ba},{0x1109c,0x1109b,0x110ba},
    {0x110ab,0x110a5,0x110ba},{0x1112e,0x11131,0x11127},{0x1112f,0x11132,0x11127},{0x1134b,0x11347,0x1133e},{0x1134c,0x11347,0x11357},
    {0x114bb,0x114b9,0x114ba},{0x114bc,0x114b9,0x114b0},{0x114be,0x114b9,0x114bd},{0x115ba,0x115b8,0x115af},{0x115bb,0x115b9,0x115af},
    {0x11938,0x11935,0x11930},{0x1d15e,0x1d157,0x1d165},{0x1d15f,0x1d158,0x1d165},{0x1d160,0x1d15f,0x1d16e},{0x1d161,0x1d15f,0x1d16f},
    {0x1d162,0x1d15f,0x1d170},{0x1d163,0x1d15f,0x1d171},{0x1d164,0x1d15f,0x1d172},{0x1d1bb,0x1d1b9,0x1d165},{0x1d1bc,0x1d1ba,0x1d165},
    {0x1d1bd,0x1d1bb,0x1d16e},{0x1d1be,0x1d1bc,0x1d16e},{0x1d1bf,0x1d1bb,0x1d16f},{0x1d1c0,0x1d1bc,0x1d16f},{0x2f800,0x4e3d,0x0},
    {0x2f801,0x4e38,0x0},{0x2f802,0x4e41,0x0},{0x2f803,0x20122,0x0},{0x2f804,0x4f60,0x0},{0x2f805,0x4fae,0x0},
    {0x2f806,0x4fbb,0x0},{0x2f807,0x5002,0x0},{0x2f808,0x507a,0x0},{0x2f809,0x5099,0x0},{0x2f80a,0x50e7,0x0},
    {0x2f80b,0x50cf,0x0},{0x2f80c,0x349e,0x0},{0x2f80d,0x2063a,0x0},{0x2f80e,0x514d,0x0},{0x2f80f,0x5154,0x0},
    {0x2f810,0x5164,0x0},{0x2f811,0x5177,0x0},{0x2f812,0x2051c,0x0},{0x2f813,0x34b9,0x0},{0x2f814,0x5167,0x0},
    {0x2f815,0x518d,0x0},{0x2f816,0x2054b,0x0},{0x2f817,0x5197,0x0},{0x2f818,0x51a4,0x0},{0x2f819,0x4ecc,0x0},
    {0x2f81a,0x51ac,0x0},{0x2f81b,0x51b5,0x0},{0x2f81c,0x291df,0x0},{0x2f81d,0x51f5,0x0},{0x2f81e,0x5203,0x0},
    {0x2f81f,0x34df,0x0},{0x2f820,0x523b,0x0},{0x2f821,0x5246,0x0},{0x2f822,0x5272,0x0},{0x2f823,0x5277,0x0},
    {0x2f824,0x3515,0x0},{0x2f825,0x52c7,0x0},{0x2f826,0x52c9,0x0},{0x2f827,0x52e4,0x0},{0x2f828,0x52fa,0x0},
    {0x2f829,0x5305,0x0},{0x2f82a,0x5306,0x0},{0x2f82b,0x5317,0x0},{0x2f82c,0x5349,0x0},{0x2f82d,0x5351,0x0},
    {0x2f82e,0x535a,0x0},{0x2f82f,0x5373,0x0},{0x2f830,0x537d,0x0},{0x2f831,0x537f,0x0},{0x2f832,0x537f,0x0},
    {0x2f833,0x537f,0x0},{0x2f834,0x20a2c,0x0},{0x2f835,0x7070,0x0},{0x2f836,0x53ca,0x0},{0x2f837,0x53df,0x0},
    {0x2f838,0x20b63,0x0},{0x2f839,0x53eb,0x0},{0x2f83a,0x53f1,0x0},{0x2f83b,0x5406,0x0},{0x2f83c,0x549e,0x0},
    {0x2f83d,0x5438,0x0},{0x2f83e,0x5448,0x0},{0x2f83f,0x5468,0x0},{0x2f840,0x54a2,0x0},{0x2f841,0x54f6,0x0},
    {0x2f842,0x5510,0x0},{0x2f843,0x5553,0x0},{0x2f844,0x5563,0x0},{0x2f845,0x5584,0x0},{0x2f846,0x5584,0x0},
    {0x2f847,0x5599,0x0},{0x2f848,0x55ab,0x0},{0x2f849,0x55b3,0x0},{0x2f84a,0x55c2,0x0},{0x2f84b,0x5716,0x0},
    {0x2f84c,0x5606,0x0},{0x2f84d,0x5717,0x0},{0x2f84e,0x5651,0x0},{0x2f84f,0x5674,0x0},{0x2f850,0x5207,0x0},
    {0x2f851,0x58ee,0x0},{0x2f852,0x57ce,0x0},{0x2f853,0x57f4,0x0},{0x2f854,0x580d,0x0},{0x2f855,0x578b,0x0},
    {0x2f856,0x5832,0x0},{0x2f857,0x5831,0x0},{0x2f858,0x58ac,0x0},{0x2f859,0x214e4,0x0},{0x2f85a,0x58f2,0x0},
    {0x2f85b,0x58f7,0x0},{0x2f85c,0x5906,0x0},{0x2f85d,0x591a,0x0},{0x2f85e,0x5922,0x0},{0x2f85f,0x5962,0x0},
    {0x2f860,0x216a8,0x0},{0x2f861,0x216ea,0x0},{0x2f862,0x59ec,0x0},{0x2f863,0x5a1b,0x0},{0x2f864,0x5a27,0x0},
    {0x2f865,0x59d8,0x0},{0x2f866,0x5a66,0x0},{0x2f867,0x36ee,0x0},{0x2f868,0x36fc,0x0},{0x2f869,0x5b08,0x0},
    {0x2f86a,0x5b3e,0x0},{0x2f86b,0x5b3e,0x0},{0x2f86c,0x219c8,0x0},{0x2f86d,0x5bc3,0x0},{0x2f86e,0x5bd8,0x0},
    {0x2f86f,0x5be7,0x0},{0x2f870,0x5bf3,0x0},{0x2f871,0x21b18,0x0},{0x2f872,0x5bff,0x0},{0x2f873,0x5c06,0x0},
    {0x2f874,0x5f53,0x0},{0x2f875,0x5c22,0x0},{0x2f876,0x3781,0x0},{0x2f877,0x5c60,0x0},{0x2f878,0x5c6e,0x0},
    {0x2f879,0x5cc0,0x0},{0x2f87a,0x5c8d,0x0},{0x2f87b,0x21de4,0x0},{0x2f87c,0x5d43,0x0},{0x2f87d,0x21de6,0x0},
    {0x2f87e,0x5d6e,0x0},{0x2f87f,0x5d6b,0x0},{0x2f880,0x5d7c,0x0},{0x2f881,0x5de1,0x0},{0x2f882,0x5de2,0x0},
    {0x2f883,0x382f,0x0},{0x2f884,0x5dfd,0x0},{0x2f885,0x5e28,0x0},{0x2f886,0x5e3d,0x0},{0x2f887,0x5e69,0x0},
    {0x2f888,0x3862,0x0},{0x2f889,0x22183,0x0},{0x2f88a,0x387c,0x0},{0x2f88b,0x5eb0,0x0},{0x2f88c,0x5eb3,0x0},
    {0x2f88d,0x5eb6,0x0},{0x2f88e,0x5eca,0x0},{0x2f88f,0x2a392,0x0},{0x2f890,0x5efe,0x0},{0x2f891,0x22331,0x0},
    {0x2f892,0x22331,0x0},{0x2f893,0x8201,0x0},{0x2f894,0x5f22,0x0},{0x2f895,0x5f22,0x0},{0x2f896,0x38c7,0x0},
    {0x2f897,0x232b8,0x0},{0x2f898,0x261da,0x0},{0x2f899,0x5f62,0x0},{0x2f89a,0x5f6b,0x0},{0x2f89b,0x38e3,0x0},
    {0x2f89c,0x5f9a,0x0},{0x2f89d,0x5fcd,0x0},{0x2f89e,0x5fd7,0x0},{0x2f89f,0x5ff9,0x0},{0x2f8a0,0x6081,0x0},
    {0x2f8a1,0x393a,0x0},{0x2f8a2,0x391c,0x0},{0x2f8a3,0x6094,0x0},{0x2f8a4,0x226d4,0x0},{0x2f8a5,0x60c7,0x0},
    {0x2f8a6,0x6148,0x0},{0x2f8a7,0x614c,0x0},{0x2f8a8,0x614e,0x0},{0x2f8a9,0x614c,0x0},{0x2f8aa,0x617a,0x0},
    {0x2f8ab,0x618e,0x0},{0x2f8ac,0x61b2,0x0},{0x2f8ad,0x61a4,0x0},{0x2f8ae,0x61af,0x0},{0x2f8af,0x61de,0x0},
    {0x2f8b0,0x61f2,0x0},{0x2f8b1,0x61f6,0x0},{0x2f8b2,0x6210,0x0},{0x2f8b3,0x621b,0x0},{0x2f8b4,0x625d,0x0},
    {0x2f8b5,0x62b1,0x0},{0x2f8b6,0x62d4,0x0},{0x2f8b7,0x6350,0x0},{0x2f8b8,0x22b0c,0x0},{0x2f8b9,0x633d,0x0},
    {0x2f8ba,0x62fc,0x0},{0x2f8bb,0x6368,0x0},{0x2f8bc,0x6383,0x0},{0x2f8bd,0x63e4,0x0},{0x2f8be,0x22bf1,0x0},
    {0x2f8bf,0x6422,0x0},{0x2f8c0,0x63c5,0x0},{0x2f8c1,0x63a9,0x0},{0x2f8c2,0x3a2e,0x0},{0x2f8c3,0x6469,0x0},
    {0x2f8c4,0x647e,0x0},{0x2f8c5,0x649d,0x0},{0x2f8c6,0x6477,0x0},{0x2f8c7,0x3a6c,0x0},{0x2f8c8,0x654f,0x0},
    {0x2f8c9,0x656c,0x0},{0x2f8ca,0x2300a,0x0},{0x2f8cb,0x65e3,0x0},{0x2f8cc,0x66f8,0x0},{0x2f8cd,0x6649,0x0},
    {0x2f8ce,0x3b19,0x0},{0x2f8cf,0x6691,0x0},{0x2f8d0,0x3b08,0x0},{0x2f8d1,0x3ae4,0x0},{0x2f8d2,0x5192,0x0},
    {0x2f8d3,0x5195,0x0},{0x2f8d4,0x6700,0x0},{0x2f8d5,0x669c,0x0},{0x2f8d6,0x80ad,0x0},{0x2f8d7,0x43d9,0x0},
    {0x2f8d8,0x6717,0x0},{0x2f8d9,0x671b,0x0},{0x2f8da,0x6721,0x0},{0x2f8db,0x675e,0x0},{0x2f8dc,0x6753,0x0},
    {0x2f8dd,0x233c3,0x0},{0x2f8de,0x3b49,0x0},{0x2f8df,0x67fa,0x0},{0x2f8e0,0x6785,0x0},{0x2f8e1,0x6852,0x0},
    {0x2f8e2,0x6885,0x0},{0x2f8e3,0x2346d,0x0},{0x2f8e4,0x688e,0x0},{0x2f8e5,0x681f,0x0},{0x2f8e6,0x6914,0x0},
    {0x2f8e7,0x3b9d,0x0},{0x2f8e8,0x6942,0x0},{0x2f8e9,0x69a3,0x0},{0x2f8ea,0x69ea,0x0},{0x2f8eb,0x6aa8,0x0},
    {0x2f8ec,0x236a3,0x0},{0x2f8ed,0x6adb,0x0},{0x2f8ee,0x3c18,0x0},{0x2f8ef,0x6b21,0x0},{0x2f8f0,0x238a7,0x0},
    {0x2f8f1,0x6b54,0x0},{0x2f8f2,0x3c4e,0x0},{0x2f8f3,0x6b72,0x0},{0x2f8f4,0x6b9f,0x0},{0x2f8f5,0x6bba,0x0},
    {0x2f8f6,0x6bbb,0x0},{0x2f8f7,0x23a8d,0x0},{0x2f8f8,0x21d0b,0x0},{0x2f8f9,0x23afa,0x0},{0x2f8fa,0x6c4e,0x0},
    {0x2f8fb,0x23cbc,0x0},{0x2f8fc,0x6cbf,0x0},{0x2f8fd,0x6ccd,0x0},{0x2f8fe,0x6c67,0x0},{0x2f8ff,0x6d16,0x0},
    {0x2f900,0x6d3e,0x0},{0x2f901,0x6d77,0x0},{0x2f902,0x6d41,0x0},{0x2f903,0x6d69,0x0},{0x2f904,0x6d78,0x0},
    {0x2f905,0x6d85,0x0},{0x2f906,0x23d1e,0x0},{0x2f907,0x6d34,0x0},{0x2f908,0x6e2f,0x0},{0x2f909,0x6e6e,0x0},
    {0x2f90a,0x3d33,0x0},{0x2f90b,0x6ecb,0x0},{0x2f90c,0x6ec7,0x0},{0x2f90d,0x23ed1,0x0},{0x2f90e,0x6df9,0x0},
    {0x2f90f,0x6f6e,0x0},{0x2f910,0x23f5e,0x0},{0x2f911,0x23f8e,0x0},{0x2f912,0x6fc6,0x0},{0x2f913,0x7039,0x0},
    {0x2f914,0x701e,0x0},{0x2f915,0x701b,0x0},{0x2f916,0x3d96,0x0},{0x2f917,0x704a,0x0},{0x2f918,0x707d,0x0},
    {0x2f919,0x7077,0x0},{0x2f91a,0x70ad,0x0},{0x2f91b,0x20525,0x0},{0x2f91c,0x7145,0x0},{0x2f91d,0x24263,0x0},
    {0x2f91e,0x719c,0x0},{0x2f91f,0x243ab,0x0},{0x2f920,0x7228,0x0},{0x2f921,0x7235,0x0},{0x2f922,0x7250,0x0},
    {0x2f923,0x24608,0x0},{0x2f924,0x7280,0x0},{0x2f925,0x7295,0x0},{0x2f926,0x24735,0x0},{0x2f927,0x24814,0x0},
    {0x2f928,0x737a,0x0},{0x2f929,0x738b,0x0},{0x2f92a,0x3eac,0x0},{0x2f92b,0x73a5,0x0},{0x2f92c,0x3eb8,0x0},
    {0x2f92d,0x3eb8,0x0},{0x2f92e,0x7447,0x0},{0x2f92f,0x745c,0x0},{0x2f930,0x7471,0x0},{0x2f931,0x7485,0x0},
    {0x2f932,0x74ca,0x0},{0x2f933,0x3f1b,0x0},{0x2f934,0x7524,0x0},{0x2f935,0x24c36,0x0},{0x2f936,0x753e,0x0},
    {0x2f937,0x24c92,0x0},{0x2f938,0x7570,0x0},{0x2f939,0x2219f,0x0},{0x2f93a,0x7610,0x0},{0x2f93b,0x24fa1,0x0},
    {0x2f93c,0x24fb8,0x0},{0x2f93d,0x25044,0x0},{0x2f93e,0x3ffc,0x0},{0x2f93f,0x4008,0x0},{0x2f940,0x76f4,0x0},
    {0x2f941,0x250f3,0x0},{0x2f942,0x250f2,0x0},{0x2f943,0x25119,0x0},{0x2f944,0x25133,0x0},{0x2f945,0x771e,0x0},
    {0x2f946,0x771f,0x0},{0x2f947,0x771f,0x0},{0x2f948,0x774a,0x0},{0x2f949,0x4039,0x0},{0x2f94a,0x778b,0x0},
    {0x2f94b,0x4046,0x0},{0x2f94c,0x4096,0x0},{0x2f94d,0x2541d,0x0},{0x2f94e,0x784e,0x0},{0x2f94f,0x788c,0x0},
    {0x2f950,0x78cc,0x0},{0x2f951,0x40e3,0x0},{0x2f952,0x25626,0x0},{0x2f953,0x7956,0x0},{0x2f954,0x2569a,0x0},
    {0x2f955,0x256c5,0x0},{0x2f956,0x798f,0x0},{0x2f957,0x79eb,0x0},{0x2f958,0x412f,0x0},{0x2f959,0x7a40,0x0},
    {0x2f95a,0x7a4a,0x0},{0x2f95b,0x7a4f,0x0},{0x2f95c,0x2597c,0x0},{0x2f95d,0x25aa7,0x0},{0x2f95e,0x25aa7,0x0},
    {0x2f95f,0x7aee,0x0},{0x2f960,0x4202,0x0},{0x2f961,0x25bab,0x0},{0x2f962,0x7bc6,0x0},{0x2f963,0x7bc9,0x0},
    {0x2f964,0x4227,0x0},{0x2f965,0x25c80,0x0},{0x2f966,0x7cd2,0x0},{0x2f967,0x42a0,0x0},{0x2f968,0x7ce8,0x0},
    {0x2f969,0x7ce3,0x0},{0x2f96a,0x7d00,0x0},{0x2f96b,0x25f86,0x0},{0x2f96c,0x7d63,0x0},{0x2f96d,0x4301,0x0},
    {0x2f96e,0x7dc7,0x0},{0x2f96f,0x7e02,0x0},{0x2f970,0x7e45,0x0},{0x2f971,0x4334,0x0},{0x2f972,0x26228,0x0},
    {0x2f973,0x26247,0x0},{0x2f974,0x4359,0x0},{0x2f975,0x262d9,0x0},{0x2f976,0x7f7a,0x0},{0x2f977,0x2633e,0x0},
    {0x2f978,0x7f95,0x0},{0x2f979,0x7ffa,0x0},{0x2f97a,0x8005,0x0},{0x2f97b,0x264da,0x0},{0x2f97c,0x26523,0x0},
    {0x2f97d,0x8060,0x0},{0x2f97e,0x265a8,0x0},{0x2f97f,0x8070,0x0},{0x2f980,0x2335f,0x0},{0x2f981,0x43d5,0x0},
    {0x2f982,0x80b2,0x0},{0x2f983,0x8103,0x0},{0x2f984,0x440b,0x0},{0x2f985,0x813e,0x0},{0x2f986,0x5ab5,0x0},
    {0x2f987,0x267a7,0x0},{0x2f988,0x267b5,0x0},{0x2f989,0x23393,0x0},{0x2f98a,0x2339c,0x0},{0x2f98b,0x8201,0x0},
    {0x2f98c,0x8204,0x0},{0x2f98d,0x8f9e,0x0},{0x2f98e,0x446b,0x0},{0x2f98f,0x8291,0x0},{0x2f990,0x828b,0x0},
    {0x2f991,0x829d,0x0},{0x2f992,0x52b3,0x0},{0x2f993,0x82b1,0x0},{0x2f994,0x82b3,0x0},{0x2f995,0x82bd,0x0},
    {0x2f996,0x82e6,0x0},{0x2f997,0x26b3c,0x0},{0x2f998,0x82e5,0x0},{0x2f999,0x831d,0x0},{0x2f99a,0x8363,0x0},
    {0x2f99b,0x83ad,0x0},{0x2f99c,0x8323,0x0},{0x2f99d,0x83bd,0x0},{0x2f99e,0x83e7,0x0},{0x2f99f,0x8457,0x0},
    {0x2f9a0,0x8353,0x0},{0x2f9a1,0x83ca,0x0},{0x2f9a2,0x83cc,0x0},{0x2f9a3,0x83dc,0x0},{0x2f9a4,0x26c36,0x0},
    {0x2f9a5,0x26d6b,0x0},{0x2f9a6,0x26cd5,0x0},{0x2f9a7,0x452b,0x0},{0x2f9a8,0x84f1,0x0},{0x2f9a9,0x84f3,0x0},
    {0x2f9aa,0x8516,0x0},{0x2f9ab,0x273ca,0x0},{0x2f9ac,0x8564,0x0},{0x2f9ad,0x26f2c,0x0},{0x2f9ae,0x455d,0x0},
    {0x2f9af,0x4561,0x0},{0x2f9b0,0x26fb1,0x0},{0x2f9b1,0x270d2,0x0},{0x2f9b2,0x456b,0x0},{0x2f9b3,0x8650,0x0},
    {0x2f9b4,0x865c,0x0},{0x2f9b5,0x8667,0x0},{0x2f9b6,0x8669,0x0},{0x2f9b7,0x86a9,0x0},{0x2f9b8,0x8688,0x0},
    {0x2f9b9,0x870e,0x0},{0x2f9ba,0x86e2,0x0},{0x2f9bb,0x8779,0x0},{0x2f9bc,0x8728,0x0},{0x2f9bd,0x876b,0x0},
    {0x2f9be,0x8786,0x0},{0x2f9bf,0x45d7,0x0},{0x2f9c0,0x87e1,0x0},{0x2f9c1,0x8801,0x0},{0x2f9c2,0x45f9,0x0},
    {0x2f9c3,0x8860,0x0},{0x2f9c4,0x8863,0x0},{0x2f9c5,0x27667,0x0},{0x2f9c6,0x88d7,0x0},{0x2f9c7,0x88de,0x0},
    {0x2f9c8,0x4635,0x0},{0x2f9c9,0x88fa,0x0},{0x2f9ca,0x34bb,0x0},{0x2f9cb,0x278ae,0x0},{0x2f9cc,0x27966,0x0},
    {0x2f9cd,0x46be,0x0},{0x2f9ce,0x46c7,0x0},{0x2f9cf,0x8aa0,0x0},{0x2f9d0,0x8aed,0x0},{0x2f9d1,0x8b8a,0x0},
    {0x2f9d2,0x8c55,0x0},{0x2f9d3,0x27ca8,0x0},{0x2f9d4,0x8cab,0x0},{0x2f9d5,0x8cc1,0x0},{0x2f9d6,0x8d1b,0x0},
    {0x2f9d7,0x8d77,0x0},{0x2f9d8,0x27f2f,0x0},{0x2f9d9,0x20804,0x0},{0x2f9da,0x8dcb,0x0},{0x2f9db,0x8dbc,0x0},
    {0x2f9dc,0x8df0,0x0},{0x2f9dd,0x208de,0x0},{0x2f9de,0x8ed4,0x0},{0x2f9df,0x8f38,0x0},{0x2f9e0,0x285d2,0x0},
    {0x2f9e1,0x285ed,0x0},{0x2f9e2,0x9094,0x0},{0x2f9e3,0x90f1,0x0},{0x2f9e4,0x9111,0x0},{0x2f9e5,0x2872e,0x0},
    {0x2f9e6,0x911b,0x0},{0x2f9e7,0x9238,0x0},{0x2f9e8,0x92d7,0x0},{0x2f9e9,0x92d8,0x0},{0x2f9ea,0x927c,0x0},
    {0x2f9eb,0x93f9,0x0},{0x2f9ec,0x9415,0x0},{0x2f9ed,0x28bfa,0x0},{0x2f9ee,0x958b,0x0},{0x2f9ef,0x4995,0x0},
    {0x2f9f0,0x95b7,0x0},{0x2f9f1,0x28d77,0x0},{0x2f9f2,0x49e6,0x0},{0x2f9f3,0x96c3,0x0},{0x2f9f4,0x5db2,0x0},
    {0x2f9f5,0x9723,0x0},{0x2f9f6,0x29145,0x0},{0x2f9f7,0x2921a,0x0},{0x2f9f8,0x4a6e,0x0},{0x2f9f9,0x4a76,0x0},
    {0x2f9fa,0x97e0,0x0},{0x2f9fb,0x2940a,0x0},{0x2f9fc,0x4ab2,0x0},{0x2f9fd,0x29496,0x0},{0x2f9fe,0x980b,0x0},
    {0x2f9ff,0x980b,0x0},{0x2fa00,0x9829,0x0},{0x2fa01,0x295b6,0x0},{0x2fa02,0x98e2,0x0},{0x2fa03,0x4b33,0x0},
    {0x2fa04,0x9929,0x0},{0x2fa05,0x99a7,0x0},{0x2fa06,0x99c2,0x0},{0x2fa07,0x99fe,0x0},{0x2fa08,0x4bce,0x0},
    {0x2fa09,0x29b30,0x0},{0x2fa0a,0x9b12,0x0},{0x2fa0b,0x9c40,0x0},{0x2fa0c,0x9cfd,0x0},{0x2fa0d,0x4cce,0x0},
    {0x2fa0e,0x4ced,0x0},{0x2fa0f,0x9d67,0x0},{0x2fa10,0x2a0ce,0x0},{0x2fa11,0x4cf8,0x0},{0x2fa12,0x2a105,0x0},
    {0x2fa13,0x2a20e,0x0},{0x2fa14,0x2a291,0x0},{0x2fa15,0x9ebb,0x0},{0x2fa16,0x4d56,0x0},{0x2fa17,0x9ef9,0x0},
    {0x2fa18,0x9efe,0x0},{0x2fa19,0x9f05,0x0},{0x2fa1a,0x9f0f,0x0},{0x2fa1b,0x9f16,0x0},{0x2fa1c,0x9f3b,0x0},
    {0x2fa1d,0x2a600,0x0},
};
static const struct { uint32_t cp; unsigned char cc; } so_nfc_ccc[]={
    {0x300,0xe6},{0x301,0xe6},{0x302,0xe6},{0x303,0xe6},{0x304,0xe6},
    {0x305,0xe6},{0x306,0xe6},{0x307,0xe6},{0x308,0xe6},{0x309,0xe6},
    {0x30a,0xe6},{0x30b,0xe6},{0x30c,0xe6},{0x30d,0xe6},{0x30e,0xe6},
    {0x30f,0xe6},{0x310,0xe6},{0x311,0xe6},{0x312,0xe6},{0x313,0xe6},
    {0x314,0xe6},{0x315,0xe8},{0x316,0xdc},{0x317,0xdc},{0x318,0xdc},
    {0x319,0xdc},{0x31a,0xe8},{0x31b,0xd8},{0x31c,0xdc},{0x31d,0xdc},
    {0x31e,0xdc},{0x31f,0xdc},{0x320,0xdc},{0x321,0xca},{0x322,0xca},
    {0x323,0xdc},{0x324,0xdc},{0x325,0xdc},{0x326,0xdc},{0x327,0xca},
    {0x328,0xca},{0x329,0xdc},{0x32a,0xdc},{0x32b,0xdc},{0x32c,0xdc},
    {0x32d,0xdc},{0x32e,0xdc},{0x32f,0xdc},{0x330,0xdc},{0x331,0xdc},
    {0x332,0xdc},{0x333,0xdc},{0x334,0x1},{0x335,0x1},{0x336,0x1},
    {0x337,0x1},{0x338,0x1},{0x339,0xdc},{0x33a,0xdc},{0x33b,0xdc},
    {0x33c,0xdc},{0x33d,0xe6},{0x33e,0xe6},{0x33f,0xe6},{0x340,0xe6},
    {0x341,0xe6},{0x342,0xe6},{0x343,0xe6},{0x344,0xe6},{0x345,0xf0},
    {0x346,0xe6},{0x347,0xdc},{0x348,0xdc},{0x349,0xdc},{0x34a,0xe6},
    {0x34b,0xe6},{0x34c,0xe6},{0x34d,0xdc},{0x34e,0xdc},{0x350,0xe6},
    {0x351,0xe6},{0x352,0xe6},{0x353,0xdc},{0x354,0xdc},{0x355,0xdc},
    {0x356,0xdc},{0x357,0xe6},{0x358,0xe8},{0x359,0xdc},{0x35a,0xdc},
    {0x35b,0xe6},{0x35c,0xe9},{0x35d,0xea},{0x35e,0xea},{0x35f,0xe9},
    {0x360,0xea},{0x361,0xea},{0x362,0xe9},{0x363,0xe6},{0x364,0xe6},
    {0x365,0xe6},{0x366,0xe6},{0x367,0xe6},{0x368,0xe6},{0x369,0xe6},
    {0x36a,0xe6},{0x36b,0xe6},{0x36c,0xe6},{0x36d,0xe6},{0x36e,0xe6},
    {0x36f,0xe6},{0x483,0xe6},{0x484,0xe6},{0x485,0xe6},{0x486,0xe6},
    {0x487,0xe6},{0x591,0xdc},{0x592,0xe6},{0x593,0xe6},{0x594,0xe6},
    {0x595,0xe6},{0x596,0xdc},{0x597,0xe6},{0x598,0xe6},{0x599,0xe6},
    {0x59a,0xde},{0x59b,0xdc},{0x59c,0xe6},{0x59d,0xe6},{0x59e,0xe6},
    {0x59f,0xe6},{0x5a0,0xe6},{0x5a1,0xe6},{0x5a2,0xdc},{0x5a3,0xdc},
    {0x5a4,0xdc},{0x5a5,0xdc},{0x5a6,0xdc},{0x5a7,0xdc},{0x5a8,0xe6},
    {0x5a9,0xe6},{0x5aa,0xdc},{0x5ab,0xe6},{0x5ac,0xe6},{0x5ad,0xde},
    {0x5ae,0xe4},{0x5af,0xe6},{0x5b0,0xa},{0x5b1,0xb},{0x5b2,0xc},
    {0x5b3,0xd},{0x5b4,0xe},{0x5b5,0xf},{0x5b6,0x10},{0x5b7,0x11},
    {0x5b8,0x12},{0x5b9,0x13},{0x5ba,0x13},{0x5bb,0x14},{0x5bc,0x15},
    {0x5bd,0x16},{0x5bf,0x17},{0x5c1,0x18},{0x5c2,0x19},{0x5c4,0xe6},
    {0x5c5,0xdc},{0x5c7,0x12},{0x610,0xe6},{0x611,0xe6},{0x612,0xe6},
    {0x613,0xe6},{0x614,0xe6},{0x615,0xe6},{0x616,0xe6},{0x617,0xe6},
    {0x618,0x1e},{0x619,0x1f},{0x61a,0x20},{0x64b,0x1b},{0x64c,0x1c},
    {0x64d,0x1d},{0x64e,0x1e},{0x64f,0x1f},{0x650,0x20},{0x651,0x21},
    {0x652,0x22},{0x653,0xe6},{0x654,0xe6},{0x655,0xdc},{0x656,0xdc},
    {0x657,0xe6},{0x658,0xe6},{0x659,0xe6},{0x65a,0xe6},{0x65b,0xe6},
    {0x65c,0xdc},{0x65d,0xe6},{0x65e,0xe6},{0x65f,0xdc},{0x670,0x23},
    {0x6d6,0xe6},{0x6d7,0xe6},{0x6d8,0xe6},{0x6d9,0xe6},{0x6da,0xe6},
    {0x6db,0xe6},{0x6dc,0xe6},{0x6df,0xe6},{0x6e0,0xe6},{0x6e1,0xe6},
    {0x6e2,0xe6},{0x6e3,0xdc},{0x6e4,0xe6},{0x6e7,0xe6},{0x6e8,0xe6},
    {0x6ea,0xdc},{0x6eb,0xe6},{0x6ec,0xe6},{0x6ed,0xdc},{0x711,0x24},
    {0x730,0xe6},{0x731,0xdc},{0x732,0xe6},{0x733,0xe6},{0x734,0xdc},
    {0x735,0xe6},{0x736,0xe6},{0x737,0xdc},{0x738,0xdc},{0x739,0xdc},
    {0x73a,0xe6},{0x73b,0xdc},{0x73c,0xdc},{0x73d,0xe6},{0x73e,0xdc},
    {0x73f,0xe6},{0x740,0xe6},{0x741,0xe6},{0x742,0xdc},{0x743,0xe6},
    {0x744,0xdc},{0x745,0xe6},{0x746,0xdc},{0x747,0xe6},{0x748,0xdc},
    {0x749,0xe6},{0x74a,0xe6},{0x7eb,0xe6},{0x7ec,0xe6},{0x7ed,0xe6},
    {0x7ee,0xe6},{0x7ef,0xe6},{0x7f0,0xe6},{0x7f1,0xe6},{0x7f2,0xdc},
    {0x7f3,0xe6},{0x7fd,0xdc},{0x816,0xe6},{0x817,0xe6},{0x818,0xe6},
    {0x819,0xe6},{0x81b,0xe6},{0x81c,0xe6},{0x81d,0xe6},{0x81e,0xe6},
    {0x81f,0xe6},{0x820,0xe6},{0x821,0xe6},{0x822,0xe6},{0x823,0xe6},
    {0x825,0xe6},{0x826,0xe6},{0x827,0xe6},{0x829,0xe6},{0x82a,0xe6},
    {0x82b,0xe6},{0x82c,0xe6},{0x82d,0xe6},{0x859,0xdc},{0x85a,0xdc},
    {0x85b,0xdc},{0x898,0xe6},{0x899,0xdc},{0x89a,0xdc},{0x89b,0xdc},
    {0x89c,0xe6},{0x89d,0xe6},{0x89e,0xe6},{0x89f,0xe6},{0x8ca,0xe6},
    {0x8cb,0xe6},{0x8cc,0xe6},{0x8cd,0xe6},{0x8ce,0xe6},{0x8cf,0xdc},
    {0x8d0,0xdc},{0x8d1,0xdc},{0x8d2,0xdc},{0x8d3,0xdc},{0x8d4,0xe6},
    {0x8d5,0xe6},{0x8d6,0xe6},{0x8d7,0xe6},{0x8d8,0xe6},{0x8d9,0xe6},
    {0x8da,0xe6},{0x8db,0xe6},{0x8dc,0xe6},{0x8dd,0xe6},{0x8de,0xe6},
    {0x8df,0xe6},{0x8e0,0xe6},{0x8e1,0xe6},{0x8e3,0xdc},{0x8e4,0xe6},
    {0x8e5,0xe6},{0x8e6,0xdc},{0x8e7,0xe6},{0x8e8,0xe6},{0x8e9,0xdc},
    {0x8ea,0xe6},{0x8eb,0xe6},{0x8ec,0xe6},{0x8ed,0xdc},{0x8ee,0xdc},
    {0x8ef,0xdc},{0x8f0,0x1b},{0x8f1,0x1c},{0x8f2,0x1d},{0x8f3,0xe6},
    {0x8f4,0xe6},{0x8f5,0xe6},{0x8f6,0xdc},{0x8f7,0xe6},{0x8f8,0xe6},
    {0x8f9,0xdc},{0x8fa,0xdc},{0x8fb,0xe6},{0x8fc,0xe6},{0x8fd,0xe6},
    {0x8fe,0xe6},{0x8ff,0xe6},{0x93c,0x7},{0x94d,0x9},{0x951,0xe6},
    {0x952,0xdc},{0x953,0xe6},{0x954,0xe6},{0x9bc,0x7},{0x9cd,0x9},
    {0x9fe,0xe6},{0xa3c,0x7},{0xa4d,0x9},{0xabc,0x7},{0xacd,0x9},
    {0xb3c,0x7},{0xb4d,0x9},{0xbcd,0x9},{0xc3c,0x7},{0xc4d,0x9},
    {0xc55,0x54},{0xc56,0x5b},{0xcbc,0x7},{0xccd,0x9},{0xd3b,0x9},
    {0xd3c,0x9},{0xd4d,0x9},{0xdca,0x9},{0xe38,0x67},{0xe39,0x67},
    {0xe3a,0x9},{0xe48,0x6b},{0xe49,0x6b},{0xe4a,0x6b},{0xe4b,0x6b},
    {0xeb8,0x76},{0xeb9,0x76},{0xeba,0x9},{0xec8,0x7a},{0xec9,0x7a},
    {0xeca,0x7a},{0xecb,0x7a},{0xf18,0xdc},{0xf19,0xdc},{0xf35,0xdc},
    {0xf37,0xdc},{0xf39,0xd8},{0xf71,0x81},{0xf72,0x82},{0xf74,0x84},
    {0xf7a,0x82},{0xf7b,0x82},{0xf7c,0x82},{0xf7d,0x82},{0xf80,0x82},
    {0xf82,0xe6},{0xf83,0xe6},{0xf84,0x9},{0xf86,0xe6},{0xf87,0xe6},
    {0xfc6,0xdc},{0x1037,0x7},{0x1039,0x9},{0x103a,0x9},{0x108d,0xdc},
    {0x135d,0xe6},{0x135e,0xe6},{0x135f,0xe6},{0x1714,0x9},{0x1715,0x9},
    {0x1734,0x9},{0x17d2,0x9},{0x17dd,0xe6},{0x18a9,0xe4},{0x1939,0xde},
    {0x193a,0xe6},{0x193b,0xdc},{0x1a17,0xe6},{0x1a18,0xdc},{0x1a60,0x9},
    {0x1a75,0xe6},{0x1a76,0xe6},{0x1a77,0xe6},{0x1a78,0xe6},{0x1a79,0xe6},
    {0x1a7a,0xe6},{0x1a7b,0xe6},{0x1a7c,0xe6},{0x1a7f,0xdc},{0x1ab0,0xe6},
    {0x1ab1,0xe6},{0x1ab2,0xe6},{0x1ab3,0xe6},{0x1ab4,0xe6},{0x1ab5,0xdc},
    {0x1ab6,0xdc},{0x1ab7,0xdc},{0x1ab8,0xdc},{0x1ab9,0xdc},{0x1aba,0xdc},
    {0x1abb,0xe6},{0x1abc,0xe6},{0x1abd,0xdc},{0x1abf,0xdc},{0x1ac0,0xdc},
    {0x1ac1,0xe6},{0x1ac2,0xe6},{0x1ac3,0xdc},{0x1ac4,0xdc},{0x1ac5,0xe6},
    {0x1ac6,0xe6},{0x1ac7,0xe6},{0x1ac8,0xe6},{0x1ac9,0xe6},{0x1aca,0xdc},
    {0x1acb,0xe6},{0x1acc,0xe6},{0x1acd,0xe6},{0x1ace,0xe6},{0x1b34,0x7},
    {0x1b44,0x9},{0x1b6b,0xe6},{0x1b6c,0xdc},{0x1b6d,0xe6},{0x1b6e,0xe6},
    {0x1b6f,0xe6},{0x1b70,0xe6},{0x1b71,0xe6},{0x1b72,0xe6},{0x1b73,0xe6},
    {0x1baa,0x9},{0x1bab,0x9},{0x1be6,0x7},{0x1bf2,0x9},{0x1bf3,0x9},
    {0x1c37,0x7},{0x1cd0,0xe6},{0x1cd1,0xe6},{0x1cd2,0xe6},{0x1cd4,0x1},
    {0x1cd5,0xdc},{0x1cd6,0xdc},{0x1cd7,0xdc},{0x1cd8,0xdc},{0x1cd9,0xdc},
    {0x1cda,0xe6},{0x1cdb,0xe6},{0x1cdc,0xdc},{0x1cdd,0xdc},{0x1cde,0xdc},
    {0x1cdf,0xdc},{0x1ce0,0xe6},{0x1ce2,0x1},{0x1ce3,0x1},{0x1ce4,0x1},
    {0x1ce5,0x1},{0x1ce6,0x1},{0x1ce7,0x1},{0x1ce8,0x1},{0x1ced,0xdc},
    {0x1cf4,0xe6},{0x1cf8,0xe6},{0x1cf9,0xe6},{0x1dc0,0xe6},{0x1dc1,0xe6},
    {0x1dc2,0xdc},{0x1dc3,0xe6},{0x1dc4,0xe6},{0x1dc5,0xe6},{0x1dc6,0xe6},
    {0x1dc7,0xe6},{0x1dc8,0xe6},{0x1dc9,0xe6},{0x1dca,0xdc},{0x1dcb,0xe6},
    {0x1dcc,0xe6},{0x1dcd,0xea},{0x1dce,0xd6},{0x1dcf,0xdc},{0x1dd0,0xca},
    {0x1dd1,0xe6},{0x1dd2,0xe6},{0x1dd3,0xe6},{0x1dd4,0xe6},{0x1dd5,0xe6},
    {0x1dd6,0xe6},{0x1dd7,0xe6},{0x1dd8,0xe6},{0x1dd9,0xe6},{0x1dda,0xe6},
    {0x1ddb,0xe6},{0x1ddc,0xe6},{0x1ddd,0xe6},{0x1dde,0xe6},{0x1ddf,0xe6},
    {0x1de0,0xe6},{0x1de1,0xe6},{0x1de2,0xe6},{0x1de3,0xe6},{0x1de4,0xe6},
    {0x1de5,0xe6},{0x1de6,0xe6},{0x1de7,0xe6},{0x1de8,0xe6},{0x1de9,0xe6},
    {0x1dea,0xe6},{0x1deb,0xe6},{0x1dec,0xe6},{0x1ded,0xe6},{0x1dee,0xe6},
    {0x1def,0xe6},{0x1df0,0xe6},{0x1df1,0xe6},{0x1df2,0xe6},{0x1df3,0xe6},
    {0x1df4,0xe6},{0x1df5,0xe6},{0x1df6,0xe8},{0x1df7,0xe4},{0x1df8,0xe4},
    {0x1df9,0xdc},{0x1dfa,0xda},{0x1dfb,0xe6},{0x1dfc,0xe9},{0x1dfd,0xdc},
    {0x1dfe,0xe6},{0x1dff,0xdc},{0x20d0,0xe6},{0x20d1,0xe6},{0x20d2,0x1},
    {0x20d3,0x1},{0x20d4,0xe6},{0x20d5,0xe6},{0x20d6,0xe6},{0x20d7,0xe6},
    {0x20d8,0x1},{0x20d9,0x1},{0x20da,0x1},{0x20db,0xe6},{0x20dc,0xe6},
    {0x20e1,0xe6},{0x20e5,0x1},{0x20e6,0x1},{0x20e7,0xe6},{0x20e8,0xdc},
    {0x20e9,0xe6},{0x20ea,0x1},{0x20eb,0x1},{0x20ec,0xdc},{0x20ed,0xdc},
    {0x20ee,0xdc},{0x20ef,0xdc},{0x20f0,0xe6},{0x2cef,0xe6},{0x2cf0,0xe6},
    {0x2cf1,0xe6},{0x2d7f,0x9},{0x2de0,0xe6},{0x2de1,0xe6},{0x2de2,0xe6},
    {0x2de3,0xe6},{0x2de4,0xe6},{0x2de5,0xe6},{0x2de6,0xe6},{0x2de7,0xe6},
    {0x2de8,0xe6},{0x2de9,0xe6},{0x2dea,0xe6},{0x2deb,0xe6},{0x2dec,0xe6},
    {0x2ded,0xe6},{0x2dee,0xe6},{0x2def,0xe6},{0x2df0,0xe6},{0x2df1,0xe6},
    {0x2df2,0xe6},{0x2df3,0xe6},{0x2df4,0xe6},{0x2df5,0xe6},{0x2df6,0xe6},
    {0x2df7,0xe6},{0x2df8,0xe6},{0x2df9,0xe6},{0x2dfa,0xe6},{0x2dfb,0xe6},
    {0x2dfc,0xe6},{0x2dfd,0xe6},{0x2dfe,0xe6},{0x2dff,0xe6},{0x302a,0xda},
    {0x302b,0xe4},{0x302c,0xe8},{0x302d,0xde},{0x302e,0xe0},{0x302f,0xe0},
    {0x3099,0x8},{0x309a,0x8},{0xa66f,0xe6},{0xa674,0xe6},{0xa675,0xe6},
    {0xa676,0xe6},{0xa677,0xe6},{0xa678,0xe6},{0xa679,0xe6},{0xa67a,0xe6},
    {0xa67b,0xe6},{0xa67c,0xe6},{0xa67d,0xe6},{0xa69e,0xe6},{0xa69f,0xe6},
    {0xa6f0,0xe6},{0xa6f1,0xe6},{0xa806,0x9},{0xa82c,0x9},{0xa8c4,0x9},
    {0xa8e0,0xe6},{0xa8e1,0xe6},{0xa8e2,0xe6},{0xa8e3,0xe6},{0xa8e4,0xe6},
    {0xa8e5,0xe6},{0xa8e6,0xe6},{0xa8e7,0xe6},{0xa8e8,0xe6},{0xa8e9,0xe6},
    {0xa8ea,0xe6},{0xa8eb,0xe6},{0xa8ec,0xe6},{0xa8ed,0xe6},{0xa8ee,0xe6},
    {0xa8ef,0xe6},{0xa8f0,0xe6},{0xa8f1,0xe6},{0xa92b,0xdc},{0xa92c,0xdc},
    {0xa92d,0xdc},{0xa953,0x9},{0xa9b3,0x7},{0xa9c0,0x9},{0xaab0,0xe6},
    {0xaab2,0xe6},{0xaab3,0xe6},{0xaab4,0xdc},{0xaab7,0xe6},{0xaab8,0xe6},
    {0xaabe,0xe6},{0xaabf,0xe6},{0xaac1,0xe6},{0xaaf6,0x9},{0xabed,0x9},
    {0xfb1e,0x1a},{0xfe20,0xe6},{0xfe21,0xe6},{0xfe22,0xe6},{0xfe23,0xe6},
    {0xfe24,0xe6},{0xfe25,0xe6},{0xfe26,0xe6},{0xfe27,0xdc},{0xfe28,0xdc},
    {0xfe29,0xdc},{0xfe2a,0xdc},{0xfe2b,0xdc},{0xfe2c,0xdc},{0xfe2d,0xdc},
    {0xfe2e,0xe6},{0xfe2f,0xe6},{0x101fd,0xdc},{0x102e0,0xdc},{0x10376,0xe6},
    {0x10377,0xe6},{0x10378,0xe6},{0x10379,0xe6},{0x1037a,0xe6},{0x10a0d,0xdc},
    {0x10a0f,0xe6},{0x10a38,0xe6},{0x10a39,0x1},{0x10a3a,0xdc},{0x10a3f,0x9},
    {0x10ae5,0xe6},{0x10ae6,0xdc},{0x10d24,0xe6},{0x10d25,0xe6},{0x10d26,0xe6},
    {0x10d27,0xe6},{0x10eab,0xe6},{0x10eac,0xe6},{0x10efd,0xdc},{0x10efe,0xdc},
    {0x10eff,0xdc},{0x10f46,0xdc},{0x10f47,0xdc},{0x10f48,0xe6},{0x10f49,0xe6},
    {0x10f4a,0xe6},{0x10f4b,0xdc},{0x10f4c,0xe6},{0x10f4d,0xdc},{0x10f4e,0xdc},
    {0x10f4f,0xdc},{0x10f50,0xdc},{0x10f82,0xe6},{0x10f83,0xdc},{0x10f84,0xe6},
    {0x10f85,0xdc},{0x11046,0x9},{0x11070,0x9},{0x1107f,0x9},{0x110b9,0x9},
    {0x110ba,0x7},{0x11100,0xe6},{0x11101,0xe6},{0x11102,0xe6},{0x11133,0x9},
    {0x11134,0x9},{0x11173,0x7},{0x111c0,0x9},{0x111ca,0x7},{0x11235,0x9},
    {0x11236,0x7},{0x112e9,0x7},{0x112ea,0x9},{0x1133b,0x7},{0x1133c,0x7},
    {0x1134d,0x9},{0x11366,0xe6},{0x11367,0xe6},{0x11368,0xe6},{0x11369,0xe6},
    {0x1136a,0xe6},{0x1136b,0xe6},{0x1136c,0xe6},{0x11370,0xe6},{0x11371,0xe6},
    {0x11372,0xe6},{0x11373,0xe6},{0x11374,0xe6},{0x11442,0x9},{0x11446,0x7},
    {0x1145e,0xe6},{0x114c2,0x9},{0x114c3,0x7},{0x115bf,0x9},{0x115c0,0x7},
    {0x1163f,0x9},{0x116b6,0x9},{0x116b7,0x7},{0x1172b,0x9},{0x11839,0x9},
    {0x1183a,0x7},{0x1193d,0x9},{0x1193e,0x9},{0x11943,0x7},{0x119e0,0x9},
    {0x11a34,0x9},{0x11a47,0x9},{0x11a99,0x9},{0x11c3f,0x9},{0x11d42,0x7},
    {0x11d44,0x9},{0x11d45,0x9},{0x11d97,0x9},{0x11f41,0x9},{0x11f42,0x9},
    {0x16af0,0x1},{0x16af1,0x1},{0x16af2,0x1},{0x16af3,0x1},{0x16af4,0x1},
    {0x16b30,0xe6},{0x16b31,0xe6},{0x16b32,0xe6},{0x16b33,0xe6},{0x16b34,0xe6},
    {0x16b35,0xe6},{0x16b36,0xe6},{0x16ff0,0x6},{0x16ff1,0x6},{0x1bc9e,0x1},
    {0x1d165,0xd8},{0x1d166,0xd8},{0x1d167,0x1},{0x1d168,0x1},{0x1d169,0x1},
    {0x1d16d,0xe2},{0x1d16e,0xd8},{0x1d16f,0xd8},{0x1d170,0xd8},{0x1d171,0xd8},
    {0x1d172,0xd8},{0x1d17b,0xdc},{0x1d17c,0xdc},{0x1d17d,0xdc},{0x1d17e,0xdc},
    {0x1d17f,0xdc},{0x1d180,0xdc},{0x1d181,0xdc},{0x1d182,0xdc},{0x1d185,0xe6},
    {0x1d186,0xe6},{0x1d187,0xe6},{0x1d188,0xe6},{0x1d189,0xe6},{0x1d18a,0xdc},
    {0x1d18b,0xdc},{0x1d1aa,0xe6},{0x1d1ab,0xe6},{0x1d1ac,0xe6},{0x1d1ad,0xe6},
    {0x1d242,0xe6},{0x1d243,0xe6},{0x1d244,0xe6},{0x1e000,0xe6},{0x1e001,0xe6},
    {0x1e002,0xe6},{0x1e003,0xe6},{0x1e004,0xe6},{0x1e005,0xe6},{0x1e006,0xe6},
    {0x1e008,0xe6},{0x1e009,0xe6},{0x1e00a,0xe6},{0x1e00b,0xe6},{0x1e00c,0xe6},
    {0x1e00d,0xe6},{0x1e00e,0xe6},{0x1e00f,0xe6},{0x1e010,0xe6},{0x1e011,0xe6},
    {0x1e012,0xe6},{0x1e013,0xe6},{0x1e014,0xe6},{0x1e015,0xe6},{0x1e016,0xe6},
    {0x1e017,0xe6},{0x1e018,0xe6},{0x1e01b,0xe6},{0x1e01c,0xe6},{0x1e01d,0xe6},
    {0x1e01e,0xe6},{0x1e01f,0xe6},{0x1e020,0xe6},{0x1e021,0xe6},{0x1e023,0xe6},
    {0x1e024,0xe6},{0x1e026,0xe6},{0x1e027,0xe6},{0x1e028,0xe6},{0x1e029,0xe6},
    {0x1e02a,0xe6},{0x1e08f,0xe6},{0x1e130,0xe6},{0x1e131,0xe6},{0x1e132,0xe6},
    {0x1e133,0xe6},{0x1e134,0xe6},{0x1e135,0xe6},{0x1e136,0xe6},{0x1e2ae,0xe6},
    {0x1e2ec,0xe6},{0x1e2ed,0xe6},{0x1e2ee,0xe6},{0x1e2ef,0xe6},{0x1e4ec,0xe8},
    {0x1e4ed,0xe8},{0x1e4ee,0xdc},{0x1e4ef,0xe6},{0x1e8d0,0xdc},{0x1e8d1,0xdc},
    {0x1e8d2,0xdc},{0x1e8d3,0xdc},{0x1e8d4,0xdc},{0x1e8d5,0xdc},{0x1e8d6,0xdc},
    {0x1e944,0xe6},{0x1e945,0xe6},{0x1e946,0xe6},{0x1e947,0xe6},{0x1e948,0xe6},
    {0x1e949,0xe6},{0x1e94a,0x7},
};
static const struct { uint32_t a,b,cp; } so_nfc_comp[]={
    {0x3c,0x338,0x226e},{0x3d,0x338,0x2260},{0x3e,0x338,0x226f},{0x41,0x300,0xc0},{0x41,0x301,0xc1},
    {0x41,0x302,0xc2},{0x41,0x303,0xc3},{0x41,0x304,0x100},{0x41,0x306,0x102},{0x41,0x307,0x226},
    {0x41,0x308,0xc4},{0x41,0x309,0x1ea2},{0x41,0x30a,0xc5},{0x41,0x30c,0x1cd},{0x41,0x30f,0x200},
    {0x41,0x311,0x202},{0x41,0x323,0x1ea0},{0x41,0x325,0x1e00},{0x41,0x328,0x104},{0x42,0x307,0x1e02},
    {0x42,0x323,0x1e04},{0x42,0x331,0x1e06},{0x43,0x301,0x106},{0x43,0x302,0x108},{0x43,0x307,0x10a},
    {0x43,0x30c,0x10c},{0x43,0x327,0xc7},{0x44,0x307,0x1e0a},{0x44,0x30c,0x10e},{0x44,0x323,0x1e0c},
    {0x44,0x327,0x1e10},{0x44,0x32d,0x1e12},{0x44,0x331,0x1e0e},{0x45,0x300,0xc8},{0x45,0x301,0xc9},
    {0x45,0x302,0xca},{0x45,0x303,0x1ebc},{0x45,0x304,0x112},{0x45,0x306,0x114},{0x45,0x307,0x116},
    {0x45,0x308,0xcb},{0x45,0x309,0x1eba},{0x45,0x30c,0x11a},{0x45,0x30f,0x204},{0x45,0x311,0x206},
    {0x45,0x323,0x1eb8},{0x45,0x327,0x228},{0x45,0x328,0x118},{0x45,0x32d,0x1e18},{0x45,0x330,0x1e1a},
    {0x46,0x307,0x1e1e},{0x47,0x301,0x1f4},{0x47,0x302,0x11c},{0x47,0x304,0x1e20},{0x47,0x306,0x11e},
    {0x47,0x307,0x120},{0x47,0x30c,0x1e6},{0x47,0x327,0x122},{0x48,0x302,0x124},{0x48,0x307,0x1e22},
    {0x48,0x308,0x1e26},{0x48,0x30c,0x21e},{0x48,0x323,0x1e24},{0x48,0x327,0x1e28},{0x48,0x32e,0x1e2a},
    {0x49,0x300,0xcc},{0x49,0x301,0xcd},{0x49,0x302,0xce},{0x49,0x303,0x128},{0x49,0x304,0x12a},
    {0x49,0x306,0x12c},{0x49,0x307,0x130},{0x49,0x308,0xcf},{0x49,0x309,0x1ec8},{0x49,0x30c,0x1cf},
    {0x49,0x30f,0x208},{0x49,0x311,0x20a},{0x49,0x323,0x1eca},{0x49,0x328,0x12e},{0x49,0x330,0x1e2c},
    {0x4a,0x302,0x134},{0x4b,0x301,0x1e30},{0x4b,0x30c,0x1e8},{0x4b,0x323,0x1e32},{0x4b,0x327,0x136},
    {0x4b,0x331,0x1e34},{0x4c,0x301,0x139},{0x4c,0x30c,0x13d},{0x4c,0x323,0x1e36},{0x4c,0x327,0x13b},
    {0x4c,0x32d,0x1e3c},{0x4c,0x331,0x1e3a},{0x4d,0x301,0x1e3e},{0x4d,0x307,0x1e40},{0x4d,0x323,0x1e42},
    {0x4e,0x300,0x1f8},{0x4e,0x301,0x143},{0x4e,0x303,0xd1},{0x4e,0x307,0x1e44},{0x4e,0x30c,0x147},
    {0x4e,0x323,0x1e46},{0x4e,0x327,0x145},{0x4e,0x32d,0x1e4a},{0x4e,0x331,0x1e48},{0x4f,0x300,0xd2},
    {0x4f,0x301,0xd3},{0x4f,0x302,0xd4},{0x4f,0x303,0xd5},{0x4f,0x304,0x14c},{0x4f,0x306,0x14e},
    {0x4f,0x307,0x22e},{0x4f,0x308,0xd6},{0x4f,0x309,0x1ece},{0x4f,0x30b,0x150},{0x4f,0x30c,0x1d1},
    {0x4f,0x30f,0x20c},{0x4f,0x311,0x20e},{0x4f,0x31b,0x1a0},{0x4f,0x323,0x1ecc},{0x4f,0x328,0x1ea},
    {0x50,0x301,0x1e54},{0x50,0x307,0x1e56},{0x52,0x301,0x154},{0x52,0x307,0x1e58},{0x52,0x30c,0x158},
    {0x52,0x30f,0x210},{0x52,0x311,0x212},{0x52,0x323,0x1e5a},{0x52,0x327,0x156},{0x52,0x331,0x1e5e},
    {0x53,0x301,0x15a},{0x53,0x302,0x15c},{0x53,0x307,0x1e60},{0x53,0x30c,0x160},{0x53,0x323,0x1e62},
    {0x53,0x326,0x218},{0x53,0x327,0x15e},{0x54,0x307,0x1e6a},{0x54,0x30c,0x164},{0x54,0x323,0x1e6c},
    {0x54,0x326,0x21a},{0x54,0x327,0x162},{0x54,0x32d,0x1e70},{0x54,0x331,0x1e6e},{0x55,0x300,0xd9},
    {0x55,0x301,0xda},{0x55,0x302,0xdb},{0x55,0x303,0x168},{0x55,0x304,0x16a},{0x55,0x306,0x16c},
    {0x55,0x308,0xdc},{0x55,0x309,0x1ee6},{0x55,0x30a,0x16e},{0x55,0x30b,0x170},{0x55,0x30c,0x1d3},
    {0x55,0x30f,0x214},{0x55,0x311,0x216},{0x55,0x31b,0x1af},{0x55,0x323,0x1ee4},{0x55,0x324,0x1e72},
    {0x55,0x328,0x172},{0x55,0x32d,0x1e76},{0x55,0x330,0x1e74},{0x56,0x303,0x1e7c},{0x56,0x323,0x1e7e},
    {0x57,0x300,0x1e80},{0x57,0x301,0x1e82},{0x57,0x302,0x174},{0x57,0x307,0x1e86},{0x57,0x308,0x1e84},
    {0x57,0x323,0x1e88},{0x58,0x307,0x1e8a},{0x58,0x308,0x1e8c},{0x59,0x300,0x1ef2},{0x59,0x301,0xdd},
    {0x59,0x302,0x176},{0x59,0x303,0x1ef8},{0x59,0x304,0x232},{0x59,0x307,0x1e8e},{0x59,0x308,0x178},
    {0x59,0x309,0x1ef6},{0x59,0x323,0x1ef4},{0x5a,0x301,0x179},{0x5a,0x302,0x1e90},{0x5a,0x307,0x17b},
    {0x5a,0x30c,0x17d},{0x5a,0x323,0x1e92},{0x5a,0x331,0x1e94},{0x61,0x300,0xe0},{0x61,0x301,0xe1},
    {0x61,0x302,0xe2},{0x61,0x303,0xe3},{0x61,0x304,0x101},{0x61,0x306,0x103},{0x61,0x307,0x227},
    {0x61,0x308,0xe4},{0x61,0x309,0x1ea3},{0x61,0x30a,0xe5},{0x61,0x30c,0x1ce},{0x61,0x30f,0x201},
    {0x61,0x311,0x203},{0x61,0x323,0x1ea1},{0x61,0x325,0x1e01},{0x61,0x328,0x105},{0x62,0x307,0x1e03},
    {0x62,0x323,0x1e05},{0x62,0x331,0x1e07},{0x63,0x301,0x107},{0x63,0x302,0x109},{0x63,0x307,0x10b},
    {0x63,0x30c,0x10d},{0x63,0x327,0xe7},{0x64,0x307,0x1e0b},{0x64,0x30c,0x10f},{0x64,0x323,0x1e0d},
    {0x64,0x327,0x1e11},{0x64,0x32d,0x1e13},{0x64,0x331,0x1e0f},{0x65,0x300,0xe8},{0x65,0x301,0xe9},
    {0x65,0x302,0xea},{0x65,0x303,0x1ebd},{0x65,0x304,0x113},{0x65,0x306,0x115},{0x65,0x307,0x117},
    {0x65,0x308,0xeb},{0x65,0x309,0x1ebb},{0x65,0x30c,0x11b},{0x65,0x30f,0x205},{0x65,0x311,0x207},
    {0x65,0x323,0x1eb9},{0x65,0x327,0x229},{0x65,0x328,0x119},{0x65,0x32d,0x1e19},{0x65,0x330,0x1e1b},
    {0x66,0x307,0x1e1f},{0x67,0x301,0x1f5},{0x67,0x302,0x11d},{0x67,0x304,0x1e21},{0x67,0x306,0x11f},
    {0x67,0x307,0x121},{0x67,0x30c,0x1e7},{0x67,0x327,0x123},{0x68,0x302,0x125},{0x68,0x307,0x1e23},
    {0x68,0x308,0x1e27},{0x68,0x30c,0x21f},{0x68,0x323,0x1e25},{0x68,0x327,0x1e29},{0x68,0x32e,0x1e2b},
    {0x68,0x331,0x1e96},{0x69,0x300,0xec},{0x69,0x301,0xed},{0x69,0x302,0xee},{0x69,0x303,0x129},
    {0x69,0x304,0x12b},{0x69,0x306,0x12d},{0x69,0x308,0xef},{0x69,0x309,0x1ec9},{0x69,0x30c,0x1d0},
    {0x69,0x30f,0x209},{0x69,0x311,0x20b},{0x69,0x323,0x1ecb},{0x69,0x328,0x12f},{0x69,0x330,0x1e2d},
    {0x6a,0x302,0x135},{0x6a,0x30c,0x1f0},{0x6b,0x301,0x1e31},{0x6b,0x30c,0x1e9},{0x6b,0x323,0x1e33},
    {0x6b,0x327,0x137},{0x6b,0x331,0x1e35},{0x6c,0x301,0x13a},{0x6c,0x30c,0x13e},{0x6c,0x323,0x1e37},
    {0x6c,0x327,0x13c},{0x6c,0x32d,0x1e3d},{0x6c,0x331,0x1e3b},{0x6d,0x301,0x1e3f},{0x6d,0x307,0x1e41},
    {0x6d,0x323,0x1e43},{0x6e,0x300,0x1f9},{0x6e,0x301,0x144},{0x6e,0x303,0xf1},{0x6e,0x307,0x1e45},
    {0x6e,0x30c,0x148},{0x6e,0x323,0x1e47},{0x6e,0x327,0x146},{0x6e,0x32d,0x1e4b},{0x6e,0x331,0x1e49},
    {0x6f,0x300,0xf2},{0x6f,0x301,0xf3},{0x6f,0x302,0xf4},{0x6f,0x303,0xf5},{0x6f,0x304,0x14d},
    {0x6f,0x306,0x14f},{0x6f,0x307,0x22f},{0x6f,0x308,0xf6},{0x6f,0x309,0x1ecf},{0x6f,0x30b,0x151},
    {0x6f,0x30c,0x1d2},{0x6f,0x30f,0x20d},{0x6f,0x311,0x20f},{0x6f,0x31b,0x1a1},{0x6f,0x323,0x1ecd},
    {0x6f,0x328,0x1eb},{0x70,0x301,0x1e55},{0x70,0x307,0x1e57},{0x72,0x301,0x155},{0x72,0x307,0x1e59},
    {0x72,0x30c,0x159},{0x72,0x30f,0x211},{0x72,0x311,0x213},{0x72,0x323,0x1e5b},{0x72,0x327,0x157},
    {0x72,0x331,0x1e5f},{0x73,0x301,0x15b},{0x73,0x302,0x15d},{0x73,0x307,0x1e61},{0x73,0x30c,0x161},
    {0x73,0x323,0x1e63},{0x73,0x326,0x219},{0x73,0x327,0x15f},{0x74,0x307,0x1e6b},{0x74,0x308,0x1e97},
    {0x74,0x30c,0x165},{0x74,0x323,0x1e6d},{0x74,0x326,0x21b},{0x74,0x327,0x163},{0x74,0x32d,0x1e71},
    {0x74,0x331,0x1e6f},{0x75,0x300,0xf9},{0x75,0x301,0xfa},{0x75,0x302,0xfb},{0x75,0x303,0x169},
    {0x75,0x304,0x16b},{0x75,0x306,0x16d},{0x75,0x308,0xfc},{0x75,0x309,0x1ee7},{0x75,0x30a,0x16f},
    {0x75,0x30b,0x171},{0x75,0x30c,0x1d4},{0x75,0x30f,0x215},{0x75,0x311,0x217},{0x75,0x31b,0x1b0},
    {0x75,0x323,0x1ee5},{0x75,0x324,0x1e73},{0x75,0x328,0x173},{0x75,0x32d,0x1e77},{0x75,0x330,0x1e75},
    {0x76,0x303,0x1e7d},{0x76,0x323,0x1e7f},{0x77,0x300,0x1e81},{0x77,0x301,0x1e83},{0x77,0x302,0x175},
    {0x77,0x307,0x1e87},{0x77,0x308,0x1e85},{0x77,0x30a,0x1e98},{0x77,0x323,0x1e89},{0x78,0x307,0x1e8b},
    {0x78,0x308,0x1e8d},{0x79,0x300,0x1ef3},{0x79,0x301,0xfd},{0x79,0x302,0x177},{0x79,0x303,0x1ef9},
    {0x79,0x304,0x233},{0x79,0x307,0x1e8f},{0x79,0x308,0xff},{0x79,0x309,0x1ef7},{0x79,0x30a,0x1e99},
    {0x79,0x323,0x1ef5},{0x7a,0x301,0x17a},{0x7a,0x302,0x1e91},{0x7a,0x307,0x17c},{0x7a,0x30c,0x17e},
    {0x7a,0x323,0x1e93},{0x7a,0x331,0x1e95},{0xa8,0x300,0x1fed},{0xa8,0x301,0x385},{0xa8,0x342,0x1fc1},
    {0xc2,0x300,0x1ea6},{0xc2,0x301,0x1ea4},{0xc2,0x303,0x1eaa},{0xc2,0x309,0x1ea8},{0xc4,0x304,0x1de},
    {0xc5,0x301,0x1fa},{0xc6,0x301,0x1fc},{0xc6,0x304,0x1e2},{0xc7,0x301,0x1e08},{0xca,0x300,0x1ec0},
    {0xca,0x301,0x1ebe},{0xca,0x303,0x1ec4},{0xca,0x309,0x1ec2},{0xcf,0x301,0x1e2e},{0xd4,0x300,0x1ed2},
    {0xd4,0x301,0x1ed0},{0xd4,0x303,0x1ed6},{0xd4,0x309,0x1ed4},{0xd5,0x301,0x1e4c},{0xd5,0x304,0x22c},
    {0xd5,0x308,0x1e4e},{0xd6,0x304,0x22a},{0xd8,0x301,0x1fe},{0xdc,0x300,0x1db},{0xdc,0x301,0x1d7},
    {0xdc,0x304,0x1d5},{0xdc,0x30c,0x1d9},{0xe2,0x300,0x1ea7},{0xe2,0x301,0x1ea5},{0xe2,0x303,0x1eab},
    {0xe2,0x309,0x1ea9},{0xe4,0x304,0x1df},{0xe5,0x301,0x1fb},{0xe6,0x301,0x1fd},{0xe6,0x304,0x1e3},
    {0xe7,0x301,0x1e09},{0xea,0x300,0x1ec1},{0xea,0x301,0x1ebf},{0xea,0x303,0x1ec5},{0xea,0x309,0x1ec3},
    {0xef,0x301,0x1e2f},{0xf4,0x300,0x1ed3},{0xf4,0x301,0x1ed1},{0xf4,0x303,0x1ed7},{0xf4,0x309,0x1ed5},
    {0xf5,0x301,0x1e4d},{0xf5,0x304,0x22d},{0xf5,0x308,0x1e4f},{0xf6,0x304,0x22b},{0xf8,0x301,0x1ff},
    {0xfc,0x300,0x1dc},{0xfc,0x301,0x1d8},{0xfc,0x304,0x1d6},{0xfc,0x30c,0x1da},{0x102,0x300,0x1eb0},
    {0x102,0x301,0x1eae},{0x102,0x303,0x1eb4},{0x102,0x309,0x1eb2},{0x103,0x300,0x1eb1},{0x103,0x301,0x1eaf},
    {0x103,0x303,0x1eb5},{0x103,0x309,0x1eb3},{0x112,0x300,0x1e14},{0x112,0x301,0x1e16},{0x113,0x300,0x1e15},
    {0x113,0x301,0x1e17},{0x14c,0x300,0x1e50},{0x14c,0x301,0x1e52},{0x14d,0x300,0x1e51},{0x14d,0x301,0x1e53},
    {0x15a,0x307,0x1e64},{0x15b,0x307,0x1e65},{0x160,0x307,0x1e66},{0x161,0x307,0x1e67},{0x168,0x301,0x1e78},
    {0x169,0x301,0x1e79},{0x16a,0x308,0x1e7a},{0x16b,0x308,0x1e7b},{0x17f,0x307,0x1e9b},{0x1a0,0x300,0x1edc},
    {0x1a0,0x301,0x1eda},{0x1a0,0x303,0x1ee0},{0x1a0,0x309,0x1ede},{0x1a0,0x323,0x1ee2},{0x1a1,0x300,0x1edd},
    {0x1a1,0x301,0x1edb},{0x1a1,0x303,0x1ee1},{0x1a1,0x309,0x1edf},{0x1a1,0x323,0x1ee3},{0x1af,0x300,0x1eea},
    {0x1af,0x301,0x1ee8},{0x1af,0x303,0x1eee},{0x1af,0x309,0x1eec},{0x1af,0x323,0x1ef0},{0x1b0,0x300,0x1eeb},
    {0x1b0,0x301,0x1ee9},{0x1b0,0x303,0x1eef},{0x1b0,0x309,0x1eed},{0x1b0,0x323,0x1ef1},{0x1b7,0x30c,0x1ee},
    {0x1ea,0x304,0x1ec},{0x1eb,0x304,0x1ed},{0x226,0x304,0x1e0},{0x227,0x304,0x1e1},{0x228,0x306,0x1e1c},
    {0x229,0x306,0x1e1d},{0x22e,0x304,0x230},{0x22f,0x304,0x231},{0x292,0x30c,0x1ef},{0x391,0x300,0x1fba},
    {0x391,0x301,0x386},{0x391,0x304,0x1fb9},{0x391,0x306,0x1fb8},{0x391,0x313,0x1f08},{0x391,0x314,0x1f09},
    {0x391,0x345,0x1fbc},{0x395,0x300,0x1fc8},{0x395,0x301,0x388},{0x395,0x313,0x1f18},{0x395,0x314,0x1f19},
    {0x397,0x300,0x1fca},{0x397,0x301,0x389},{0x397,0x313,0x1f28},{0x397,0x314,0x1f29},{0x397,0x345,0x1fcc},
    {0x399,0x300,0x1fda},{0x399,0x301,0x38a},{0x399,0x304,0x1fd9},{0x399,0x306,0x1fd8},{0x399,0x308,0x3aa},
    {0x399,0x313,0x1f38},{0x399,0x314,0x1f39},{0x39f,0x300,0x1ff8},{0x39f,0x301,0x38c},{0x39f,0x313,0x1f48},
    {0x39f,0x314,0x1f49},{0x3a1,0x314,0x1fec},{0x3a5,0x300,0x1fea},{0x3a5,0x301,0x38e},{0x3a5,0x304,0x1fe9},
    {0x3a5,0x306,0x1fe8},{0x3a5,0x308,0x3ab},{0x3a5,0x314,0x1f59},{0x3a9,0x300,0x1ffa},{0x3a9,0x301,0x38f},
    {0x3a9,0x313,0x1f68},{0x3a9,0x314,0x1f69},{0x3a9,0x345,0x1ffc},{0x3ac,0x345,0x1fb4},{0x3ae,0x345,0x1fc4},
    {0x3b1,0x300,0x1f70},{0x3b1,0x301,0x3ac},{0x3b1,0x304,0x1fb1},{0x3b1,0x306,0x1fb0},{0x3b1,0x313,0x1f00},
    {0x3b1,0x314,0x1f01},{0x3b1,0x342,0x1fb6},{0x3b1,0x345,0x1fb3},{0x3b5,0x300,0x1f72},{0x3b5,0x301,0x3ad},
    {0x3b5,0x313,0x1f10},{0x3b5,0x314,0x1f11},{0x3b7,0x300,0x1f74},{0x3b7,0x301,0x3ae},{0x3b7,0x313,0x1f20},
    {0x3b7,0x314,0x1f21},{0x3b7,0x342,0x1fc6},{0x3b7,0x345,0x1fc3},{0x3b9,0x300,0x1f76},{0x3b9,0x301,0x3af},
    {0x3b9,0x304,0x1fd1},{0x3b9,0x306,0x1fd0},{0x3b9,0x308,0x3ca},{0x3b9,0x313,0x1f30},{0x3b9,0x314,0x1f31},
    {0x3b9,0x342,0x1fd6},{0x3bf,0x300,0x1f78},{0x3bf,0x301,0x3cc},{0x3bf,0x313,0x1f40},{0x3bf,0x314,0x1f41},
    {0x3c1,0x313,0x1fe4},{0x3c1,0x314,0x1fe5},{0x3c5,0x300,0x1f7a},{0x3c5,0x301,0x3cd},{0x3c5,0x304,0x1fe1},
    {0x3c5,0x306,0x1fe0},{0x3c5,0x308,0x3cb},{0x3c5,0x313,0x1f50},{0x3c5,0x314,0x1f51},{0x3c5,0x342,0x1fe6},
    {0x3c9,0x300,0x1f7c},{0x3c9,0x301,0x3ce},{0x3c9,0x313,0x1f60},{0x3c9,0x314,0x1f61},{0x3c9,0x342,0x1ff6},
    {0x3c9,0x345,0x1ff3},{0x3ca,0x300,0x1fd2},{0x3ca,0x301,0x390},{0x3ca,0x342,0x1fd7},{0x3cb,0x300,0x1fe2},
    {0x3cb,0x301,0x3b0},{0x3cb,0x342,0x1fe7},{0x3ce,0x345,0x1ff4},{0x3d2,0x301,0x3d3},{0x3d2,0x308,0x3d4},
    {0x406,0x308,0x407},{0x410,0x306,0x4d0},{0x410,0x308,0x4d2},{0x413,0x301,0x403},{0x415,0x300,0x400},
    {0x415,0x306,0x4d6},{0x415,0x308,0x401},{0x416,0x306,0x4c1},{0x416,0x308,0x4dc},{0x417,0x308,0x4de},
    {0x418,0x300,0x40d},{0x418,0x304,0x4e2},{0x418,0x306,0x419},{0x418,0x308,0x4e4},{0x41a,0x301,0x40c},
    {0x41e,0x308,0x4e6},{0x423,0x304,0x4ee},{0x423,0x306,0x40e},{0x423,0x308,0x4f0},{0x423,0x30b,0x4f2},
    {0x427,0x308,0x4f4},{0x42b,0x308,0x4f8},{0x42d,0x308,0x4ec},{0x430,0x306,0x4d1},{0x430,0x308,0x4d3},
    {0x433,0x301,0x453},{0x435,0x300,0x450},{0x435,0x306,0x4d7},{0x435,0x308,0x451},{0x436,0x306,0x4c2},
    {0x436,0x308,0x4dd},{0x437,0x308,0x4df},{0x438,0x300,0x45d},{0x438,0x304,0x4e3},{0x438,0x306,0x439},
    {0x438,0x308,0x4e5},{0x43a,0x301,0x45c},{0x43e,0x308,0x4e7},{0x443,0x304,0x4ef},{0x443,0x306,0x45e},
    {0x443,0x308,0x4f1},{0x443,0x30b,0x4f3},{0x447,0x308,0x4f5},{0x44b,0x308,0x4f9},{0x44d,0x308,0x4ed},
    {0x456,0x308,0x457},{0x474,0x30f,0x476},{0x475,0x30f,0x477},{0x4d8,0x308,0x4da},{0x4d9,0x308,0x4db},
    {0x4e8,0x308,0x4ea},{0x4e9,0x308,0x4eb},{0x627,0x653,0x622},{0x627,0x654,0x623},{0x627,0x655,0x625},
    {0x648,0x654,0x624},{0x64a,0x654,0x626},{0x6c1,0x654,0x6c2},{0x6d2,0x654,0x6d3},{0x6d5,0x654,0x6c0},
    {0x928,0x93c,0x929},{0x930,0x93c,0x931},{0x933,0x93c,0x934},{0x9c7,0x9be,0x9cb},{0x9c7,0x9d7,0x9cc},
    {0xb47,0xb3e,0xb4b},{0xb47,0xb56,0xb48},{0xb47,0xb57,0xb4c},{0xb92,0xbd7,0xb94},{0xbc6,0xbbe,0xbca},
    {0xbc6,0xbd7,0xbcc},{0xbc7,0xbbe,0xbcb},{0xc46,0xc56,0xc48},{0xcbf,0xcd5,0xcc0},{0xcc6,0xcc2,0xcca},
    {0xcc6,0xcd5,0xcc7},{0xcc6,0xcd6,0xcc8},{0xcca,0xcd5,0xccb},{0xd46,0xd3e,0xd4a},{0xd46,0xd57,0xd4c},
    {0xd47,0xd3e,0xd4b},{0xdd9,0xdca,0xdda},{0xdd9,0xdcf,0xddc},{0xdd9,0xddf,0xdde},{0xddc,0xdca,0xddd},
    {0x1025,0x102e,0x1026},{0x1b05,0x1b35,0x1b06},{0x1b07,0x1b35,0x1b08},{0x1b09,0x1b35,0x1b0a},{0x1b0b,0x1b35,0x1b0c},
    {0x1b0d,0x1b35,0x1b0e},{0x1b11,0x1b35,0x1b12},{0x1b3a,0x1b35,0x1b3b},{0x1b3c,0x1b35,0x1b3d},{0x1b3e,0x1b35,0x1b40},
    {0x1b3f,0x1b35,0x1b41},{0x1b42,0x1b35,0x1b43},{0x1e36,0x304,0x1e38},{0x1e37,0x304,0x1e39},{0x1e5a,0x304,0x1e5c},
    {0x1e5b,0x304,0x1e5d},{0x1e62,0x307,0x1e68},{0x1e63,0x307,0x1e69},{0x1ea0,0x302,0x1eac},{0x1ea0,0x306,0x1eb6},
    {0x1ea1,0x302,0x1ead},{0x1ea1,0x306,0x1eb7},{0x1eb8,0x302,0x1ec6},{0x1eb9,0x302,0x1ec7},{0x1ecc,0x302,0x1ed8},
    {0x1ecd,0x302,0x1ed9},{0x1f00,0x300,0x1f02},{0x1f00,0x301,0x1f04},{0x1f00,0x342,0x1f06},{0x1f00,0x345,0x1f80},
    {0x1f01,0x300,0x1f03},{0x1f01,0x301,0x1f05},{0x1f01,0x342,0x1f07},{0x1f01,0x345,0x1f81},{0x1f02,0x345,0x1f82},
    {0x1f03,0x345,0x1f83},{0x1f04,0x345,0x1f84},{0x1f05,0x345,0x1f85},{0x1f06,0x345,0x1f86},{0x1f07,0x345,0x1f87},
    {0x1f08,0x300,0x1f0a},{0x1f08,0x301,0x1f0c},{0x1f08,0x342,0x1f0e},{0x1f08,0x345,0x1f88},{0x1f09,0x300,0x1f0b},
    {0x1f09,0x301,0x1f0d},{0x1f09,0x342,0x1f0f},{0x1f09,0x345,0x1f89},{0x1f0a,0x345,0x1f8a},{0x1f0b,0x345,0x1f8b},
    {0x1f0c,0x345,0x1f8c},{0x1f0d,0x345,0x1f8d},{0x1f0e,0x345,0x1f8e},{0x1f0f,0x345,0x1f8f},{0x1f10,0x300,0x1f12},
    {0x1f10,0x301,0x1f14},{0x1f11,0x300,0x1f13},{0x1f11,0x301,0x1f15},{0x1f18,0x300,0x1f1a},{0x1f18,0x301,0x1f1c},
    {0x1f19,0x300,0x1f1b},{0x1f19,0x301,0x1f1d},{0x1f20,0x300,0x1f22},{0x1f20,0x301,0x1f24},{0x1f20,0x342,0x1f26},
    {0x1f20,0x345,0x1f90},{0x1f21,0x300,0x1f23},{0x1f21,0x301,0x1f25},{0x1f21,0x342,0x1f27},{0x1f21,0x345,0x1f91},
    {0x1f22,0x345,0x1f92},{0x1f23,0x345,0x1f93},{0x1f24,0x345,0x1f94},{0x1f25,0x345,0x1f95},{0x1f26,0x345,0x1f96},
    {0x1f27,0x345,0x1f97},{0x1f28,0x300,0x1f2a},{0x1f28,0x301,0x1f2c},{0x1f28,0x342,0x1f2e},{0x1f28,0x345,0x1f98},
    {0x1f29,0x300,0x1f2b},{0x1f29,0x301,0x1f2d},{0x1f29,0x342,0x1f2f},{0x1f29,0x345,0x1f99},{0x1f2a,0x345,0x1f9a},
    {0x1f2b,0x345,0x1f9b},{0x1f2c,0x345,0x1f9c},{0x1f2d,0x345,0x1f9d},{0x1f2e,0x345,0x1f9e},{0x1f2f,0x345,0x1f9f},
    {0x1f30,0x300,0x1f32},{0x1f30,0x301,0x1f34},{0x1f30,0x342,0x1f36},{0x1f31,0x300,0x1f33},{0x1f31,0x301,0x1f35},
    {0x1f31,0x342,0x1f37},{0x1f38,0x300,0x1f3a},{0x1f38,0x301,0x1f3c},{0x1f38,0x342,0x1f3e},{0x1f39,0x300,0x1f3b},
    {0x1f39,0x301,0x1f3d},{0x1f39,0x342,0x1f3f},{0x1f40,0x300,0x1f42},{0x1f40,0x301,0x1f44},{0x1f41,0x300,0x1f43},
    {0x1f41,0x301,0x1f45},{0x1f48,0x300,0x1f4a},{0x1f48,0x301,0x1f4c},{0x1f49,0x300,0x1f4b},{0x1f49,0x301,0x1f4d},
    {0x1f50,0x300,0x1f52},{0x1f50,0x301,0x1f54},{0x1f50,0x342,0x1f56},{0x1f51,0x300,0x1f53},{0x1f51,0x301,0x1f55},
    {0x1f51,0x342,0x1f57},{0x1f59,0x300,0x1f5b},{0x1f59,0x301,0x1f5d},{0x1f59,0x342,0x1f5f},{0x1f60,0x300,0x1f62},
    {0x1f60,0x301,0x1f64},{0x1f60,0x342,0x1f66},{0x1f60,0x345,0x1fa0},{0x1f61,0x300,0x1f63},{0x1f61,0x301,0x1f65},
    {0x1f61,0x342,0x1f67},{0x1f61,0x345,0x1fa1},{0x1f62,0x345,0x1fa2},{0x1f63,0x345,0x1fa3},{0x1f64,0x345,0x1fa4},
    {0x1f65,0x345,0x1fa5},{0x1f66,0x345,0x1fa6},{0x1f67,0x345,0x1fa7},{0x1f68,0x300,0x1f6a},{0x1f68,0x301,0x1f6c},
    {0x1f68,0x342,0x1f6e},{0x1f68,0x345,0x1fa8},{0x1f69,0x300,0x1f6b},{0x1f69,0x301,0x1f6d},{0x1f69,0x342,0x1f6f},
    {0x1f69,0x345,0x1fa9},{0x1f6a,0x345,0x1faa},{0x1f6b,0x345,0x1fab},{0x1f6c,0x345,0x1fac},{0x1f6d,0x345,0x1fad},
    {0x1f6e,0x345,0x1fae},{0x1f6f,0x345,0x1faf},{0x1f70,0x345,0x1fb2},{0x1f74,0x345,0x1fc2},{0x1f7c,0x345,0x1ff2},
    {0x1fb6,0x345,0x1fb7},{0x1fbf,0x300,0x1fcd},{0x1fbf,0x301,0x1fce},{0x1fbf,0x342,0x1fcf},{0x1fc6,0x345,0x1fc7},
    {0x1ff6,0x345,0x1ff7},{0x1ffe,0x300,0x1fdd},{0x1ffe,0x301,0x1fde},{0x1ffe,0x342,0x1fdf},{0x2190,0x338,0x219a},
    {0x2192,0x338,0x219b},{0x2194,0x338,0x21ae},{0x21d0,0x338,0x21cd},{0x21d2,0x338,0x21cf},{0x21d4,0x338,0x21ce},
    {0x2203,0x338,0x2204},{0x2208,0x338,0x2209},{0x220b,0x338,0x220c},{0x2223,0x338,0x2224},{0x2225,0x338,0x2226},
    {0x223c,0x338,0x2241},{0x2243,0x338,0x2244},{0x2245,0x338,0x2247},{0x2248,0x338,0x2249},{0x224d,0x338,0x226d},
    {0x2261,0x338,0x2262},{0x2264,0x338,0x2270},{0x2265,0x338,0x2271},{0x2272,0x338,0x2274},{0x2273,0x338,0x2275},
    {0x2276,0x338,0x2278},{0x2277,0x338,0x2279},{0x227a,0x338,0x2280},{0x227b,0x338,0x2281},{0x227c,0x338,0x22e0},
    {0x227d,0x338,0x22e1},{0x2282,0x338,0x2284},{0x2283,0x338,0x2285},{0x2286,0x338,0x2288},{0x2287,0x338,0x2289},
    {0x2291,0x338,0x22e2},{0x2292,0x338,0x22e3},{0x22a2,0x338,0x22ac},{0x22a8,0x338,0x22ad},{0x22a9,0x338,0x22ae},
    {0x22ab,0x338,0x22af},{0x22b2,0x338,0x22ea},{0x22b3,0x338,0x22eb},{0x22b4,0x338,0x22ec},{0x22b5,0x338,0x22ed},
    {0x3046,0x3099,0x3094},{0x304b,0x3099,0x304c},{0x304d,0x3099,0x304e},{0x304f,0x3099,0x3050},{0x3051,0x3099,0x3052},
    {0x3053,0x3099,0x3054},{0x3055,0x3099,0x3056},{0x3057,0x3099,0x3058},{0x3059,0x3099,0x305a},{0x305b,0x3099,0x305c},
    {0x305d,0x3099,0x305e},{0x305f,0x3099,0x3060},{0x3061,0x3099,0x3062},{0x3064,0x3099,0x3065},{0x3066,0x3099,0x3067},
    {0x3068,0x3099,0x3069},{0x306f,0x3099,0x3070},{0x306f,0x309a,0x3071},{0x3072,0x3099,0x3073},{0x3072,0x309a,0x3074},
    {0x3075,0x3099,0x3076},{0x3075,0x309a,0x3077},{0x3078,0x3099,0x3079},{0x3078,0x309a,0x307a},{0x307b,0x3099,0x307c},
    {0x307b,0x309a,0x307d},{0x309d,0x3099,0x309e},{0x30a6,0x3099,0x30f4},{0x30ab,0x3099,0x30ac},{0x30ad,0x3099,0x30ae},
    {0x30af,0x3099,0x30b0},{0x30b1,0x3099,0x30b2},{0x30b3,0x3099,0x30b4},{0x30b5,0x3099,0x30b6},{0x30b7,0x3099,0x30b8},
    {0x30b9,0x3099,0x30ba},{0x30bb,0x3099,0x30bc},{0x30bd,0x3099,0x30be},{0x30bf,0x3099,0x30c0},{0x30c1,0x3099,0x30c2},
    {0x30c4,0x3099,0x30c5},{0x30c6,0x3099,0x30c7},{0x30c8,0x3099,0x30c9},{0x30cf,0x3099,0x30d0},{0x30cf,0x309a,0x30d1},
    {0x30d2,0x3099,0x30d3},{0x30d2,0x309a,0x30d4},{0x30d5,0x3099,0x30d6},{0x30d5,0x309a,0x30d7},{0x30d8,0x3099,0x30d9},
    {0x30d8,0x309a,0x30da},{0x30db,0x3099,0x30dc},{0x30db,0x309a,0x30dd},{0x30ef,0x3099,0x30f7},{0x30f0,0x3099,0x30f8},
    {0x30f1,0x3099,0x30f9},{0x30f2,0x3099,0x30fa},{0x30fd,0x3099,0x30fe},{0x11099,0x110ba,0x1109a},{0x1109b,0x110ba,0x1109c},
    {0x110a5,0x110ba,0x110ab},{0x11131,0x11127,0x1112e},{0x11132,0x11127,0x1112f},{0x11347,0x1133e,0x1134b},{0x11347,0x11357,0x1134c},
    {0x114b9,0x114b0,0x114bc},{0x114b9,0x114ba,0x114bb},{0x114b9,0x114bd,0x114be},{0x115b8,0x115af,0x115ba},{0x115b9,0x115af,0x115bb},
    {0x11935,0x11930,0x11938},
};
#define SO_NFC_COUNT(a) (sizeof(a)/sizeof((a)[0]))
static inline unsigned so_nfc_class(uint32_t cp){
    size_t lo=0,hi=SO_NFC_COUNT(so_nfc_ccc);
    while(lo<hi){size_t m=lo+(hi-lo)/2;if(so_nfc_ccc[m].cp<cp)lo=m+1;else hi=m;}
    return lo<SO_NFC_COUNT(so_nfc_ccc)&&so_nfc_ccc[lo].cp==cp?so_nfc_ccc[lo].cc:0;
}
static inline uint32_t so_nfc_pair(uint32_t a,uint32_t b){
    if(a>=0x1100&&a<0x1113&&b>=0x1161&&b<0x1176)return 0xac00+((a-0x1100)*21+(b-0x1161))*28;
    if(a>=0xac00&&a<0xd7a4&&(a-0xac00)%28==0&&b>0x11a7&&b<0x11c3)return a+b-0x11a7;
    size_t lo=0,hi=SO_NFC_COUNT(so_nfc_comp);
    while(lo<hi){size_t m=lo+(hi-lo)/2;if(so_nfc_comp[m].a<a||(so_nfc_comp[m].a==a&&so_nfc_comp[m].b<b))lo=m+1;else hi=m;}
    return lo<SO_NFC_COUNT(so_nfc_comp)&&so_nfc_comp[lo].a==a&&so_nfc_comp[lo].b==b?so_nfc_comp[lo].cp:0;
}
typedef struct {uint32_t *p;size_t n,cap;} SONFCVec;
static inline int so_nfc_push(SONFCVec *v,uint32_t cp){
    if(v->n>=SO_MAX_TEXT)return 0;
    if(v->n==v->cap){size_t cap=v->cap?v->cap*2:64;if(cap>SO_MAX_TEXT)cap=SO_MAX_TEXT;uint32_t *p=realloc(v->p,cap*sizeof(*p));if(!p)return 0;v->p=p;v->cap=cap;}
    v->p[v->n++]=cp;return 1;
}
static inline int so_nfc_decompose(SONFCVec *v,uint32_t cp){
    if(cp>=0xac00&&cp<0xd7a4){uint32_t s=cp-0xac00,t=s%28;return so_nfc_push(v,0x1100+s/588)&&so_nfc_push(v,0x1161+(s%588)/28)&&(!t||so_nfc_push(v,0x11a7+t));}
    size_t lo=0,hi=SO_NFC_COUNT(so_nfc_decomp);
    while(lo<hi){size_t m=lo+(hi-lo)/2;if(so_nfc_decomp[m].cp<cp)lo=m+1;else hi=m;}
    if(lo==SO_NFC_COUNT(so_nfc_decomp)||so_nfc_decomp[lo].cp!=cp)return so_nfc_push(v,cp);
    return so_nfc_decompose(v,so_nfc_decomp[lo].a)&&(!so_nfc_decomp[lo].b||so_nfc_decompose(v,so_nfc_decomp[lo].b));
}
/* Stable counting sort of out-of-order nonstarter runs. This bounds work
 * even for long runs of combining marks; equal classes retain input order. */
static inline int so_nfc_order(SONFCVec *v){
    uint32_t *scratch=NULL;size_t capacity=0;
    for(size_t i=0;i<v->n;){
        if(!so_nfc_class(v->p[i])){i++;continue;}
        size_t start=i;unsigned prev=0;int disorder=0;
        while(i<v->n){unsigned cc=so_nfc_class(v->p[i]);if(!cc)break;if(cc<prev)disorder=1;prev=cc;i++;}
        if(!disorder)continue;
        size_t len=i-start,counts[256]={0};
        if(len>capacity){uint32_t *p=realloc(scratch,len*sizeof(*p));if(!p){free(scratch);return 0;}scratch=p;capacity=len;}
        for(size_t j=start;j<i;j++)counts[so_nfc_class(v->p[j])]++;
        size_t offset=0;for(unsigned j=0;j<256;j++){size_t n=counts[j];counts[j]=offset;offset+=n;}
        for(size_t j=start;j<i;j++)scratch[counts[so_nfc_class(v->p[j])]++]=v->p[j];
        memcpy(v->p+start,scratch,len*sizeof(*scratch));
    }
    free(scratch);return 1;
}
static inline SORef so_unicode_nfc(SOValue *v){
    if(!so_text_value(v))return so_err("TypeError","normalize requires str");
    if(v->kind==PY3_SOBJ_STR)return v->identity;
    SONFCVec vec={0};SOBuf out={0};SORef r=0;size_t n=so_text_size(v);
    for(size_t i=0;i<n;){uint32_t cp;int valid;size_t k=so_utf8_one((const unsigned char*)v->text+i,n-i,&cp,&valid);if(!valid){r=so_err("UnicodeError","invalid Unicode text");goto done;}if(!so_nfc_decompose(&vec,cp))goto done;i+=k;}
    if(!so_nfc_order(&vec))goto done;
    size_t used=0,starter=SIZE_MAX;unsigned prev=0;
    for(size_t i=0;i<vec.n;i++){
        uint32_t cp=vec.p[i];unsigned cc=so_nfc_class(cp);uint32_t composed=0;
        if(starter!=SIZE_MAX&&(!prev||prev<cc))composed=so_nfc_pair(vec.p[starter],cp);
        if(composed){vec.p[starter]=composed;continue;}
        if(!cc)starter=used;
        vec.p[used++]=cp;prev=cc;
    }
    for(size_t i=0;i<used;i++)if(!so_json_utf8(&out,vec.p[i]))goto done;
    r=out.n==n&&(!n||!memcmp(out.p,v->text,n))?v->identity:so_text_span(out.p?out.p:"",out.n);
 done:free(vec.p);free(out.p);return r;
}
#undef SO_NFC_COUNT
static inline SORef so_json_string(SOParse *p){
    if(*p->p!='"')return so_parse_error(p,"Expecting property name enclosed in double quotes");
    const char *begin=p->p++;SOBuf b={0};SORef r=0;
    while(*p->p&&*p->p!='"'){unsigned char c=*p->p++;
        if(c<32){p->p--;so_parse_error(p,"Invalid control character at");goto done;}
        if(c=='\\'){const char *slash=p->p-1;c=*p->p;if(!c){p->p=begin;so_parse_error(p,"Unterminated string starting at");goto done;}p->p++;
            switch(c){case '"':case '\\':case '/':break;case 'b':c='\b';break;case 'f':c='\f';break;case 'n':c='\n';break;case 'r':c='\r';break;case 't':c='\t';break;
            case 'u':{uint32_t u;if(!so_json_hex4(p,&u))goto done;
                if(u>=0xd800&&u<=0xdbff){uint32_t lo;if(p->p[0]!='\\'||p->p[1]!='u'){p->unsupported=1;goto done;}p->p+=2;if(!so_json_hex4(p,&lo))goto done;
                    if(lo<0xdc00||lo>0xdfff){p->unsupported=1;goto done;}u=0x10000+((u-0xd800)<<10)+(lo-0xdc00);}
                else if(u>=0xdc00&&u<=0xdfff){p->unsupported=1;goto done;}
                if(!so_json_utf8(&b,u)){p->unsupported=1;goto done;}continue;}
            default:p->p=slash;so_parse_error(p,"Invalid \\escape");goto done;}
        }else if(c>=128){const char *q=p->p-1;size_t available=1;while(available<4&&q[available])available++;
            uint32_t cp;int valid;size_t k=so_utf8_one((const unsigned char*)q,available,&cp,&valid);
            if(!valid){p->p=q;so_parse_error(p,"Invalid UTF-8 in string");goto done;}
            if(!so_buf(&b,q,k)){p->unsupported=1;goto done;}p->p=q+k;continue;}
        if(!so_bc(&b,(char)c)){p->unsupported=1;goto done;}
    }
    if(*p->p!='"'){p->p=begin;so_parse_error(p,"Unterminated string starting at");goto done;}
    p->p++;r=so_text_span(b.p?b.p:"",b.n);done:free(b.p);return r;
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
/* Safe YAML data subset used by deterministic canonical encoders: quoted
 * string keys, two-space block indentation, lists, JSON scalars, and empty
 * collections. Reuse JSON scalar decoding and ordinary native containers.
 * Do not interpret tags, aliases, merges, implicit dates, or other YAML
 * syntax. Unsupported or malformed data fails closed as YAMLError. */
typedef struct { char *line; char *next; } SOYaml;
static inline void so_yaml_advance(SOYaml *y){
    y->line=y->next;y->next=NULL;
    if(y->line){char *nl=strchr(y->line,'\n');if(nl){*nl=0;if(nl[1])y->next=nl+1;}}
}
static inline size_t so_yaml_indent(const char *s){size_t n=0;while(s[n]==' ')n++;return n;}
static inline SORef so_yaml_scalar(const char *s){
    if(!*s||strchr(" \t",*s))return 0;
    if(!strcmp(s,"[]"))return so_new(PY3_SOBJ_LIST);
    if(!strcmp(s,"{}"))return so_new(PY3_SOBJ_DICT);
    if(*s=='['||*s=='{')return 0;
    SOParse p={s,s,NULL,0};SORef r=so_json_read(&p,0);
    return r&&!*p.p?r:0;
}
static inline SORef so_yaml_block(SOYaml *y,size_t indent,unsigned depth){
    if(depth>64||!y->line||so_yaml_indent(y->line)!=indent)return 0;
    char *s=y->line+indent;
    int seq=s[0]=='-'&&(s[1]==0||s[1]==' '),mapping=0;
    if(!seq&&*s=='"'){
        SOParse p={s,s,NULL,0};SORef key=so_json_string(&p);
        if(!key)return 0;mapping=*p.p==':';
    }
    if(!seq&&!mapping){SORef r=so_yaml_scalar(s);so_yaml_advance(y);return r;}
    SORef result=so_new(seq?PY3_SOBJ_LIST:PY3_SOBJ_DICT);SOValue *out=so_get(result);
    if(!out)return 0;
    while(y->line&&so_yaml_indent(y->line)==indent){
        s=y->line+indent;SORef key=0,item=0;
        if(seq){if(*s!='-'||(s[1]&&s[1]!=' '))return 0;s++;}
        else {SOParse p={s,s,NULL,0};key=so_json_string(&p);if(!key||*p.p!=':'||so_lookup(out,key))return 0;s=(char*)p.p+1;}
        if(!*s){so_yaml_advance(y);item=so_yaml_block(y,indent+2,depth+1);}
        else {if(*s!=' ')return 0;item=so_yaml_scalar(s+1);so_yaml_advance(y);}
        if(!item||!(seq?so_add(out,0,item):so_set(out,key,item)))return 0;
    }
    return result;
}
static inline SORef so_yaml_safe_load(SOValue *v){
    if(!so_text_value(v))return so_err("TypeError","canonical YAML safe_load requires decoded text");
    size_t n=so_text_size(v);const unsigned char *s=(const unsigned char*)v->text;
    if(n>16*1024*1024||!s)return so_err("YAMLError","YAML document exceeds admitted domain");
    /* YAML folds raw NEL, LS and PS; JSON scalar parsing does not. Reject
     * those raw characters, invalid UTF-8 and forbidden raw controls. */
    for(size_t i=0;i<n;){uint32_t cp;int valid;size_t k=so_utf8_one(s+i,n-i,&cp,&valid);
        if(!valid||!k||(cp<32&&cp!='\n')||(cp>=0x7f&&cp<=0x9f)||cp==0x2028||cp==0x2029||cp==0xfffe||cp==0xffff||cp==0xfeff)
            return so_err("YAMLError","unsupported character in YAML document");i+=k;}
    /* JSON combines UTF-16 surrogate escapes; YAML does not. The canonical
     * encoder emits supplementary Unicode scalars directly, not pairs. */
    for(size_t i=0;i+1<n;i++)if(s[i]=='\\'){
        if(s[i+1]=='u'&&i+5<n&&(s[i+2]=='d'||s[i+2]=='D')&&so_hex(s[i+3])>=8)
            return so_err("YAMLError","surrogate escapes outside canonical YAML domain");i++;
    }
    if(!n||(n==1&&s[0]=='\n'))return so_new(PY3_SOBJ_NONE);
    char *copy=strndup((const char*)s,n);if(!copy)return 0;
    SOYaml y={NULL,copy};so_yaml_advance(&y);SORef result=so_yaml_block(&y,0,0);
    int complete=result&&!y.line;free(copy);
    return complete?result:so_err("YAMLError","invalid or unsupported canonical YAML document");
}
static inline int so_probe_real(SOBuf *b,double value){uint64_t bits;memcpy(&bits,&value,sizeof(bits));char text[17];snprintf(text,sizeof(text),"%016llx",(unsigned long long)bits);return so_bs(b,text);}
static inline int so_probe(SOBuf *b,SORef id,unsigned depth){
    if(depth>64)return 0;SOValue *v=so_get(id);if(!v)return 0;
    switch(v->kind){case PY3_SOBJ_NONE:return so_bs(b,"N;");case PY3_SOBJ_BOOL:return so_bs(b,v->num?"B1;":"B0;");case PY3_SOBJ_INT:return so_bc(b,'I')&&so_bnum(b,v->num)&&so_bc(b,';');
    case PY3_SOBJ_BIGINT:return so_bc(b,'I')&&so_bs(b,v->text)&&so_bc(b,';');
    case PY3_SOBJ_FLOAT:return so_bc(b,'F')&&so_probe_real(b,v->real)&&so_bc(b,';');
    case PY3_SOBJ_COMPLEX:return so_bc(b,'C')&&so_probe_real(b,v->real)&&so_probe_real(b,v->imag)&&so_bc(b,';');
    case PY3_SOBJ_BYTES:{static const char h[]="0123456789abcdef";if(!so_bc(b,'Y')||!so_bnum(b,v->num)||!so_bc(b,':'))return 0;for(size_t i=0;i<(size_t)v->num;i++){unsigned char c=v->text[i];if(!so_bc(b,h[c>>4])||!so_bc(b,h[c&15]))return 0;}return 1;}
    case PY3_SOBJ_WTEXT:return so_bc(b,'S')&&so_bnum(b,(long long)so_codepoints(v->text,so_text_size(v)))&&so_bc(b,':')&&so_buf(b,v->text,so_text_size(v));
    case PY3_SOBJ_STR:case PY3_SOBJ_PATH:case PY3_SOBJ_PURE_POSIX_PATH:return so_bc(b,v->kind==PY3_SOBJ_STR?'S':'P')&&so_bnum(b,(long long)strlen(v->text))&&so_bc(b,':')&&so_bs(b,v->text);
    case PY3_SOBJ_LIST:case PY3_SOBJ_TUPLE:case PY3_SOBJ_DICT:{if(!so_bc(b,v->kind==PY3_SOBJ_LIST?'L':v->kind==PY3_SOBJ_TUPLE?'T':'D')||!so_bc(b,'['))return 0;for(size_t i=0;i<v->count;i++){if(v->kind==PY3_SOBJ_DICT&&!so_probe(b,v->items[i].k,depth+1))return 0;if(!so_probe(b,v->items[i].v,depth+1))return 0;}return so_bc(b,']');}
    default:return 0;}
}
static inline int so_parse_refs(char *p,SORef *a,size_t *n){*n=0;if(!*p)return 1;while(p){char *q=strchr(p,',');if(q)*q++=0;if(*n>=SO_MAX_SLOTS||!so_ref(p,a+*n))return 0;(*n)++;p=q;}return 1;}
static inline int so_is_number(SOValue *v){return v&&(v->kind==PY3_SOBJ_INT||v->kind==PY3_SOBJ_BOOL);}
static inline int so_is_container(SOValue *v){return v&&(v->kind==PY3_SOBJ_LIST||v->kind==PY3_SOBJ_TUPLE||v->kind==PY3_SOBJ_DICT||so_set_kind(v));}
static inline int so_is_text(SOValue *v){return v&&v->kind==PY3_SOBJ_STR;}
/* Default mappings share dictionary storage. Only statically known builtin
 * zero-argument factories are admitted; lookup never invokes user code in C. */
static inline SORef so_defaultdict_missing(SOValue *v,SORef k){
    SORef r=0;
    switch(v->defaultdict_factory){
    case 2:r=so_num(PY3_SOBJ_INT,0);break;
    case 3:r=so_new(PY3_SOBJ_LIST);break;
    case 4:r=so_new(PY3_SOBJ_DICT);break;
    case 5:r=so_new(PY3_SOBJ_SET);break;
    case 6:r=so_text(PY3_SOBJ_STR,"");break;
    case 7:r=so_new(PY3_SOBJ_TUPLE);break;
    case 8:r=so_num(PY3_SOBJ_BOOL,0);break;
    case 9:r=so_real_new(PY3_SOBJ_FLOAT,0,0);break;
    default:return so_err("KeyError","missing key");
    }
    return r&&so_set(v,k,r)?r:0;
}
static inline SORef so_index(SOValue *v,SORef k){SOValue *key=so_get(k);if(!v||!key)return 0;if(v->kind==PY3_SOBJ_DICT){if(!so_hashable(key,0))return so_err("TypeError","unhashable key");SORef r=so_lookup(v,k);return r?r:so_defaultdict_missing(v,k);}
    if(!so_is_number(key))return so_err("TypeError","index must be int");long long i=key->num;
    if(v->kind==PY3_SOBJ_LIST||v->kind==PY3_SOBJ_TUPLE){if(i<0)i+=(long long)v->count;return i>=0&&(size_t)i<v->count?v->items[i].v:so_err("IndexError","index out of range");}
    if(so_binary(v)){if(i<0)i+=v->num;return i>=0&&i<v->num?so_num(PY3_SOBJ_INT,(unsigned char)v->text[i]):so_err("IndexError","index out of range");}
    if(v->kind==PY3_SOBJ_STR){size_t n=strlen(v->text);if(i<0)i+=(long long)n;if(i<0||(size_t)i>=n)return so_err("IndexError","string index out of range");char s[2]={v->text[i],0};return so_text(PY3_SOBJ_STR,s);}
    return so_err("TypeError","not subscriptable");
}
static inline SORef so_os_path_error(int e,const char *path){
    const char *tag=e==ENOENT?"FileNotFoundError":e==EEXIST?"FileExistsError":e==EACCES||e==EPERM?"PermissionError":e==ENOTDIR?"NotADirectoryError":e==EISDIR?"IsADirectoryError":"OSError";
    char msg[1200];snprintf(msg,sizeof msg,"[Errno %d] %s: '%s'",e,strerror(e),path);
    SORef r=so_err(tag,msg);SOValue *v=so_get(r);SORef number=so_num(PY3_SOBJ_INT,e);
    return v&&number&&so_put_name(v,"errno",number)?r:0;
}
static inline SORef so_mkdir(const char *path,int parents,int exist_ok,mode_t mode){char *p=strdup(path);if(!p)return 0;SORef r=0;for(char *q=p+1;parents&&*q;q++)if(*q=='/'){*q=0;if(mkdir(p,0777)&&errno!=EEXIST){free(p);return so_err("OSError","mkdir failed");}*q='/';}
    if(!mkdir(p,mode))r=so_new(PY3_SOBJ_NONE);else if(errno==EEXIST){struct stat st;if(exist_ok&&!stat(p,&st)&&S_ISDIR(st.st_mode))r=so_new(PY3_SOBJ_NONE);else r=so_err("FileExistsError","path exists");}else r=so_err(errno==ENOENT?"FileNotFoundError":"OSError","mkdir failed");free(p);return r;}
/* Adapt existing native scalar and queue primitives to persistent object
 * references. No duplicate crypto, clock, queue or argv-scanning engine. */
static inline SORef so_parse_int(const char *s){
    while(isspace((unsigned char)*s))s++;
    const char *end=s+strlen(s);while(end>s&&isspace((unsigned char)end[-1]))end--;
    if(end==s||(size_t)(end-s)>SO_MAX_INT_DIGITS+1)return 0;
    char buf[SO_MAX_INT_DIGITS+2];size_t k=0;const char *p=s;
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
static inline SORef so_float_convert(SOValue *v);
static inline int so_argname(const char *name){
    if(!strncmp(name,"--",2))name+=2;
    if(!((*name>='A'&&*name<='Z')||(*name>='a'&&*name<='z')))return 0;
    for(name++;*name;name++)if(!((*name>='A'&&*name<='Z')||(*name>='a'&&*name<='z')||(*name>='0'&&*name<='9')||*name=='_'||*name=='-'))return 0;
    return 1;
}
static inline SORef so_argadd(SOValue *p,SORef *a,size_t n){
    SOValue *flag=so_get(a[1]),*type=so_get(a[2]),*required=so_get(a[4]),*action=so_get(a[5]),*help=so_get(a[6]);
    SORef choices=n==8?a[7]:so_new(PY3_SOBJ_NONE);SOValue *ch=so_get(choices);
    if(p->kind!=PY3_SOBJ_PARSER||p->count>=64||!so_is_text(flag)||!so_argname(flag->text)||!so_is_text(type)||!required||required->kind!=PY3_SOBJ_BOOL||!so_is_text(action)||!help||(help->kind!=PY3_SOBJ_NONE&&!so_text_value(help))||!ch)return 0;
    int positional=strncmp(flag->text,"--",2)!=0;
    if(strcmp(type->text,"str")&&strcmp(type->text,"int")&&strcmp(type->text,"float")&&strcmp(type->text,"Path"))return 0;
    if(strcmp(action->text,"store")&&strcmp(action->text,"store_true"))return 0;
    if(positional&&(required->num||strcmp(action->text,"store")))return 0;
    if(!strcmp(action->text,"store_true")&&(strcmp(type->text,"str")||ch->kind!=PY3_SOBJ_NONE))return 0;
    if(ch->kind!=PY3_SOBJ_NONE&&ch->kind!=PY3_SOBJ_LIST&&ch->kind!=PY3_SOBJ_TUPLE)return 0;
    if(so_lookup(p,a[1]))return 0;
    SORef spec=so_new(PY3_SOBJ_TUPLE);SOValue *s=so_get(spec);if(!s)return 0;
    for(size_t i=2;i<=6;i++)if(!so_add(s,0,a[i]))return 0;
    if(!so_add(s,0,choices))return 0;
    return so_add(p,a[1],spec)?so_new(PY3_SOBJ_NONE):0;
}
static inline SORef so_argconvert(char kind,SORef ref){
    SOValue *v=so_get(ref);if(!v)return 0;
    if(!so_is_text(v))return ref; /* Non-string defaults keep their type and identity. */
    if(kind=='I')return so_parse_int(v->text);
    if(kind=='F')return so_float_convert(v);
    if(kind=='P')return so_path_from_kind(ref,PY3_SOBJ_PATH);
    return ref;
}
typedef struct {SOValue *parser;const char *kinds;SORef converted[64];} SOArgVisit;
static inline int so_argvisit(void *context,size_t i,const char *value){
    SOArgVisit *ctx=context;char kind=ctx->kinds[i];
    SORef v=kind=='B'?so_num(PY3_SOBJ_BOOL,1):so_argconvert(kind,so_text(PY3_SOBJ_STR,value));
    SOValue *converted=so_get(v);if(!converted||converted->kind==PY3_SOBJ_ERROR)return 0;
    SOValue *s=so_get(ctx->parser->items[i].v),*choices=so_get(s->items[5].v);
    if(choices->kind!=PY3_SOBJ_NONE){
        int found=0;for(size_t j=0;j<choices->count;j++)if(so_eq(v,choices->items[j].v)){found=1;break;}
        if(!found)return 0;
    }
    ctx->converted[i]=v;return 1;
}

static inline void so_arg_wrap(FILE *out,const char *text,size_t indent,size_t width){
    size_t col=indent;const char *p=text;
    while(*p){while(*p==' ')p++;if(!*p)break;const char *e=p;while(*e&&*e!=' ')e++;size_t len=(size_t)(e-p);
        if(col>indent&&col+1+len>width){fputc('\n',out);for(size_t i=0;i<indent;i++)fputc(' ',out);col=indent;}
        else if(col>indent){fputc(' ',out);col++;}
        fwrite(p,1,len,out);col+=len;p=e;}
    fputc('\n',out);
}
static inline void so_arg_prog(char prog[256]){
    snprintf(prog,256,"service-elf");FILE *fp=fopen("/proc/self/cmdline","rb");
    if(fp){char buf[1024];size_t k=fread(buf,1,sizeof buf-1,fp);fclose(fp);if(k){buf[k]=0;const char *base=strrchr(buf,'/');snprintf(prog,256,"%s",base?base+1:buf);}}
}
static inline size_t so_arg_width(void){
    size_t width=80;const char *cols=getenv("COLUMNS");if(cols){long c=strtol(cols,NULL,10);if(c>20)width=(size_t)c-2;}return width;
}
static inline void so_arg_usage(SOValue *p,FILE *out){
    char prog[256];so_arg_prog(prog);size_t width=so_arg_width();
    char parts[64][160];size_t np=0,first_positional=(size_t)-1;
    if(p->num)snprintf(parts[np++],160,"[-h]");
    /* CPython usage order: options in declaration order, positionals last. */
    for(int pass=0;pass<2;pass++)for(size_t i=0;i<p->count;i++){const char *flag=so_get(p->items[i].k)->text;SOValue *s=so_get(p->items[i].v);
        if((strncmp(flag,"--",2)!=0)!=(pass==1))continue;
        if(pass==1&&first_positional==(size_t)-1)first_positional=np;
        int positional=strncmp(flag,"--",2)!=0,required=so_get(s->items[2].v)->num;
        int store_true=!strcmp(so_get(s->items[3].v)->text,"store_true");
        char meta[80]="";if(!store_true){snprintf(meta,sizeof meta,"%s",positional?flag:flag+2);for(char *q=meta;*q;q++){if(*q=='-')*q='_';else *q=toupper((unsigned char)*q);}}
        SOValue *choices=so_get(s->items[5].v);
        if(positional&&choices->kind!=PY3_SOBJ_NONE){char list[120]="{";for(size_t j=0;j<choices->count;j++){SOValue *c=so_get(choices->items[j].v);if(so_is_text(c)){if(j)strncat(list,",",sizeof list-strlen(list)-1);strncat(list,c->text,sizeof list-strlen(list)-1);}}strncat(list,"}",sizeof list-strlen(list)-1);snprintf(parts[np++],160,"%s",list);}
        else if(positional)snprintf(parts[np++],160,"%s",meta);
        else if(required){snprintf(parts[np++],160,"%s",flag);snprintf(parts[np++],160,"%s",meta);}
        else if(store_true)snprintf(parts[np++],160,"[%s]",flag);
        else snprintf(parts[np++],160,"[%s %s]",flag,meta);}
    size_t indent=strlen("usage: ")+strlen(prog)+1,total=indent-1;
    for(size_t i=0;i<np;i++)total+=1+strlen(parts[i]);
    int wrapped=total>width;
    fprintf(out,"usage: %s",prog);size_t col=indent-1;
    for(size_t i=0;i<np;i++){
        /* CPython parts: bracketed optionals are units, a required flag
         * and its metavar are separate parts, and positionals start a
         * fresh line once usage wraps. */
        size_t len=strlen(parts[i]);int fresh=0;
        if(wrapped&&i==first_positional&&col>indent){fputc('\n',out);for(size_t j=0;j<indent;j++)fputc(' ',out);col=indent;fresh=1;}
        else if(col+1+len>width){fputc('\n',out);for(size_t j=0;j<indent;j++)fputc(' ',out);col=indent;fresh=1;}
        if(!fresh){fputc(' ',out);col++;}
        fputs(parts[i],out);col+=len;
    }
    fputc('\n',out);
}
static inline void so_arg_help(SOValue *p){
    size_t width=so_arg_width();
    so_arg_usage(p,stdout);
    if(p->text){fputc('\n',stdout);so_arg_wrap(stdout,p->text,0,width);}
    for(int section=0;section<2;section++){
        int positional_section=section==0;
        int any=!positional_section&&p->num;
        for(size_t i=0;i<p->count;i++)if((strncmp(so_get(p->items[i].k)->text,"--",2)!=0)==positional_section)any=1;
        if(!any)continue;
        fprintf(stdout,"\n%s:\n",positional_section?"positional arguments":"options");
        if(!positional_section&&p->num){fprintf(stdout,"  -h, --help            ");so_arg_wrap(stdout,"show this help message and exit",24,width);}
        for(size_t i=0;i<p->count;i++){const char *flag=so_get(p->items[i].k)->text;SOValue *s=so_get(p->items[i].v);
            int positional=strncmp(flag,"--",2)!=0;if(positional!=positional_section)continue;
            int store_true=!strcmp(so_get(s->items[3].v)->text,"store_true");
            char inv[160];SOValue *choices=so_get(s->items[5].v);
            if(positional&&choices->kind!=PY3_SOBJ_NONE){char list[120]="{";for(size_t j=0;j<choices->count;j++){SOValue *c=so_get(choices->items[j].v);if(so_is_text(c)){if(j)strncat(list,",",sizeof list-strlen(list)-1);strncat(list,c->text,sizeof list-strlen(list)-1);}}strncat(list,"}",sizeof list-strlen(list)-1);snprintf(inv,sizeof inv,"  %s",list);}
            else if(positional||store_true)snprintf(inv,sizeof inv,"  %s",flag);
            else{char meta[80];snprintf(meta,sizeof meta,"%s",flag+2);for(char *q=meta;*q;q++){if(*q=='-')*q='_';else *q=toupper((unsigned char)*q);}snprintf(inv,sizeof inv,"  %s %s",flag,meta);}
            SOValue *help=so_get(s->items[4].v);
            if(!so_text_value(help)){fprintf(stdout,"%s\n",inv);continue;}
            if(strlen(inv)<=22){fputs(inv,stdout);for(size_t j=strlen(inv);j<24;j++)fputc(' ',stdout);}
            else{fprintf(stdout,"%s\n%24s",inv,"");}
            so_arg_wrap(stdout,help->text,24,width);}}
    fflush(stdout);
}
static inline void so_arg_error(SOValue *p,const char *message){
    char prog[256];so_arg_prog(prog);
    so_arg_usage(p,stderr);
    fprintf(stderr,"%s: error: %s\n",prog,message);fflush(stderr);exit(2);
}
static inline SORef so_argparse(SOValue *p,SOValue *input){
    if(p->kind!=PY3_SOBJ_PARSER)return 0;
    const char *flags[64],*values[64];char kinds[64];const char **argv=NULL;char *storage=NULL;size_t argc=0;SORef result=0;
    for(size_t i=0;i<p->count;i++){
        flags[i]=so_get(p->items[i].k)->text;SOValue *s=so_get(p->items[i].v);
        const char *type=so_get(s->items[0].v)->text;
        kinds[i]=!strcmp(so_get(s->items[3].v)->text,"store_true")?'B':!strcmp(type,"int")?'I':!strcmp(type,"float")?'F':!strcmp(type,"Path")?'P':'S';
    }
    if(input->kind==PY3_SOBJ_NONE){if(!py3_process_argv(&storage,&argv,&argc))return 0;}
    else if(input->kind==PY3_SOBJ_LIST||input->kind==PY3_SOBJ_TUPLE){
        argc=input->count;argv=malloc((argc?argc:1)*sizeof(*argv));if(!argv)return 0;
        for(size_t i=0;i<argc;i++){SOValue *v=so_get(input->items[i].v);if(!so_is_text(v))goto done;argv[i]=v->text;}
    }else return 0;
    if(p->num)for(size_t i=0;i<argc;i++)if(!strcmp(argv[i],"-h")||!strcmp(argv[i],"--help")){so_arg_help(p);free(argv);free(storage);exit(0);}
    SOArgVisit ctx={.parser=p,.kinds=kinds};
    if(!py3_scan_args(flags,kinds,p->count,argv,argc,values,so_argvisit,&ctx)){
        /* Classify the common CPython failures; never fall through to a
         * generic runtime error for a command-line mistake. */
        char message[1024];size_t positional=0;
        for(size_t pos=0;pos<argc;pos++){
            const char *arg=argv[pos];size_t i;const char *value=NULL;
            if(!strncmp(arg,"--",2)&&strcmp(arg,"--")){
                const char *eq=strchr(arg,'=');size_t name_len=eq?(size_t)(eq-arg):strlen(arg);
                for(i=0;i<p->count;i++)if(strlen(flags[i])==name_len&&!memcmp(flags[i],arg,name_len))break;
                if(i==p->count){snprintf(message,sizeof message,"unrecognized arguments: %s",arg);so_arg_error(p,message);}
                if(kinds[i]=='B')continue;
                if(eq)value=eq+1;
                else if(pos+1<argc)value=argv[++pos];
                else{snprintf(message,sizeof message,"argument %s: expected one argument",flags[i]);so_arg_error(p,message);}
            }else{
                while(positional<p->count&&!strncmp(flags[positional],"--",2))positional++;
                if(positional==p->count){snprintf(message,sizeof message,"unrecognized arguments: %s",arg);so_arg_error(p,message);}
                i=positional++;value=arg;
            }
            if(kinds[i]=='I'||kinds[i]=='F'){
                SORef converted=so_argconvert(kinds[i],so_text(PY3_SOBJ_STR,value));SOValue *cv=so_get(converted);
                if(!cv||cv->kind==PY3_SOBJ_ERROR){snprintf(message,sizeof message,"argument %s: invalid %s value: '%s'",flags[i],kinds[i]=='I'?"int":"float",value);so_arg_error(p,message);}
            }
            SOValue *spec=so_get(p->items[i].v),*choices=so_get(spec->items[5].v);
            if(choices->kind!=PY3_SOBJ_NONE){
                int found=0;for(size_t j=0;j<choices->count;j++){SOValue *c=so_get(choices->items[j].v);if(so_text_value(c)&&!strcmp(c->text,value))found=1;}
                if(!found){
                    size_t at=snprintf(message,sizeof message,"argument %s: invalid choice: '%s' (choose from ",flags[i],value);
                    for(size_t j=0;j<choices->count;j++){SOValue *c=so_get(choices->items[j].v);if(so_text_value(c))at+=snprintf(message+at,sizeof message-at,"%s'%s'",j?", ":"",c->text);}
                    snprintf(message+at,sizeof message-at,")");so_arg_error(p,message);
                }
            }
        }
        so_arg_error(p,"invalid arguments");
    }
    {
        char message[1024];size_t at=snprintf(message,sizeof message,"the following arguments are required:");
        int missing=0;
        for(size_t i=0;i<p->count;i++){
            SOValue *spec=so_get(p->items[i].v);
            int positional=strncmp(flags[i],"--",2)!=0;
            if(!values[i]&&(positional||so_get(spec->items[2].v)->num)){
                at+=snprintf(message+at,sizeof message-at,"%s %s",missing?",":"",flags[i]);missing=1;
            }
        }
        if(missing)so_arg_error(p,message);
    }
    SORef obj=so_new(PY3_SOBJ_OBJECT);SOValue *ns=so_get(obj);if(!ns)goto done;
    for(size_t i=0;i<p->count;i++){
        SOValue *s=so_get(p->items[i].v);SORef v=s->items[1].v;
        int positional=strncmp(flags[i],"--",2)!=0;
        if(!values[i]&&(positional||so_get(s->items[2].v)->num))goto done;
        if(values[i])v=ctx.converted[i];
        else v=so_argconvert(kinds[i],v);
        SOValue *converted=so_get(v);if(!converted||converted->kind==PY3_SOBJ_ERROR)goto done;
        char *field=strdup(flags[i]+(positional?0:2));if(!field)goto done;
        /* argparse normalizes option destinations, but not positional names. */
        if(!positional)for(char *q=field;*q;q++)if(*q=='-')*q='_';
        /* Refuse ambiguous destination aliases rather than overwrite them. */
        int ok=!so_named(ns,field)&&so_put_name(ns,field,v);free(field);if(!ok)goto done;
    }
    result=obj;
 done:free(argv);free(storage);return result;
}
/* Service queues are arena-owned, not legacy scalar bridge slots. A full
 * SEH relay owns 64 writer queues plus its diagnostic deque; closed writers
 * can remain reachable until their tasks and continuations retire. Reserve
 * bounded headroom for churn without changing application admission limits. */
#define SO_QUEUE_SLOTS 256u
static size_t so_queue_count=0;
static inline SORef so_queue_new(SOValue *capacity,int deque){
    if(!so_is_number(capacity)||capacity->num<0||capacity->num>PY3_QUEUE_CAP||(!deque&&!capacity->num)||so_queue_count>=SO_QUEUE_SLOTS)return 0;
    SORef r=so_new(PY3_SOBJ_QUEUE);if(!r)return 0;Py3Queue *q=pq_new((size_t)capacity->num,deque);if(!q)return 0;
    so_get(r)->queue=q;so_queue_count++;return r;
}
static inline void so_http_queue_handoff(SORef wrapper);
static inline SORef so_queue_method(const char *cmd,SOValue *v,SORef *args,size_t n){
    Py3Queue *q=v->queue;if(!q)return 0;
    if(n==2&&((!q->deque&&!strcmp(cmd,"put_nowait"))||(q->deque&&(!strcmp(cmd,"append")||!strcmp(cmd,"appendleft"))))){
        char ref[32];int z=snprintf(ref,sizeof(ref),"v%u",args[1]);if(z<1||(size_t)z>=sizeof(ref))return 0;
        PQStatus status=pq_put(q,ref,(size_t)z,!strcmp(cmd,"appendleft"));
        if(status==PQ_OK){if(q->deque)v->version++;else so_http_queue_handoff(args[1]);}return status==PQ_OK?so_new(PY3_SOBJ_NONE):status==PQ_FULL?so_err("Full",""):0;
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

/* Thread identity follows logical task ownership, not the scheduler's pthread.
 * A task frame retains its one descriptor. A descriptor retains its name but
 * not the finished task frame or arguments. Tagless descriptors represent
 * the main task or a transport-owned task, not spawnable Thread objects. */
static inline SORef so_sync_object(enum SOKind kind);
static inline SORef so_thread_current(SOValue *owner){
    if(!owner||owner->kind!=PY3_SOBJ_FRAME)return 0;
    if(owner->thread_descriptor)return owner->thread_descriptor;
    SORef r=so_sync_object(PY3_SOBJ_THREAD);SOValue *t=so_get(r);if(!t)return 0;
    char name[48];if(owner->task_context)snprintf(name,sizeof name,"Dummy-%u",owner->identity);else snprintf(name,sizeof name,"MainThread");
    t->thread_name_ref=so_text(PY3_SOBJ_STR,name);if(!t->thread_name_ref)return 0;
    t->thread_ident=owner->identity;t->thread_daemon=owner->task_context;t->held=1;owner->thread_descriptor=r;return r;
}
static inline void so_thread_transport_done(SORef context){
    SOValue *owner=so_get(context),*t=owner?so_get(owner->thread_descriptor):NULL;
    if(t&&t->kind==PY3_SOBJ_THREAD&&!t->tag){t->held=2;pthread_cond_broadcast(&t->cond);}
}
#include "service_websocket.h"
#include "service_foundationdb.h"
#include "service_sqlite.h"
#include "service_tls.h"
static inline void so_url_easy_free(void *easy);
/* Shared root/edge/mark/sweep authority. Call only from the guarded
 * quiescent boundary or the all-participant rendezvous below. Native
 * blocking waits are never collectible. Queue cells retain identities. */
static inline int so_mark_push(SORef r,SORef *work,size_t *count){
    if(!r)return 1;SOValue *v=so_get(r);if(!v)return 0;if(v->mark)return 1;
    if(*count>=SO_MAX_OBJECTS)return 0;v->mark=1;work[(*count)++]=r;return 1;
}
/* Streaming SHA-256: the native object owns a digest context. Finalize a
 * copy so repeated digest() and later update() preserve hashlib semantics. */
static inline void so_hash_ctx_free(void *ctx){
    void (*release)(void *)=(void (*)(void *))py3_p256_symbol("EVP_MD_CTX_free");
    if(ctx&&release)release(ctx);
}
static inline SORef so_sha256_state_new(SOValue *data){
    if(!so_binary(data))return so_err("TypeError","SHA-256 requires bytes-like input");
    void *(*alloc)(void)=(void *(*)(void))py3_p256_symbol("EVP_MD_CTX_new");
    const void *(*algorithm)(void)=(const void *(*)(void))py3_p256_symbol("EVP_sha256");
    int (*init)(void *,const void *,void *)=(int (*)(void *,const void *,void *))py3_p256_symbol("EVP_DigestInit_ex");
    int (*update)(void *,const void *,size_t)=(int (*)(void *,const void *,size_t))py3_p256_symbol("EVP_DigestUpdate");
    if(!alloc||!algorithm||!init||!update||!py3_p256_symbol("EVP_MD_CTX_free"))return so_err("RuntimeError","SHA-256 binding unavailable");
    void *ctx=alloc();if(!ctx)return so_err("RuntimeError","SHA-256 allocation failed");
    if(init(ctx,algorithm(),NULL)!=1||update(ctx,data->text,(size_t)data->num)!=1){so_hash_ctx_free(ctx);return so_err("RuntimeError","SHA-256 initialization failed");}
    SORef r=so_new(PY3_SOBJ_SHA256_STATE);SOValue *v=so_get(r);if(!v){so_hash_ctx_free(ctx);return 0;}v->hash_ctx=ctx;return r;
}
static inline SORef so_sha256_state_method(const char *cmd,SOValue *v,SOValue *data){
    if(!v||v->kind!=PY3_SOBJ_SHA256_STATE||!v->hash_ctx)return so_err("TypeError","expected SHA-256 object");
    if(!strcmp(cmd,"sha256_state_update")){
        if(!so_binary(data))return so_err("TypeError","SHA-256 requires bytes-like input");
        int (*update)(void *,const void *,size_t)=(int (*)(void *,const void *,size_t))py3_p256_symbol("EVP_DigestUpdate");
        return update&&update(v->hash_ctx,data->text,(size_t)data->num)==1?so_new(PY3_SOBJ_NONE):so_err("RuntimeError","SHA-256 update failed");
    }
    void *(*alloc)(void)=(void *(*)(void))py3_p256_symbol("EVP_MD_CTX_new");
    int (*copy)(void *,const void *)=(int (*)(void *,const void *))py3_p256_symbol("EVP_MD_CTX_copy_ex");
    int (*finish)(void *,unsigned char *,unsigned int *)=(int (*)(void *,unsigned char *,unsigned int *))py3_p256_symbol("EVP_DigestFinal_ex");
    if(!alloc||!copy||!finish)return so_err("RuntimeError","SHA-256 binding unavailable");
    void *ctx=alloc();unsigned char out[64];unsigned int len=0;if(!ctx)return so_err("RuntimeError","SHA-256 allocation failed");
    int ok=copy(ctx,v->hash_ctx)==1&&finish(ctx,out,&len)==1&&len==32;so_hash_ctx_free(ctx);
    if(!ok)return so_err("RuntimeError","SHA-256 finalization failed");
    if(!strcmp(cmd,"sha256_state_digest"))return so_bytes_new(out,32);
    char hex[65];static const char digits[]="0123456789abcdef";for(size_t i=0;i<32;i++){hex[2*i]=digits[out[i]>>4];hex[2*i+1]=digits[out[i]&15];}hex[64]=0;return so_text(PY3_SOBJ_STR,hex);
}
static inline int so_collect_roots_impl(const SORef *roots,size_t nroots){
    if(so_pending_waits)return 0;
    SORef *work=malloc(SO_MAX_OBJECTS*sizeof(*work));if(!work)return 0;
    size_t count=0;int ok=nroots>0;for(size_t i=0;ok&&i<nroots;i++)ok=so_mark_push(roots[i],work,&count);
    while(ok&&count){SOValue *v=so_get(work[--count]);
        if(v->kind==PY3_SOBJ_FRAME||v->kind==PY3_SOBJ_ITER||v->kind==PY3_SOBJ_VIEW||v->kind==PY3_SOBJ_MAPPING_PROXY||v->kind==PY3_SOBJ_SQL_CURSOR)ok=so_mark_push((SORef)v->num,work,&count);
        if(ok)ok=so_mark_push(v->mapping_slots,work,&count)&&so_mark_push(v->ordinary_slots,work,&count)&&so_mark_push(v->dict_base,work,&count)&&so_mark_push(v->post_init_owner,work,&count);
        if(ok)ok=so_mark_push(v->exception_args,work,&count)&&so_mark_push(v->exception_message,work,&count)&&so_mark_push(v->exception_payload,work,&count)&&so_mark_push(v->exception_cause,work,&count)&&so_mark_push(v->exception_trace,work,&count);
        if(ok&&v->kind==PY3_SOBJ_LOCK&&v->task_owner)ok=so_mark_push(v->task_owner,work,&count);
        if(ok&&v->kind==PY3_SOBJ_FRAME&&v->thread_descriptor)ok=so_mark_push(v->thread_descriptor,work,&count);
        if(ok&&v->kind==PY3_SOBJ_THREAD&&v->thread_name_ref)ok=so_mark_push(v->thread_name_ref,work,&count);
        if(ok&&v->kind==PY3_SOBJ_TCP_SOCKET&&v->transport){SOWire *w=v->transport;if(w->http)ok=so_mark_push(w->http->raw_send_ref,work,&count);}
        if(ok&&v->kind==PY3_SOBJ_WS_CONNECTION&&v->transport){SOWire *w=v->transport;ok=so_mark_push(w->sending,work,&count)&&so_mark_push(w->read_error,work,&count);for(unsigned j=0;ok&&j<w->qcount;j++)ok=so_mark_push(w->queued[(w->qhead+j)%4],work,&count);}
        for(size_t i=0;ok&&v->items&&i<v->count;i++)ok=so_mark_push(v->items[i].k,work,&count)&&(v->kind==PY3_SOBJ_WEAK_VALUES||so_mark_push(v->items[i].v,work,&count));
        if(ok&&v->kind==PY3_SOBJ_QUEUE&&v->queue){Py3Queue *q=v->queue;pthread_mutex_lock(&q->lock);
            for(size_t i=0;ok&&i<q->count;i++){SORef r;PQItem *item=&q->items[(q->head+i)%q->cap];ok=so_ref(item->data,&r)&&so_mark_push(r,work,&count);}pthread_mutex_unlock(&q->lock);}
    }
    free(work);
    /* Never clear weak edges on an aborted trace. Clear before destroying
     * resources or resetting marks, while all target identities are valid. */
    if(ok)so_weak_prune_marked();
    /* Retire dependent FDB handles before their owners. Marked values retain
     * owner references in their items; no future or transaction is orphaned. */
    if(ok)for(int kind=PY3_SOBJ_FDB_FUTURE;kind>=PY3_SOBJ_FDB_DATABASE;kind--)for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOValue *v=so_values[i];if(v&&!v->mark&&v->kind==(enum SOKind)kind)so_fdb_destroy(v);}
    if(ok)for(int kind=PY3_SOBJ_SQL_CURSOR;kind>=PY3_SOBJ_SQL_CONNECTION;kind--)for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOValue *v=so_values[i];if(v&&!v->mark&&v->kind==(enum SOKind)kind)so_sql_destroy(v);}
    for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOValue *v=so_values[i];if(!v)continue;
        if(ok&&!v->mark){if(v->queue){pq_destroy(v->queue);so_queue_count--;}
            if(v->key)py3_p256_free(v->key);
            if(v->hash_ctx)so_hash_ctx_free(v->hash_ctx);
            if(v->tls_ctx)so_tls_free(v->tls_ctx);
            if(v->http_easy)so_url_easy_free(v->http_easy);
            if(v->file)fclose(v->file);
            if(v->transport)so_ws_free(v->transport);
            if(v->sync_ready){pthread_cond_destroy(&v->cond);pthread_mutex_destroy(&v->lock);}
            if(v->text){so_bytes-=(v->kind==PY3_SOBJ_BYTEARRAY?v->binary_capacity:(v->kind==PY3_SOBJ_BYTES||v->kind==PY3_SOBJ_RANDOM||v->kind==PY3_SOBJ_WTEXT)?(size_t)v->num:(v->kind==PY3_SOBJ_ERROR||v->kind==PY3_SOBJ_EXC)?so_message_size(v):strlen(v->text))+1;free(v->text);}
            if(v->tag){so_bytes-=strlen(v->tag)+1;free(v->tag);}
            so_bytes-=sizeof(*v)+v->cap*sizeof(SOPair);free(v->items);free(v);so_values[i]=NULL;so_live_objects--;
        }else v->mark=0;
    }
    return ok;
}
static inline int so_collect_roots_quiescent(const SORef *roots,size_t nroots){
    return !so_active_tasks&&!so_active_pumps&&so_collect_roots_impl(roots,nroots);
}
static inline int so_collect_quiescent(SORef root){return so_collect_roots_quiescent(&root,1);}
/* Cooperative stop-the-world collector. The generated service entry has
 * exactly one main participant, one per spawned connection or thread and
 * one per active receive pump. Only explicit park sites count as safe.
 * Native effects and scope registration are serialized by so_guard. */
#define SO_GC_MAX_SCOPES 65536u
#define SO_GC_MAX_ROOTS 262144u
typedef struct SOGCRoots {struct SOGCRoots *next;unsigned long long ticket;size_t count;int parked;SORef roots[];} SOGCRoots;
static SOGCRoots *so_gc_scopes=NULL;
static unsigned long long so_gc_ticket=0;
static size_t so_gc_scope_count=0,so_gc_root_count=0,so_gc_parked=0;
static SORef so_gc_global=0;
static int so_gc_requested=0;
static size_t so_gc_next_objects=8192,so_gc_next_bytes=12u*1024u*1024u;
static inline size_t so_gc_participants(void){return 1+so_active_tasks+so_active_pumps;}
static size_t so_gc_next_queues=SO_QUEUE_SLOTS/2;
static inline int so_gc_pressure(void){return so_live_objects>=so_gc_next_objects||so_bytes>=so_gc_next_bytes||so_queue_count>=so_gc_next_queues;}
static inline SOGCRoots *so_gc_scope_new(const char *payload,int parked){
    if(!so_gc_global||so_gc_scope_count>=SO_GC_MAX_SCOPES||so_gc_ticket==ULLONG_MAX)return NULL;
    SORef roots[SO_MAX_SLOTS];size_t count=0;char *copy=strdup(payload);if(!copy)return NULL;
    char *part=copy;int valid=1;
    while(part){char *next=strchr(part,',');if(next)*next++=0;
        /* Generated String fields are handles or protocol tokens. Only the
         * exact handle grammar is a root; reject stale handles, not silently
         * dropping them. Empty strings represent non-value flow variants. */
        if((*part=='v'||*part=='e')&&part[1]&&strspn(part+1,"0123456789")==strlen(part+1)){
            SORef r;if(count>=SO_MAX_SLOTS||!so_ref(part,&r)){valid=0;break;}roots[count++]=r;}
        else if(*part&&strcmp(part,"n")&&strcmp(part,"0")&&strcmp(part,"1")){valid=0;break;}
        part=next;
    }
    free(copy);if(!valid||count>SO_GC_MAX_ROOTS-so_gc_root_count)return NULL;
    if(parked&&so_gc_parked>=so_gc_participants())return NULL;
    SOGCRoots *scope=malloc(sizeof(*scope)+count*sizeof(SORef));if(!scope)return NULL;
    scope->ticket=++so_gc_ticket;scope->count=count;scope->parked=parked;
    memcpy(scope->roots,roots,count*sizeof(SORef));scope->next=so_gc_scopes;so_gc_scopes=scope;
    so_gc_scope_count++;so_gc_root_count+=count;if(parked)so_gc_parked++;return scope;
}
static inline SOGCRoots **so_gc_lookup(const char *token){
    if(*token!='g'||!token[1]||strspn(token+1,"0123456789")!=strlen(token+1))return NULL;
    errno=0;unsigned long long ticket=strtoull(token+1,NULL,10);if(errno||!ticket)return NULL;
    SOGCRoots **link=&so_gc_scopes;while(*link&&(*link)->ticket!=ticket)link=&(*link)->next;return *link?link:NULL;
}
static inline void so_gc_scope_remove(SOGCRoots **link){
    SOGCRoots *scope=*link;*link=scope->next;so_gc_scope_count--;so_gc_root_count-=scope->count;if(scope->parked)so_gc_parked--;free(scope);
}
static inline int so_gc_rendezvous(void){
    if(!so_gc_requested)return 1;
    if(so_gc_parked!=so_gc_participants()||so_pending_waits)return 1;
    size_t capacity=1+so_gc_root_count+so_active_tasks+so_active_pumps;
    SORef *roots=malloc(capacity*sizeof(*roots));if(!roots)return 0;
    size_t count=0;roots[count++]=so_gc_global;
    for(SOGCRoots *scope=so_gc_scopes;scope;scope=scope->next){memcpy(roots+count,scope->roots,scope->count*sizeof(SORef));count+=scope->count;}
    /* Active descriptors also own native resources and captures. Explicitly
     * retain them across every rendezvous, including connection pumps. */
    for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOValue *v=so_values[i];if(!v)continue;
        int active=v->kind==PY3_SOBJ_THREAD&&v->tag&&v->held==1;
        if(v->kind==PY3_SOBJ_WS_CONNECTION&&v->transport){SOWire *w=v->transport;active=w->task_active||w->pump_running;}
        if(active){if(count>=capacity){free(roots);return 0;}roots[count++]=v->identity;}}
    size_t before=so_live_objects,bytes=so_bytes;
    int ok=so_collect_roots_impl(roots,count);free(roots);if(!ok)return 0;
    so_gc_requested=0;
    /* Leave room for a complete bidirectional frame even with many live
     * streams. Avoid triggering on every poll when live data crosses the
     * initial pressure threshold. Hard store limits remain unchanged. */
    so_gc_next_objects=so_live_objects+8192;
    if(so_gc_next_objects>SO_MAX_OBJECTS*3/4)so_gc_next_objects=SO_MAX_OBJECTS*3/4;
    if(so_gc_next_objects<8192)so_gc_next_objects=8192;
    so_gc_next_bytes=so_bytes+8u*1024u*1024u;
    if(so_gc_next_bytes>SO_MAX_HEAP_BYTES*3/4)so_gc_next_bytes=SO_MAX_HEAP_BYTES*3/4;
    if(so_gc_next_bytes<12u*1024u*1024u)so_gc_next_bytes=12u*1024u*1024u;
    so_gc_next_queues=so_queue_count+SO_QUEUE_SLOTS/4;
    if(so_gc_next_queues>SO_QUEUE_SLOTS*3/4)so_gc_next_queues=SO_QUEUE_SLOTS*3/4;
    if(so_gc_next_queues<SO_QUEUE_SLOTS/2)so_gc_next_queues=SO_QUEUE_SLOTS/2;
    const char *trace=getenv("PY3_SERVICE_GC_TRACE");
    if(trace&&!strcmp(trace,"1")&&before>so_live_objects)fprintf(stderr,"%s %zu %zu %zu %zu\n",so_active_tasks||so_active_pumps?"SEH_ACTIVE_GC":"SEH_IDLE_GC",before,so_live_objects,bytes,so_bytes);
    return 1;
}
/* All commands below are compiler internal; tokens are not arena objects. */
static inline int so_gc_command(const char *cmd,const char *payload,char **out,size_t *len){
    if(!strcmp(cmd,"gc_enable")){SORef root;if(so_gc_global||!so_ref(payload,&root)||so_get(root)->kind!=PY3_SOBJ_FRAME||so_active_tasks||so_active_pumps)return 0;so_gc_global=root;return py3_copy("1",1,out,len);}
    /* Nonallocating checkpoint probe; honor a pending rendezvous even
     * if thresholds subsequently change. */
    if(!strcmp(cmd,"gc_needed")){
        if(!so_gc_global||*payload)return 0;
        return py3_copy((so_gc_requested||so_gc_pressure())?"n":"1",1,out,len);
    }
    if(!strcmp(cmd,"gc_pin")||!strcmp(cmd,"gc_park")){
        int parked=!strcmp(cmd,"gc_park");SOGCRoots *scope=so_gc_scope_new(payload,parked);if(!scope)return 0;
        if(parked){if(so_gc_pressure())so_gc_requested=1;if(!so_gc_rendezvous())return 0;}
        char token[32];int n=snprintf(token,sizeof(token),"g%llu",scope->ticket);return n>0&&(size_t)n<sizeof(token)&&py3_copy(token,(size_t)n,out,len);
    }
    SOGCRoots **link=so_gc_lookup(payload);if(!link)return 0;
    if(!strcmp(cmd,"gc_unpin")){if((*link)->parked)return 0;so_gc_scope_remove(link);return py3_copy("1",1,out,len);}
    if(!strcmp(cmd,"gc_resume")){if(!(*link)->parked)return 0;
        if(!so_gc_rendezvous())return 0;if(so_gc_requested)return py3_copy("n",1,out,len);
        so_gc_scope_remove(link);return py3_copy("1",1,out,len);}
    return 0;
}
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
    if(!strcmp(cmd,"crypto:hmac_sha256")&&n==2&&x->kind==PY3_SOBJ_BYTES&&y->kind==PY3_SOBJ_BYTES){
        char *hex=NULL;size_t len=0;if(x->num>INT_MAX||!py3_hmac_sha256(x->text,(size_t)x->num,y->text,(size_t)y->num,&hex,&len))return so_err("RuntimeError","HMAC-SHA256 unavailable");
        SORef r=so_text(PY3_SOBJ_STR,hex);free(hex);return r;
    }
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
static inline SORef so_file_error(int e,const char *message){SORef r=so_err(e==ENOENT?"FileNotFoundError":e==EEXIST?"FileExistsError":e==EACCES||e==EPERM?"PermissionError":e==ENOTDIR?"NotADirectoryError":e==EISDIR?"IsADirectoryError":"OSError",message);SOValue *v=so_get(r);SORef number=so_num(PY3_SOBJ_INT,e);return v&&number&&so_put_name(v,"errno",number)?r:0;}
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
/* Scoped regular-file modes share the existing file object and cleanup.
 * Verify file type before truncation, and retain exclusive creation semantics. */
static inline SORef so_file_open_mode(SOValue *path,SOValue *mode,SOValue *encoding,int path_only){
    if(!so_pathlike(path)||(path_only&&path->kind!=PY3_SOBJ_PATH)||!so_is_text(mode)||!encoding)return so_err("TypeError","expected path, mode and encoding");
    const char *m=mode->text;size_t len=strlen(m);if((len!=1&&len!=2)||(len==2&&m[1]!='b')||!strchr("rwax",m[0]))return so_err("ValueError","unsupported file mode");
    int binary=len==2,ascii=0;
    if(encoding->kind!=PY3_SOBJ_NONE){if(binary||!so_is_text(encoding)||(strcmp(encoding->text,"utf-8")&&strcmp(encoding->text,"ascii")))return so_err("ValueError","unsupported file encoding");ascii=!strcmp(encoding->text,"ascii");}
    int flags=O_CLOEXEC|O_NONBLOCK|(m[0]=='r'?O_RDONLY:O_WRONLY|O_CREAT);
    if(m[0]=='x')flags|=O_EXCL;if(m[0]=='a')flags|=O_APPEND;
    int fd=open(path->text,flags,0666);if(fd<0)return so_file_error(errno,"file open failed");
    struct stat st;if(fstat(fd,&st)){int e=errno;close(fd);return so_file_error(e,"file stat failed");}
    if(!S_ISREG(st.st_mode)){close(fd);return so_err("OSError","only regular files are supported");}
    if(m[0]=='w'&&ftruncate(fd,0)){int e=errno;close(fd);return so_file_error(e,"file truncate failed");}
    const char *fmode=m[0]=='r'?"rb":m[0]=='a'?"ab":"wb";
    FILE *f=fdopen(fd,fmode);if(!f){int e=errno;close(fd);return so_file_error(e,"file open failed");}
    SORef r=so_file_handle(f,path->text,binary);SOValue *v=so_get(r);if(v)v->file_ascii=ascii;return r;
}
/* Shared secure temporary creation for FILE and raw descriptor APIs. */
static inline SORef so_tempfile_create(SOValue *dir,SOValue *prefix,SOValue *suffix,int *outfd,char **outname){
    *outfd=-1;*outname=NULL;
    if(!so_pathlike(dir)||!so_is_text(prefix)||strchr(prefix->text,'/')||(suffix&&(!so_is_text(suffix)||strchr(suffix->text,'/')||strlen(suffix->text)>255)))return so_err("TypeError","invalid temporary file directory or prefix");
    char *cwd=NULL;SOBuf name={0};SORef r=0;
    if(dir->text[0]!='/'){cwd=getcwd(NULL,0);if(!cwd||!so_bs(&name,cwd)||!so_bc(&name,'/'))goto done;}
    if(!so_bs(&name,dir->text)||!so_bc(&name,'/')||!so_bs(&name,prefix->text)||!so_bs(&name,"XXXXXX"))goto done;
    if(suffix&&!so_bs(&name,suffix->text))goto done;
    /* Linux native target; declare GNU extension even when included after system headers. */
    extern int mkostemps(char *,int,int);
    int fd=mkostemps(name.p,suffix?(int)strlen(suffix->text):0,O_CLOEXEC);if(fd<0){r=so_file_error(errno,"temporary file creation failed");goto done;}
    *outfd=fd;*outname=name.p;name.p=NULL;
 done:free(cwd);free(name.p);return r;
}
static inline SORef so_tempfile_mode(SOValue *dir,SOValue *prefix,SOValue *suffix,int binary){
    int fd=-1;char *name=NULL;SORef r=so_tempfile_create(dir,prefix,suffix,&fd,&name);if(fd<0)return r;
    FILE *f=fdopen(fd,binary?"w+b":"w");if(!f){int e=errno;close(fd);unlink(name);free(name);return so_file_error(e,"temporary file creation failed");}
    r=so_file_handle(f,name,binary);if(!r)unlink(name);free(name);return r;
}
static inline SORef so_file_close(SOValue *v){
    if(v->kind!=PY3_SOBJ_FILE)return so_err("TypeError","expected file");
    FILE *f=v->file;v->file=NULL;if(f&&fclose(f))return so_file_error(errno,"file close failed");return so_new(PY3_SOBJ_NONE);
}
static inline int so_file_ascii(const char *p,size_t n){for(size_t i=0;i<n;i++)if((unsigned char)p[i]>127)return 0;return 1;}
static inline SORef so_file_read(SOValue *v){
    if(v->kind!=PY3_SOBJ_FILE)return so_err("TypeError","expected file");
    if(!v->file)return so_err("ValueError","I/O operation on closed file.");
    char *p=malloc(SO_MAX_TEXT+1);if(!p)return 0;size_t n=fread(p,1,SO_MAX_TEXT+1,v->file);SORef r=0;
    if(ferror(v->file)){r=so_file_error(errno,"file read failed");goto done;}
    if(n>SO_MAX_TEXT)goto done;
    if(v->file_binary)r=so_bytes_new(p,n);
    else if(v->file_ascii&&!so_file_ascii(p,n))r=so_err("UnicodeDecodeError","non-ASCII file content");
    else {size_t k=0;for(size_t i=0;i<n;i++){if(p[i]=='\r'){p[k++]='\n';if(i+1<n&&p[i+1]=='\n')i++;}else p[k++]=p[i];}p[k]=0;r=so_utf8_decode(p,k,0);}
 done:free(p);return r;
}
static inline SORef so_file_write(SOValue *v,SOValue *value){
    if(v->kind!=PY3_SOBJ_FILE)return so_err("TypeError","expected file");if(!v->file)return so_err("ValueError","I/O operation on closed file.");
    if(v->file_binary?value->kind!=PY3_SOBJ_BYTES:!so_text_value(value))return so_err("TypeError","wrong file write value type");
    size_t n=v->file_binary?(size_t)value->num:so_text_size(value);if(v->file_ascii&&!so_file_ascii(value->text,n))return so_err("UnicodeEncodeError","non-ASCII file content");if(fwrite(value->text,1,n,v->file)!=n)return so_file_error(errno,"file write failed");return so_num(PY3_SOBJ_INT,(long long)(v->file_binary?n:so_codepoints(value->text,n)));
}
#include "service_datetime.h"
static inline SORef so_primitive(const char *cmd,SORef *args,size_t n);
#include "service_url.h"
#include "service_ws_open.h"
/* Process environment adapter. A live handle, not a captured dictionary.
 * All mutations and lookups occur inside the native object-store mutex.
 * Snapshot enumeration is restricted to ASCII entries (fail closed otherwise).
 */
static SORef so_env_ref;
static inline int so_env_key(SOValue *v){return so_is_text(v)&&*v->text&&!strchr(v->text,'=');}
static inline SORef so_env_snapshot(void){extern char **environ;SORef r=so_new(PY3_SOBJ_DICT);SOValue *d=so_get(r);if(!d)return 0;for(char **p=environ;p&&*p;p++){const char *eq=strchr(*p,'=');if(!eq||eq==*p)continue;size_t n=(size_t)(eq-*p);if(!so_ascii(*p,n)||!so_ascii_text(eq+1))return so_err("UnicodeError","environment outside ASCII domain");char *k=strndup(*p,n);if(!k)return 0;SORef key=so_text(PY3_SOBJ_STR,k);free(k);SORef val=so_text(PY3_SOBJ_STR,eq+1);if(!key||!val||!so_set(d,key,val))return 0;}return r;}
/* Exact string-to-integer conversion for bases 0 and 2..36. Decimal digit
 * accumulation is bounded by the existing 256-digit integer object ABI. */
static inline int so_base_digit(unsigned char c){if(c>='0'&&c<='9')return c-'0';if(c>='a'&&c<='z')return c-'a'+10;if(c>='A'&&c<='Z')return c-'A'+10;return -1;}
static inline SORef so_int_base(SOValue *v,SOValue *bv){
 if(!bv||!so_integer(bv)||bv->kind==PY3_SOBJ_BIGINT)return so_err("TypeError","integer base required");long long base=bv->num;if(base!=0&&(base<2||base>36))return so_err("ValueError","int() base must be >= 2 and <= 36, or 0");
 if(!v||(v->kind!=PY3_SOBJ_STR&&v->kind!=PY3_SOBJ_BYTES))return so_err("TypeError","int() can't convert non-string with explicit base");
 const char *p=v->text,*end=p+(v->kind==PY3_SOBJ_BYTES?(size_t)v->num:strlen(p));while(p<end&&isspace((unsigned char)*p))p++;while(end>p&&isspace((unsigned char)end[-1]))end--;int neg=0;if(p<end&&(*p=='+'||*p=='-'))neg=*p++=='-';
 int orig_zero=base==0, pref=0, leading_zero=p<end&&*p=='0';if(end-p>=2&&*p=='0'){int b=p[1]=='x'||p[1]=='X'?16:p[1]=='o'||p[1]=='O'?8:p[1]=='b'||p[1]=='B'?2:0;if(b&&(!base||base==b)){base=b;p+=2;pref=1;if(p<end&&*p=='_')p++;}}
 if(!base)base=10;unsigned char digits[SO_MAX_INT_DIGITS]={0};size_t len=1;int previous=0,nonzero=0;for(;p<end;p++){if(*p=='_'){if(!previous||p+1>=end)goto bad;previous=0;continue;}int d=so_base_digit((unsigned char)*p);if(d<0||d>=base)goto bad;previous=1;nonzero|=d!=0;unsigned carry=(unsigned)d;for(size_t i=0;i<len;i++){unsigned a=(unsigned)digits[i]*(unsigned)base+carry;digits[i]=(unsigned char)(a%10);carry=a/10;}while(carry){if(len==sizeof digits)return so_err("OverflowError","integer exceeds 256-digit native domain");digits[len++]=(unsigned char)(carry%10);carry/=10;}}
 if(!previous||(orig_zero&&!pref&&leading_zero&&nonzero))goto bad;char out[SO_MAX_INT_DIGITS+2];size_t i=0;if(neg&&nonzero)out[i++]='-';while(len)out[i++]=(char)('0'+digits[--len]);out[i]=0;return so_exact_int(out);
 bad:return so_err("ValueError","invalid literal for int()");}
static inline SORef so_float_convert(SOValue *v){double a,b;if(so_real_parts(v,&a,&b)&&!b&&v->kind!=PY3_SOBJ_COMPLEX)return so_real_new(PY3_SOBJ_FLOAT,a,0);if(!v||!so_is_text(v))return so_err("TypeError","float() argument must be a string or real number");const char *p=v->text;while(isspace((unsigned char)*p))p++;if(!*p)return so_err("ValueError","invalid float literal");/* strtod accepts hex floats; Python float does not. */if(strpbrk(p,"xX"))return so_err("ValueError","invalid float literal");char *end;errno=0;a=strtod(p,&end);if(end==p)return so_err("ValueError","invalid float literal");while(isspace((unsigned char)*end))end++;if(*end)return so_err("ValueError","invalid float literal");if(!isfinite(a))return so_err("OverflowError","nonfinite float outside native domain");return so_real_new(PY3_SOBJ_FLOAT,a,0);}
#include "service_integer_bits_random.h"
#include "service_decimal_object.h"
#include "service_sort.h"
static inline SORef so_posix_normpath(SOValue *v){if(!so_is_text(v))return so_err("TypeError","path must be text");char *out=NULL;size_t n=0;if(!py3_path(v->text,strlen(v->text),1,&out,&n))return 0;SORef r=so_text(PY3_SOBJ_STR,out);free(out);return r;}

/* Exact signed/unsigned conversion from byte strings, independent of
 * host endianness or native long size. Leading sign extension does not
 * consume the 256-digit magnitude budget. */
static inline SORef so_from_bytes(SOValue *v,SOValue *order,SOValue *sign){
    if(!so_binary(v)||!so_is_text(order)||!sign||sign->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","int.from_bytes requires bytes, byteorder and boolean signed");
    int little=!strcmp(order->text,"little");if(!little&&strcmp(order->text,"big"))return so_err("ValueError","byteorder must be either 'little' or 'big'");
    const unsigned char *b=(const unsigned char*)v->text;size_t n=(size_t)v->num;
    int neg=n&&sign->num&&(b[little?n-1:0]&128);unsigned char digits[SO_MAX_INT_DIGITS]={0};size_t len=1;
    for(size_t i=0;i<n;i++){
        unsigned carry=b[little?n-i-1:i];if(neg)carry^=255;
        for(size_t j=0;j<len;j++){unsigned t=digits[j]*256u+carry;digits[j]=(unsigned char)(t%10);carry=t/10;}
        while(carry){if(len==sizeof digits)return so_err("OverflowError","integer exceeds 256-digit native domain");digits[len++]=(unsigned char)(carry%10);carry/=10;}
    }
    if(neg){size_t i=0;unsigned carry=1;while(carry&&i<len){unsigned t=digits[i]+carry;digits[i++]=(unsigned char)(t%10);carry=t/10;}if(carry){if(len==sizeof digits)return so_err("OverflowError","integer exceeds 256-digit native domain");digits[len++]=1;}}
    char result[SO_MAX_INT_DIGITS+2];size_t pos=0;if(neg)result[pos++]='-';while(len)result[pos++]=(char)('0'+digits[--len]);result[pos]=0;return so_exact_int(result);
}
/* Resolve POSIX paths component by component, including relative symlink
 * targets and missing suffixes. Never change cwd. Bound symlink traversal,
 * and report domain/OS errors rather than guessing a canonical path. */
static inline SORef so_path_resolve(SOValue *v,SOValue *strict){
    if(!v||v->kind!=PY3_SOBJ_PATH||!strict||strict->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","Path.resolve requires a Path and boolean strict");
    if(strict->num){char *p=realpath(v->text,NULL);if(!p)return so_file_error(errno,"Path.resolve failed");SORef r=so_ascii_text(p)?so_text(PY3_SOBJ_PATH,p):so_err("UnicodeError","resolved path outside ASCII domain");free(p);return r;}
    char *todo=strdup(v->text),*base=v->text[0]=='/'?strdup("/"):getcwd(NULL,0);SORef result=0;unsigned hops=0;
    if(!todo||!base)goto done;
    while(*todo){
        char *start=todo;while(*start=='/')start++;if(!*start)break;
        char *end=strchr(start,'/');size_t n=end?(size_t)(end-start):strlen(start);char *part=strndup(start,n),*rest=strdup(end?end+1:"");
        if(!part||!rest){free(part);free(rest);goto done;}free(todo);todo=rest;
        if(!strcmp(part,".")){free(part);continue;}
        if(!strcmp(part,"..")){char *slash=strrchr(base,'/');if(slash)slash[slash==base?1:0]=0;free(part);continue;}
        size_t k=strlen(base),m=strlen(part);if(k+m+2>SO_MAX_TEXT){free(part);result=so_err("OverflowError","resolved path too long");goto done;}
        char *candidate=malloc(k+m+2);if(!candidate){free(part);goto done;}snprintf(candidate,k+m+2,"%s%s%s",base,k==1?"":"/",part);free(part);
        struct stat st;if(lstat(candidate,&st)==0&&S_ISLNK(st.st_mode)){
            if(++hops>40){free(candidate);result=so_err("RuntimeError","symlink traversal exceeds native domain");goto done;}
            char target[PATH_MAX+1];ssize_t got=readlink(candidate,target,PATH_MAX);free(candidate);
            if(got<0||got==PATH_MAX){result=so_file_error(errno,"readlink failed or target too long");goto done;}target[got]=0;
            if(!so_ascii_text(target)){result=so_err("UnicodeError","symlink outside ASCII domain");goto done;}
            size_t t=strlen(todo);if((size_t)got+t+2>SO_MAX_TEXT){result=so_err("OverflowError","resolved path too long");goto done;}
            char *next=malloc((size_t)got+t+2);if(!next)goto done;snprintf(next,(size_t)got+t+2,"%s/%s",target,todo);free(todo);todo=next;
            if(target[0]=='/'){free(base);base=strdup("/");if(!base)goto done;}continue;
        }
        free(base);base=candidate;
    }
    result=so_ascii_text(base)?so_text(PY3_SOBJ_PATH,base):so_err("UnicodeError","resolved path outside ASCII domain");
 done:free(todo);free(base);return result;
}
/* Lexical pathlib operations over already normalized native POSIX paths.
 * They never resolve symlinks or collapse '..'; callers must explicitly
 * resolve paths before using these operations for containment decisions. */
static inline size_t so_posix_root_size(const char *p){return p[0]=='/'?(p[1]=='/'?2:1):0;}
static inline SORef so_path_relative_to(SOValue *path,SOValue *base){
    if(!so_lexical_path(path)||!base||(!so_lexical_path(base)&&!so_is_text(base)))return so_err("TypeError","relative_to requires native Path and path text");
    char *normalized=NULL;size_t n=0;
    if(!py3_path(base->text,strlen(base->text),0,&normalized,&n))return 0;
    const char *p=path->text;size_t pn=strlen(p),pr=so_posix_root_size(p),br=so_posix_root_size(normalized);SORef result=0;
    if(pr!=br)goto unrelated;
    if(!strcmp(normalized,".")){if(!pr){result=so_text(path->kind,p);goto done;}goto unrelated;}
    if(n==pn&&!strcmp(p,normalized)){result=so_text(path->kind,".");goto done;}
    if(n==br&&br&&pn>n){result=so_text(path->kind,p+n);goto done;}
    if(pn>n&&!strncmp(p,normalized,n)&&p[n]=='/'){result=so_text(path->kind,p+n+1);goto done;}
    unrelated:result=so_err("ValueError","path is not relative to base");
    done:free(normalized);return result;
}
static inline SORef so_path_parts(SOValue *v){
    if(!so_lexical_path(v))return so_err("TypeError","parts requires native Path");
    SORef result=so_new(PY3_SOBJ_TUPLE);SOValue *out=so_get(result);if(!out)return 0;
    const char *p=v->text;if(!strcmp(p,"."))return result;size_t root=so_posix_root_size(p);
    if(root){SORef part=so_text_span(p,root);if(!part||!so_add(out,0,part))return 0;p+=root;}
    while(*p){const char *q=strchr(p,'/');size_t n=q?(size_t)(q-p):strlen(p);if(!n)return so_err("ValueError","noncanonical native path");SORef part=so_text_span(p,n);if(!part||!so_add(out,0,part))return 0;if(!q)break;p=q+1;}
    return result;
}
/* Path.parents as a tuple of ancestor paths, nearest first. Indexing,
 * length, iteration and containment match CPython's _PathParents sequence;
 * the tuple type itself is the named boundary. */
static inline SORef so_path_parents(SORef a){
    SOValue *v=so_get(a);if(!so_lexical_path(v))return so_err("TypeError","parents requires native Path");
    SORef result=so_new(PY3_SOBJ_TUPLE);SOValue *out=so_get(result);if(!out)return 0;
    SORef cur=a;
    for(;;){
        SORef parent=so_path_op(27,cur,0);SOValue *pv=so_get(parent),*cv=so_get(cur);
        if(!pv||pv->kind==PY3_SOBJ_ERROR)return parent;
        if(!strcmp(pv->text,cv->text))break;
        if(!so_add(out,0,parent))return 0;
        cur=parent;
    }
    return result;
}
static inline SORef so_path_expanduser(SOValue *v){
    if(!v||v->kind!=PY3_SOBJ_PATH)return so_err("TypeError","Path.expanduser requires a Path");
    if(v->text[0]!='~')return v->identity;
    const char *slash=strchr(v->text,'/');size_t n=slash?(size_t)(slash-v->text):strlen(v->text);
    /* The Hub uses current-user expansion; named users are not admitted. */
    if(n!=1)return so_err("RuntimeError","named-user expansion outside native domain");
    char *home=NULL;size_t size=0;if(!py3_path_home(&home,&size))return so_err("RuntimeError","could not determine home directory");
    char *joined=NULL;size_t len=0;int ok=py3_path_join(home,size,slash?slash+1:"",slash?strlen(slash+1):0,&joined,&len);free(home);
    if(!ok)return 0;SORef r=so_text(PY3_SOBJ_PATH,joined);free(joined);return r;
}
/* Scheduler-native condition/event wait records. The arena guard serializes
 * registration, notification, timeout and reacquisition. No OS thread blocks
 * the Bend scheduler. Condition items[0] retains the actual RLock, subsequent
 * items retain waiting tickets. A ticket retains receiver and task context.
 * timer_fired: 0 pending, 1 notified, 2 timed out, 3 retired. */
static inline SOValue *so_condition_lock(SOValue *v){
    if(v&&v->kind==PY3_SOBJ_CONDITION&&v->count)return so_get(v->items[0].v);
    return v;
}
static inline void so_sync_notify(SOValue *v,long long now){
    for(size_t i=v->kind==PY3_SOBJ_CONDITION?1:0;i<v->count;i++){
        SOValue *w=so_get(v->items[i].v);
        if(w&&w->kind==PY3_SOBJ_SYNC_WAIT&&!w->timer_fired)
            w->timer_fired=w->timer_due<0||now<w->timer_due?1:2;
    }
}
static inline SORef so_condition_new(SOValue *lock){
    if(lock->kind==PY3_SOBJ_NONE){SORef id=so_lock_new();lock=so_get(id);if(!lock)return 0;lock->recursive_lock=1;}
    if(lock->kind!=PY3_SOBJ_LOCK||!lock->recursive_lock)return so_err("TypeError","Condition requires a native RLock");
    SORef r=so_new(PY3_SOBJ_CONDITION);SOValue *v=so_get(r);
    return v&&so_add(v,0,lock->identity)?r:0;
}
static inline SORef so_sync_wait_begin(SOValue *v,SORef owner,SOValue *timeout){
    if(!owner||!v||(v->kind!=PY3_SOBJ_CONDITION&&v->kind!=PY3_SOBJ_EVENT))return so_err("TypeError","expected condition or event and task frame");
    long long now=so_ws_clock(),due=-1;if(now<0)return 0;
    if(timeout->kind!=PY3_SOBJ_NONE){double sec,im;if(!so_real_parts(timeout,&sec,&im)||im||!isfinite(sec)||sec>86400)return so_err("ValueError","invalid wait duration");due=now+(sec>0?(long long)ceil(sec*1000):0);}
    SOValue *lock=v->kind==PY3_SOBJ_CONDITION?so_condition_lock(v):NULL;
    if(lock&&(!lock->held||lock->task_owner!=owner))return so_err("RuntimeError","cannot wait on un-acquired lock");
    SORef ticket=so_new(PY3_SOBJ_SYNC_WAIT);SOValue *w=so_get(ticket);
    if(!w||!so_add(w,0,v->identity)||!so_add(w,0,owner)||!so_add(v,0,ticket))return 0;
    w->timer_due=due;
    if(lock){w->held=lock->held;lock->held=0;lock->task_owner=0;}
    else if(v->held)w->timer_fired=1;
    return ticket;
}
static inline SORef so_sync_wait_poll(SOValue *w,int *pending){
    if(!w||w->kind!=PY3_SOBJ_SYNC_WAIT||w->count!=2||w->timer_fired==3)return so_err("RuntimeError","invalid or retired wait ticket");
    SOValue *v=so_get(w->items[0].v);SORef owner=w->items[1].v;
    if(!v||!so_get(owner))return 0;
    if(!w->timer_fired){long long now=so_ws_clock();if(now<0)return 0;if(w->timer_due<0||now<w->timer_due){*pending=1;return 0;}w->timer_fired=2;}
    SOValue *lock=v->kind==PY3_SOBJ_CONDITION?so_condition_lock(v):NULL;
    if(lock&&lock->held){*pending=1;return 0;}
    /* Allocate result before committing restoration/removal. */
    SORef result=so_num(PY3_SOBJ_BOOL,w->timer_fired==1);if(!result)return 0;
    size_t i=v->kind==PY3_SOBJ_CONDITION?1:0;for(;i<v->count;i++)if(v->items[i].v==w->identity)break;
    if(i==v->count)return 0;
    if(lock){lock->held=w->held;lock->task_owner=owner;}
    memmove(v->items+i,v->items+i+1,(v->count-i-1)*sizeof(*v->items));v->count--;v->version++;
    w->timer_fired=3;w->count=0;return result;
}
/* Immutable bytes constructor and exact integer byte encoding. Binary data
 * never crosses strlen or the text coercion path. */
static inline SORef so_bytes_construct(SOValue *x){
    if(!x)return so_bytes_new("",0);
    if(x->kind==PY3_SOBJ_BYTES)return x->identity;
    if(x->kind==PY3_SOBJ_BYTEARRAY)return so_bytes_new(x->text,(size_t)x->num);
    size_t n=0;
    if(so_integer(x)){
        if(x->kind==PY3_SOBJ_BIGINT)return so_err(x->text[0]=='-'?"ValueError":"OverflowError","byte count outside native domain");
        if(x->num<0)return so_err("ValueError","negative count");
        if(x->num>SO_MAX_TEXT)return so_err("OverflowError","byte count outside native domain");
        n=(size_t)x->num;
    }else if(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE)n=x->count;
    else return so_err("TypeError","bytes requires integer, bytes, list or tuple in native domain");
    unsigned char *buf=calloc(n?n:1,1);if(!buf)return 0;
    if(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE){for(size_t i=0;i<n;i++){
        SOValue *v=so_get(x->items[i].v);if(!so_integer(v)){free(buf);return so_err("TypeError","byte must be integer");}
        if(v->kind==PY3_SOBJ_BIGINT||v->num<0||v->num>255){free(buf);return so_err("ValueError","bytes must be in range(0, 256)");}buf[i]=(unsigned char)v->num;
    }}SORef r=so_bytes_new(buf,n);free(buf);return r;
}
static inline SORef so_bytearray_new(SOValue *x){
    SORef r=so_bytes_construct(x);SOValue *b=so_get(r);if(!b||b->kind==PY3_SOBJ_ERROR)return r;
    /* Always create independent mutable storage, even for bytes inputs. */
    SORef out=so_bytes_new(b->text,(size_t)b->num);SOValue *v=so_get(out);
    if(v){v->kind=PY3_SOBJ_BYTEARRAY;v->binary_capacity=(size_t)v->num;}return out;
}
/* Bounded builtin deepcopy: a memo is scoped to one primitive call.  The
 * arena guard prevents collection during the walk. Native resources and
 * user-defined copy protocols are intentionally not treated as containers. */
static inline SORef so_deepcopy_walk(SORef ref,SORef *memo,unsigned depth,size_t *budget){
    SOValue *v=so_get(ref);if(!v)return 0;
    if(memo[ref%SO_MAX_OBJECTS])return memo[ref%SO_MAX_OBJECTS];
    if(depth>128||!*budget)return so_err("RecursionError","deepcopy exceeds native graph bound");--*budget;
    switch(v->kind){
    case PY3_SOBJ_NONE:case PY3_SOBJ_BOOL:case PY3_SOBJ_INT:case PY3_SOBJ_BIGINT:
    case PY3_SOBJ_WTEXT:case PY3_SOBJ_STR:case PY3_SOBJ_BYTES:case PY3_SOBJ_FLOAT:case PY3_SOBJ_COMPLEX:
        return ref;
    case PY3_SOBJ_BYTEARRAY:{SORef out=so_bytearray_new(v);memo[ref%SO_MAX_OBJECTS]=out;return out;}
    case PY3_SOBJ_PATH:case PY3_SOBJ_PURE_POSIX_PATH:case PY3_SOBJ_UUID:{SORef out=so_text(v->kind,v->text);memo[ref%SO_MAX_OBJECTS]=out;return out;}
    case PY3_SOBJ_FROZENSET:/* Immutable native members are never copied. */return ref;
    case PY3_SOBJ_LIST:case PY3_SOBJ_TUPLE:case PY3_SOBJ_DICT:case PY3_SOBJ_SET:break;
    default:return so_err("TypeError","deepcopy outside native builtin domain");
    }
    SORef out=so_new(v->kind);SOValue *dest=so_get(out);if(!dest)return 0;
    dest->defaultdict_factory=v->defaultdict_factory;memo[ref%SO_MAX_OBJECTS]=out;int changed=0;
    for(size_t i=0;i<v->count;i++){
        SORef key=0,val=so_deepcopy_walk(v->items[i].v,memo,depth+1,budget);SOValue *vv=so_get(val);
        if(!vv||vv->kind==PY3_SOBJ_ERROR)return val;
        changed|=val!=v->items[i].v;
        if(v->kind==PY3_SOBJ_SET)key=val;
        if(v->kind==PY3_SOBJ_DICT){key=so_deepcopy_walk(v->items[i].k,memo,depth+1,budget);SOValue *kk=so_get(key);if(!kk||kk->kind==PY3_SOBJ_ERROR)return key;}
        if(key&&!so_hashable(so_get(key),0))return so_err("TypeError","unhashable copied key");
        if(!so_add(dest,key,val))return 0;
    }
    /* A tuple of unchanged immutable elements is itself immutable. */
    if(v->kind==PY3_SOBJ_TUPLE&&!changed){memo[ref%SO_MAX_OBJECTS]=ref;return ref;}
    return out;
}
static inline SORef so_deepcopy_builtin(SORef ref){
    SORef *memo=calloc(SO_MAX_OBJECTS,sizeof(*memo));if(!memo)return 0;
    size_t budget=SO_MAX_OBJECTS;SORef result=so_deepcopy_walk(ref,memo,0,&budget);free(memo);return result;
}
static inline int so_bytearray_reserve(SOValue *v,size_t need){
    if(need>SO_MAX_TEXT)return 0;if(need<=v->binary_capacity)return 1;
    size_t capacity=v->binary_capacity?v->binary_capacity:16;
    while(capacity<need){if(capacity>SO_MAX_TEXT/2){capacity=SO_MAX_TEXT;break;}capacity*=2;}
    size_t delta=capacity-v->binary_capacity;if(delta>SO_MAX_HEAP_BYTES-so_bytes)return 0;
    char *p=realloc(v->text,capacity+1);if(!p)return 0;v->text=p;v->binary_capacity=capacity;so_bytes+=delta;return 1;
}
static inline SORef so_bytearray_append(SOValue *v,SOValue *item){
    if(!so_integer(item))return so_err("TypeError","byte must be integer");
    if(item->kind==PY3_SOBJ_BIGINT||item->num<0||item->num>255)return so_err("ValueError","byte must be in range(0, 256)");
    if(!so_bytearray_reserve(v,(size_t)v->num+1))return so_err("OverflowError","binary buffer exceeds native bound");
    v->text[v->num++]=(char)item->num;v->text[v->num]=0;return so_new(PY3_SOBJ_NONE);
}
static inline SORef so_bytearray_extend(SOValue *v,SOValue *item){
    if(!so_binary(item))return so_err("TypeError","native bytearray extend requires bytes or bytearray");
    size_t n=(size_t)v->num,m=(size_t)item->num;
    if(!so_bytearray_reserve(v,n+m))return so_err("OverflowError","binary buffer exceeds native bound");
    memmove(v->text+n,item->text,m);v->num=(long long)(n+m);v->text[v->num]=0;return so_new(PY3_SOBJ_NONE);
}
static inline SORef so_bytearray_slice_set(SOValue *v,SOValue *lo,SOValue *hi,SOValue *rhs){
    if(!v||v->kind!=PY3_SOBJ_BYTEARRAY||!so_binary(rhs)||!(lo->kind==PY3_SOBJ_NONE||so_is_number(lo))||!(hi->kind==PY3_SOBJ_NONE||so_is_number(hi)))return so_err("TypeError","native contiguous bytearray slice assignment requires binary values and integer bounds");
    long long n=v->num,a=lo->kind==PY3_SOBJ_NONE?0:lo->num,b=hi->kind==PY3_SOBJ_NONE?n:hi->num;
    if(a<0)a+=n;if(b<0)b+=n;if(a<0)a=0;if(a>n)a=n;if(b<a)b=a;if(b>n)b=n;
    size_t m=(size_t)rhs->num,need=(size_t)(n-(b-a))+m;char *snapshot=NULL;
    if(v==rhs&&m){snapshot=malloc(m);if(!snapshot)return 0;memcpy(snapshot,rhs->text,m);}
    if(!so_bytearray_reserve(v,need)){free(snapshot);return so_err("OverflowError","binary buffer exceeds native bound");}
    memmove(v->text+a+m,v->text+b,(size_t)(n-b));if(m)memcpy(v->text+a,snapshot?snapshot:rhs->text,m);free(snapshot);v->num=(long long)need;v->text[need]=0;return so_new(PY3_SOBJ_NONE);
}
static inline SORef so_to_bytes(SOValue *x,SOValue *length,SOValue *order,SOValue *sign){
    if(!so_integer(x)||!so_integer(length)||!so_is_text(order)||sign->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","int.to_bytes requires integer length, byteorder and boolean signed");
    if(strcmp(order->text,"little")&&strcmp(order->text,"big"))return so_err("ValueError","byteorder must be either 'little' or 'big'");
    if(length->kind==PY3_SOBJ_BIGINT)return so_err(length->text[0]=='-'?"ValueError":"OverflowError","byte length outside native domain");
    if(length->num<0)return so_err("ValueError","length argument must be non-negative");
    if(length->num>SO_MAX_TEXT)return so_err("OverflowError","byte length outside native domain");
    uint32_t bits[SO_BIT_WORDS];if(!so_bits_load(x,bits,0))return 0;
    int neg=bits[SO_BIT_WORDS-1]>>31,fill=neg?255:0;size_t n=(size_t)length->num;
    if(neg&&!sign->num)return so_err("OverflowError","can't convert negative int to unsigned");
    if(n<SO_BIT_WIDTH/8){
        for(size_t i=n;i<SO_BIT_WIDTH/8;i++)if(((bits[i/4]>>((i%4)*8))&255u)!=(unsigned)fill)return so_err("OverflowError","int too big to convert");
        if(n&&sign->num&&((bits[(n-1)/4]>>(((n-1)%4)*8+7))&1u)!=(unsigned)neg)return so_err("OverflowError","int too big to convert");
    }
    unsigned char *buf=malloc(n?n:1);if(!buf)return 0;int little=!strcmp(order->text,"little");
    for(size_t i=0;i<n;i++)buf[little?i:n-1-i]=i<SO_BIT_WIDTH/8?(unsigned char)(bits[i/4]>>((i%4)*8)):(unsigned char)fill;
    SORef r=so_bytes_new(buf,n);free(buf);return r;
}
/* Production regex subset. Patterns consist only of concatenated literal
 * ASCII characters or positive classes with greedy bounded repetitions.
 * No group captures, backtracking features, flags or locale shorthand. */
static inline int so_re_alnum(unsigned char c){return (c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9');}
static inline int so_re_atomchar(unsigned char c){return so_re_alnum(c)||c=='_'||c==':'||c=='/'||c=='-';}
static inline int so_regex_reviewed(const char *p){
    if(!p||strlen(p)>512)return 0;
    if(*p=='^')p++;int atoms=0;
    while(*p&&*p!='$'&&strcmp(p,"\\Z")){
        if(*p=='['){p++;const char *start=p;while(*p&&(so_re_atomchar((unsigned char)*p)||*p=='.'))p++;if(p==start||*p!=']')return 0;p++;}
        else if(*p=='\\'&&(p[1]=='.'||p[1]=='\\'||p[1]=='n'||p[1]=='r'||p[1]=='t'))p+=2;
        else if(so_re_atomchar((unsigned char)*p))p++;else return 0;
        atoms++;
        if(*p=='+'||*p=='*'||*p=='?')p++;
        else if(*p=='{'){p++;unsigned lo=0,hi=0,k=0;while(*p>='0'&&*p<='9'){if(++k>3)return 0;lo=lo*10+*p++-'0';}if(!k)return 0;
            if(*p==','){p++;k=0;while(*p>='0'&&*p<='9'){if(++k>3)return 0;hi=hi*10+*p++-'0';}if(!k||lo>hi)return 0;}
            if(*p!='}')return 0;p++;}
    }
    return atoms&&(!*p||!strcmp(p,"$")||!strcmp(p,"\\Z"));
}
/* Anchored identifier capture followed by an optional literal suffix. */
static inline int so_regex_capture_reviewed(const char *p){
    if(!p||strlen(p)>512||*p++!='^')return 0;
    const char *start=p;while(so_re_atomchar((unsigned char)*p))p++;
    const char *head="([A-Za-z0-9][A-Za-z0-9_.-]{0,";
    if(p==start||strncmp(p,head,strlen(head)))return 0;p+=strlen(head);
    if(*p<'1'||*p>'9')return 0;unsigned digits=0;
    while(*p>='0'&&*p<='9'){if(++digits>3)return 0;p++;}
    if(strncmp(p,"})(",3))return 0;p+=3;
    for(unsigned arms=0;;arms++){
        if(arms>=16||*p++!='/')return 0;
        start=p;while(so_re_alnum((unsigned char)*p)||*p=='_'||*p=='-')p++;
        if(p==start)return 0;
        if(*p=='|'){p++;continue;}
        return !strcmp(p,")?$");
    }
}
static inline int so_regex_translate(const char *pattern,char *out){
    if(!so_regex_reviewed(pattern)&&!so_regex_capture_reviewed(pattern))return 0;
    size_t j=0;
    for(size_t i=0;pattern[i];i++){
        if(pattern[i]=='\\'){
            char c=pattern[++i];
            if(c=='n'||c=='r'||c=='t')out[j++]=c=='n'?'\n':c=='r'?'\r':'\t';
            else if(c=='Z')out[j++]='$';
            else{out[j++]='\\';out[j++]=c;}
        }else out[j++]=pattern[i];
    }
    out[j]=0;return 1;
}
/* Fixed legacy ownership-marker pattern; no extra metadata forms admitted. */
static inline int so_regex_legacy_marker(const char *p){return p&&!strcmp(p,"main-computer-seh:git-v(?:1|2|3) target=([A-Za-z0-9_.-]+)(?: org=[A-Za-z0-9_.-]+)?(?: slh=[A-Za-z0-9_.-]+)?\\Z");}
static inline size_t so_regex_legacy_id(const char *p,size_t n){size_t i=0;while(i<n&&(so_re_alnum((unsigned char)p[i])||p[i]=='_'||p[i]=='.'||p[i]=='-'))i++;return i;}
static inline SORef so_regex_legacy_fullmatch(SOValue *input){
    if(!so_text_value(input))return so_err("TypeError","legacy marker requires text");
    const char *p=input->text,*prefix="main-computer-seh:git-v";size_t n=so_text_size(input),i=strlen(prefix);
    if(n<i+9||memcmp(p,prefix,i)||p[i]<'1'||p[i]>'3'||memcmp(p+i+1," target=",8))return so_new(PY3_SOBJ_NONE);
    i+=9;size_t target=i,len=so_regex_legacy_id(p+i,n-i);if(!len)return so_new(PY3_SOBJ_NONE);i+=len;
    const char *optional[]={" org="," slh="};for(size_t j=0;j<2;j++)if(n-i>=5&&!memcmp(p+i,optional[j],5)){i+=5;size_t k=so_regex_legacy_id(p+i,n-i);if(!k)return so_new(PY3_SOBJ_NONE);i+=k;}
    if(i!=n)return so_new(PY3_SOBJ_NONE);
    SORef r=so_new(PY3_SOBJ_MATCH),all=so_text_span(p,n),group=so_text_span(p+target,len);SOValue *v=so_get(r);
    return v&&all&&group&&so_add(v,0,all)&&so_add(v,0,group)?r:0;
}
static inline SORef so_regex_compile(SOValue *pattern){
    if(so_is_text(pattern)&&so_regex_legacy_marker(pattern->text))return so_text(PY3_SOBJ_REGEX,pattern->text);
    char posix[513];if(!so_is_text(pattern)||!so_regex_translate(pattern->text,posix))return so_err("ValueError","regex outside reviewed ASCII subset");
    regex_t re;locale_t loc=newlocale(LC_ALL_MASK,"C",(locale_t)0);if(!loc)return 0;locale_t old=uselocale(loc);
    int rc=regcomp(&re,posix,REG_EXTENDED);if(!rc)regfree(&re);uselocale(old);freelocale(loc);
    return rc?so_err("ValueError","invalid regex pattern"):so_text(PY3_SOBJ_REGEX,pattern->text);
}
/* Fullmatch-only extension: literal prefix + decimal run + repeated
 * hyphen-separated decimal runs. Python str \d means Unicode Nd, not
 * POSIX C-locale [0-9]. The table follows the existing Unicode 15.1 runtime. */
static inline int so_re_decimal(uint32_t cp){
    static const uint32_t starts[]={
    0x30,0x660,0x6F0,0x7C0,0x966,0x9E6,0xA66,0xAE6,
    0xB66,0xBE6,0xC66,0xCE6,0xD66,0xDE6,0xE50,0xED0,
    0xF20,0x1040,0x1090,0x17E0,0x1810,0x1946,0x19D0,0x1A80,
    0x1A90,0x1B50,0x1BB0,0x1C40,0x1C50,0xA620,0xA8D0,0xA900,
    0xA9D0,0xA9F0,0xAA50,0xABF0,0xFF10,0x104A0,0x10D30,0x11066,
    0x110F0,0x11136,0x111D0,0x112F0,0x11450,0x114D0,0x11650,0x116C0,
    0x11730,0x118E0,0x11950,0x11C50,0x11D50,0x11DA0,0x11F50,0x16A60,
    0x16AC0,0x16B50,0x1D7CE,0x1D7D8,0x1D7E2,0x1D7EC,0x1D7F6,0x1E140,
    0x1E2F0,0x1E4F0,0x1E950,0x1FBF0,
    };
    for(size_t i=0;i<sizeof(starts)/sizeof(starts[0]);i++){
        if(cp<starts[i])return 0;
        if(cp-starts[i]<10)return 1;
    }
    return 0;
}
static inline int so_re_decimal_runs_pattern(const char *pattern,size_t *prefix,unsigned *minimum){
    const char *p=pattern;
    if(!p||strlen(p)>512)return 0;
    while(so_re_atomchar((unsigned char)*p))p++;
    if(p==pattern||strncmp(p,"\\d+(?:-\\d+){",12))return 0;
    *prefix=(size_t)(p-pattern);p+=12;
    if(*p<'1'||*p>'9')return 0;
    unsigned n=0,k=0;
    while(*p>='0'&&*p<='9'){if(++k>3)return 0;n=n*10+(*p++-'0');}
    if(strcmp(p,",}"))return 0;
    *minimum=n;return 1;
}
static inline SORef so_re_decimal_runs_match(SOValue *input,const char *pattern,size_t prefix,unsigned minimum){
    if(!so_text_value(input))return so_err("TypeError","regex pattern and input must have matching supported types");
    size_t len=so_text_size(input),i=prefix;
    const unsigned char *text=(const unsigned char*)input->text;
    if(len<prefix||memcmp(text,pattern,prefix))return so_new(PY3_SOBJ_NONE);
    unsigned groups=0;
    for(;;){
        size_t start=i;
        while(i<len){
            uint32_t cp;int valid;size_t k=so_utf8_one(text+i,len-i,&cp,&valid);
            if(!valid||!so_re_decimal(cp))break;
            i+=k;
        }
        if(i==start)return so_new(PY3_SOBJ_NONE);
        if(i==len)break;
        if(text[i++]!='-')return so_new(PY3_SOBJ_NONE);
        groups++;
    }
    if(groups<minimum)return so_new(PY3_SOBJ_NONE);
    return so_text(PY3_SOBJ_MATCH,input->text);
}
/* Restricted anchored named-segment grammar. Validate the whole expression
 * before matching. Literal segments and whole nonempty captures only. */
static inline int so_re_lower(char c){return c>='a'&&c<='z';}
static inline SORef so_regex_named_segments_sub(SOValue *input){
    if(!so_text_value(input))return so_err("TypeError","regex substitution requires text");
    SOBuf out={0};size_t n=so_text_size(input);const char *p=input->text;SORef r=0;
    for(size_t i=0;i<n;){
        if(p[i]=='{'&&i+1<n&&so_re_lower(p[i+1])){
            size_t j=i+2;while(j<n&&so_re_lower(p[j]))j++;
            if(j<n&&p[j]=='}'){
                if(!so_bs(&out,"(?P<")||!so_buf(&out,p+i+1,j-i-1)||!so_bs(&out,">[^/]+)"))goto done;
                i=j+1;continue;
            }
        }
        if(!so_bc(&out,p[i++]))goto done;
    }
    r=so_text_span(out.p?out.p:"",out.n);
    done:free(out.p);return r;
}
typedef struct {const char *p;size_t n;int capture;} SORegexSegment;
static inline SORef so_regex_named_segments_match(SOValue *pattern,SOValue *input){
    if(!so_text_value(pattern)||!so_text_value(input))return so_err("TypeError","regex pattern and input must be text");
    const char *p=pattern->text;size_t pn=so_text_size(pattern);
    if(pn<3||pn>512||p[0]!='^'||p[1]!='/'||p[pn-1]!='$')goto unsupported;
    SORegexSegment segments[512];size_t count=0,i=2,end=pn-1;
    for(;;){
        if(count==512)goto unsupported;
        size_t start=i;
        if(end-i>=4&&!memcmp(p+i,"(?P<",4)){
            i+=4;start=i;while(i<end&&so_re_lower(p[i]))i++;
            size_t n=i-start;
            if(!n||end-i<7||memcmp(p+i,">[^/]+)",7))goto unsupported;
            for(size_t j=0;j<count;j++)if(segments[j].capture&&segments[j].n==n&&!memcmp(segments[j].p,p+start,n))goto unsupported;
            segments[count++]=(SORegexSegment){p+start,n,1};i+=7;
        }else{
            while(i<end&&p[i]!='/'){
                if(!so_re_atomchar((unsigned char)p[i]))goto unsupported;
                i++;
            }
            segments[count++]=(SORegexSegment){p+start,i-start,0};
        }
        if(i==end)break;
        if(p[i++]!='/')goto unsupported;
    }
    const char *text=input->text;size_t n=so_text_size(input),at=0,starts[512],lengths[512];
    for(size_t j=0;j<count;j++){
        if(at>=n||text[at++]!='/')return so_new(PY3_SOBJ_NONE);
        size_t start=at;while(at<n&&text[at]!='/')at++;
        size_t length=at-start;SORegexSegment seg=segments[j];
        if(seg.capture){if(!length)return so_new(PY3_SOBJ_NONE);}
        else {
            /* Python $ permits one final LF; a greedy capture consumes it. */
            if(j+1==count&&at==n&&length==seg.n+1&&text[at-1]=='\n'){length--;at--;}
            if(length!=seg.n||memcmp(text+start,seg.p,length))return so_new(PY3_SOBJ_NONE);
        }
        starts[j]=start;lengths[j]=length;
    }
    if(at!=n&&!(at+1==n&&text[at]=='\n'))return so_new(PY3_SOBJ_NONE);
    SORef r=so_new(PY3_SOBJ_MATCH);SOValue *m=so_get(r);
    SORef full=so_text_span(text,at);if(!m||!full||!so_add(m,0,full))return 0;
    for(size_t j=0;j<count;j++)if(segments[j].capture){
        SORef k=so_text_span(segments[j].p,segments[j].n),v=so_text_span(text+starts[j],lengths[j]);
        if(!k||!v||!so_add(m,k,v))return 0;
    }
    return r;
    unsupported:return so_err("ValueError","regex outside reviewed named-segment subset");
}
static inline SORef so_regex_groupdict(SOValue *m){
    if(m->kind!=PY3_SOBJ_MATCH)return so_err("AttributeError","object has no groupdict");
    SORef r=so_new(PY3_SOBJ_DICT);SOValue *d=so_get(r);if(!d)return 0;
    for(size_t i=1;i<m->count;i++)if(m->items[i].k&&!so_add(d,m->items[i].k,m->items[i].v))return 0;
    return r;
}
static inline SORef so_regex_match(SOValue *pattern,SOValue *input,int full){
    if(pattern&&(pattern->kind==PY3_SOBJ_REGEX||pattern->kind==PY3_SOBJ_STR)&&so_regex_legacy_marker(pattern->text))return full==1?so_regex_legacy_fullmatch(input):so_err("ValueError","legacy ownership marker supports only fullmatch");
    size_t prefix;unsigned minimum;
    if(full==1&&pattern&&pattern->kind==PY3_SOBJ_STR&&so_re_decimal_runs_pattern(pattern->text,&prefix,&minimum))
        return so_re_decimal_runs_match(input,pattern->text,prefix,minimum);
    int binary=pattern&&pattern->kind==PY3_SOBJ_BYTES;
    int capture=pattern&&!binary&&(pattern->kind==PY3_SOBJ_REGEX||pattern->kind==PY3_SOBJ_STR)&&so_regex_capture_reviewed(pattern->text);
    if(!pattern||(binary?(full!=1||!so_binary(input)):
       ((pattern->kind!=PY3_SOBJ_REGEX&&pattern->kind!=PY3_SOBJ_STR)||!((capture||full==1)?so_text_value(input):so_is_text(input)))))
        return so_err("TypeError","regex pattern and input must have matching supported types");
    if(binary&&(memchr(pattern->text,0,(size_t)pattern->num)||so_regex_capture_reviewed(pattern->text)))return so_err("ValueError","regex outside reviewed ASCII subset");
    char posix[513];if(!so_regex_translate(pattern->text,posix))return so_err("ValueError","regex outside reviewed ASCII subset");
    /* The reviewed grammar cannot match NUL. POSIX regexec uses a C string;
     * reject embedded NUL rather than accepting a truncated byte sequence. */
    if(binary&&memchr(input->text,0,(size_t)input->num))return so_new(PY3_SOBJ_NONE);
    size_t count=capture?3:1;
    if(!binary&&(capture||full==1)&&memchr(input->text,0,so_text_size(input)))return so_new(PY3_SOBJ_NONE);
    regex_t re;regmatch_t groups[3]={{0}};locale_t loc=newlocale(LC_ALL_MASK,"C",(locale_t)0);if(!loc)return 0;locale_t old=uselocale(loc);
    int rc=regcomp(&re,posix,REG_EXTENDED);if(rc){uselocale(old);freelocale(loc);return so_err("ValueError","invalid regex pattern");}
    size_t len=binary?(size_t)input->num:strlen(input->text),pn=strlen(pattern->text);rc=regexec(&re,input->text,count,groups,0);
    regmatch_t m=groups[0];
    /* Python $ also matches immediately before a final LF. A fullmatch
     * must consume the entire string, so this exception is match-only. */
    if(full!=1&&len&&input->text[len-1]=='\n'&&pn&&pattern->text[pn-1]=='$'){
        regmatch_t candidates[3];char *tmp=strndup(input->text,len-1);if(!tmp){regfree(&re);uselocale(old);freelocale(loc);return 0;}
        int alt=regexec(&re,tmp,count,candidates,0);free(tmp);
        if(!alt&&(rc==REG_NOMATCH||(!rc&&candidates[0].rm_so<m.rm_so))){rc=0;m=candidates[0];memcpy(groups,candidates,count*sizeof(regmatch_t));}
        else if(alt&&alt!=REG_NOMATCH)rc=alt;}
    regfree(&re);uselocale(old);freelocale(loc);
    if(rc==REG_NOMATCH||(!rc&&((full!=2&&m.rm_so!=0)||(full==1&&(size_t)m.rm_eo!=len))))return so_new(PY3_SOBJ_NONE);
    if(rc)return so_err("RuntimeError","native regex execution failed");
    if(capture){
        SORef r=so_new(PY3_SOBJ_MATCH);SOValue *v=so_get(r);if(!v)return 0;
        for(size_t i=0;i<count;i++){SORef val=groups[i].rm_so<0?so_new(PY3_SOBJ_NONE):so_text_span(input->text+groups[i].rm_so,(size_t)(groups[i].rm_eo-groups[i].rm_so));if(!val||!so_add(v,0,val))return 0;}
        return r;
    }
    char *matched=strndup(input->text+m.rm_so,(size_t)(m.rm_eo-m.rm_so));if(!matched)return 0;SORef r=so_text(PY3_SOBJ_MATCH,matched);free(matched);SOValue *v=so_get(r);if(v)v->num=binary;return r;
}
/* Exact fixed-pattern redaction for the two Mother error-envelope regexes.
 * Unicode 15.1 Python word characters, generated from str.isalnum plus '_'.
 * No general regex execution or replacement callback is admitted. */
static inline int so_redact_word(uint32_t cp){
    static const uint32_t ranges[][2]={
    {0x30,0x39},{0x41,0x5A},{0x5F,0x5F},{0x61,0x7A},{0xAA,0xAA},{0xB2,0xB3},
    {0xB5,0xB5},{0xB9,0xBA},{0xBC,0xBE},{0xC0,0xD6},{0xD8,0xF6},{0xF8,0x2C1},
    {0x2C6,0x2D1},{0x2E0,0x2E4},{0x2EC,0x2EC},{0x2EE,0x2EE},{0x370,0x374},{0x376,0x377},
    {0x37A,0x37D},{0x37F,0x37F},{0x386,0x386},{0x388,0x38A},{0x38C,0x38C},{0x38E,0x3A1},
    {0x3A3,0x3F5},{0x3F7,0x481},{0x48A,0x52F},{0x531,0x556},{0x559,0x559},{0x560,0x588},
    {0x5D0,0x5EA},{0x5EF,0x5F2},{0x620,0x64A},{0x660,0x669},{0x66E,0x66F},{0x671,0x6D3},
    {0x6D5,0x6D5},{0x6E5,0x6E6},{0x6EE,0x6FC},{0x6FF,0x6FF},{0x710,0x710},{0x712,0x72F},
    {0x74D,0x7A5},{0x7B1,0x7B1},{0x7C0,0x7EA},{0x7F4,0x7F5},{0x7FA,0x7FA},{0x800,0x815},
    {0x81A,0x81A},{0x824,0x824},{0x828,0x828},{0x840,0x858},{0x860,0x86A},{0x870,0x887},
    {0x889,0x88E},{0x8A0,0x8C9},{0x904,0x939},{0x93D,0x93D},{0x950,0x950},{0x958,0x961},
    {0x966,0x96F},{0x971,0x980},{0x985,0x98C},{0x98F,0x990},{0x993,0x9A8},{0x9AA,0x9B0},
    {0x9B2,0x9B2},{0x9B6,0x9B9},{0x9BD,0x9BD},{0x9CE,0x9CE},{0x9DC,0x9DD},{0x9DF,0x9E1},
    {0x9E6,0x9F1},{0x9F4,0x9F9},{0x9FC,0x9FC},{0xA05,0xA0A},{0xA0F,0xA10},{0xA13,0xA28},
    {0xA2A,0xA30},{0xA32,0xA33},{0xA35,0xA36},{0xA38,0xA39},{0xA59,0xA5C},{0xA5E,0xA5E},
    {0xA66,0xA6F},{0xA72,0xA74},{0xA85,0xA8D},{0xA8F,0xA91},{0xA93,0xAA8},{0xAAA,0xAB0},
    {0xAB2,0xAB3},{0xAB5,0xAB9},{0xABD,0xABD},{0xAD0,0xAD0},{0xAE0,0xAE1},{0xAE6,0xAEF},
    {0xAF9,0xAF9},{0xB05,0xB0C},{0xB0F,0xB10},{0xB13,0xB28},{0xB2A,0xB30},{0xB32,0xB33},
    {0xB35,0xB39},{0xB3D,0xB3D},{0xB5C,0xB5D},{0xB5F,0xB61},{0xB66,0xB6F},{0xB71,0xB77},
    {0xB83,0xB83},{0xB85,0xB8A},{0xB8E,0xB90},{0xB92,0xB95},{0xB99,0xB9A},{0xB9C,0xB9C},
    {0xB9E,0xB9F},{0xBA3,0xBA4},{0xBA8,0xBAA},{0xBAE,0xBB9},{0xBD0,0xBD0},{0xBE6,0xBF2},
    {0xC05,0xC0C},{0xC0E,0xC10},{0xC12,0xC28},{0xC2A,0xC39},{0xC3D,0xC3D},{0xC58,0xC5A},
    {0xC5D,0xC5D},{0xC60,0xC61},{0xC66,0xC6F},{0xC78,0xC7E},{0xC80,0xC80},{0xC85,0xC8C},
    {0xC8E,0xC90},{0xC92,0xCA8},{0xCAA,0xCB3},{0xCB5,0xCB9},{0xCBD,0xCBD},{0xCDD,0xCDE},
    {0xCE0,0xCE1},{0xCE6,0xCEF},{0xCF1,0xCF2},{0xD04,0xD0C},{0xD0E,0xD10},{0xD12,0xD3A},
    {0xD3D,0xD3D},{0xD4E,0xD4E},{0xD54,0xD56},{0xD58,0xD61},{0xD66,0xD78},{0xD7A,0xD7F},
    {0xD85,0xD96},{0xD9A,0xDB1},{0xDB3,0xDBB},{0xDBD,0xDBD},{0xDC0,0xDC6},{0xDE6,0xDEF},
    {0xE01,0xE30},{0xE32,0xE33},{0xE40,0xE46},{0xE50,0xE59},{0xE81,0xE82},{0xE84,0xE84},
    {0xE86,0xE8A},{0xE8C,0xEA3},{0xEA5,0xEA5},{0xEA7,0xEB0},{0xEB2,0xEB3},{0xEBD,0xEBD},
    {0xEC0,0xEC4},{0xEC6,0xEC6},{0xED0,0xED9},{0xEDC,0xEDF},{0xF00,0xF00},{0xF20,0xF33},
    {0xF40,0xF47},{0xF49,0xF6C},{0xF88,0xF8C},{0x1000,0x102A},{0x103F,0x1049},{0x1050,0x1055},
    {0x105A,0x105D},{0x1061,0x1061},{0x1065,0x1066},{0x106E,0x1070},{0x1075,0x1081},{0x108E,0x108E},
    {0x1090,0x1099},{0x10A0,0x10C5},{0x10C7,0x10C7},{0x10CD,0x10CD},{0x10D0,0x10FA},{0x10FC,0x1248},
    {0x124A,0x124D},{0x1250,0x1256},{0x1258,0x1258},{0x125A,0x125D},{0x1260,0x1288},{0x128A,0x128D},
    {0x1290,0x12B0},{0x12B2,0x12B5},{0x12B8,0x12BE},{0x12C0,0x12C0},{0x12C2,0x12C5},{0x12C8,0x12D6},
    {0x12D8,0x1310},{0x1312,0x1315},{0x1318,0x135A},{0x1369,0x137C},{0x1380,0x138F},{0x13A0,0x13F5},
    {0x13F8,0x13FD},{0x1401,0x166C},{0x166F,0x167F},{0x1681,0x169A},{0x16A0,0x16EA},{0x16EE,0x16F8},
    {0x1700,0x1711},{0x171F,0x1731},{0x1740,0x1751},{0x1760,0x176C},{0x176E,0x1770},{0x1780,0x17B3},
    {0x17D7,0x17D7},{0x17DC,0x17DC},{0x17E0,0x17E9},{0x17F0,0x17F9},{0x1810,0x1819},{0x1820,0x1878},
    {0x1880,0x1884},{0x1887,0x18A8},{0x18AA,0x18AA},{0x18B0,0x18F5},{0x1900,0x191E},{0x1946,0x196D},
    {0x1970,0x1974},{0x1980,0x19AB},{0x19B0,0x19C9},{0x19D0,0x19DA},{0x1A00,0x1A16},{0x1A20,0x1A54},
    {0x1A80,0x1A89},{0x1A90,0x1A99},{0x1AA7,0x1AA7},{0x1B05,0x1B33},{0x1B45,0x1B4C},{0x1B50,0x1B59},
    {0x1B83,0x1BA0},{0x1BAE,0x1BE5},{0x1C00,0x1C23},{0x1C40,0x1C49},{0x1C4D,0x1C7D},{0x1C80,0x1C88},
    {0x1C90,0x1CBA},{0x1CBD,0x1CBF},{0x1CE9,0x1CEC},{0x1CEE,0x1CF3},{0x1CF5,0x1CF6},{0x1CFA,0x1CFA},
    {0x1D00,0x1DBF},{0x1E00,0x1F15},{0x1F18,0x1F1D},{0x1F20,0x1F45},{0x1F48,0x1F4D},{0x1F50,0x1F57},
    {0x1F59,0x1F59},{0x1F5B,0x1F5B},{0x1F5D,0x1F5D},{0x1F5F,0x1F7D},{0x1F80,0x1FB4},{0x1FB6,0x1FBC},
    {0x1FBE,0x1FBE},{0x1FC2,0x1FC4},{0x1FC6,0x1FCC},{0x1FD0,0x1FD3},{0x1FD6,0x1FDB},{0x1FE0,0x1FEC},
    {0x1FF2,0x1FF4},{0x1FF6,0x1FFC},{0x2070,0x2071},{0x2074,0x2079},{0x207F,0x2089},{0x2090,0x209C},
    {0x2102,0x2102},{0x2107,0x2107},{0x210A,0x2113},{0x2115,0x2115},{0x2119,0x211D},{0x2124,0x2124},
    {0x2126,0x2126},{0x2128,0x2128},{0x212A,0x212D},{0x212F,0x2139},{0x213C,0x213F},{0x2145,0x2149},
    {0x214E,0x214E},{0x2150,0x2189},{0x2460,0x249B},{0x24EA,0x24FF},{0x2776,0x2793},{0x2C00,0x2CE4},
    {0x2CEB,0x2CEE},{0x2CF2,0x2CF3},{0x2CFD,0x2CFD},{0x2D00,0x2D25},{0x2D27,0x2D27},{0x2D2D,0x2D2D},
    {0x2D30,0x2D67},{0x2D6F,0x2D6F},{0x2D80,0x2D96},{0x2DA0,0x2DA6},{0x2DA8,0x2DAE},{0x2DB0,0x2DB6},
    {0x2DB8,0x2DBE},{0x2DC0,0x2DC6},{0x2DC8,0x2DCE},{0x2DD0,0x2DD6},{0x2DD8,0x2DDE},{0x2E2F,0x2E2F},
    {0x3005,0x3007},{0x3021,0x3029},{0x3031,0x3035},{0x3038,0x303C},{0x3041,0x3096},{0x309D,0x309F},
    {0x30A1,0x30FA},{0x30FC,0x30FF},{0x3105,0x312F},{0x3131,0x318E},{0x3192,0x3195},{0x31A0,0x31BF},
    {0x31F0,0x31FF},{0x3220,0x3229},{0x3248,0x324F},{0x3251,0x325F},{0x3280,0x3289},{0x32B1,0x32BF},
    {0x3400,0x4DBF},{0x4E00,0xA48C},{0xA4D0,0xA4FD},{0xA500,0xA60C},{0xA610,0xA62B},{0xA640,0xA66E},
    {0xA67F,0xA69D},{0xA6A0,0xA6EF},{0xA717,0xA71F},{0xA722,0xA788},{0xA78B,0xA7CA},{0xA7D0,0xA7D1},
    {0xA7D3,0xA7D3},{0xA7D5,0xA7D9},{0xA7F2,0xA801},{0xA803,0xA805},{0xA807,0xA80A},{0xA80C,0xA822},
    {0xA830,0xA835},{0xA840,0xA873},{0xA882,0xA8B3},{0xA8D0,0xA8D9},{0xA8F2,0xA8F7},{0xA8FB,0xA8FB},
    {0xA8FD,0xA8FE},{0xA900,0xA925},{0xA930,0xA946},{0xA960,0xA97C},{0xA984,0xA9B2},{0xA9CF,0xA9D9},
    {0xA9E0,0xA9E4},{0xA9E6,0xA9FE},{0xAA00,0xAA28},{0xAA40,0xAA42},{0xAA44,0xAA4B},{0xAA50,0xAA59},
    {0xAA60,0xAA76},{0xAA7A,0xAA7A},{0xAA7E,0xAAAF},{0xAAB1,0xAAB1},{0xAAB5,0xAAB6},{0xAAB9,0xAABD},
    {0xAAC0,0xAAC0},{0xAAC2,0xAAC2},{0xAADB,0xAADD},{0xAAE0,0xAAEA},{0xAAF2,0xAAF4},{0xAB01,0xAB06},
    {0xAB09,0xAB0E},{0xAB11,0xAB16},{0xAB20,0xAB26},{0xAB28,0xAB2E},{0xAB30,0xAB5A},{0xAB5C,0xAB69},
    {0xAB70,0xABE2},{0xABF0,0xABF9},{0xAC00,0xD7A3},{0xD7B0,0xD7C6},{0xD7CB,0xD7FB},{0xF900,0xFA6D},
    {0xFA70,0xFAD9},{0xFB00,0xFB06},{0xFB13,0xFB17},{0xFB1D,0xFB1D},{0xFB1F,0xFB28},{0xFB2A,0xFB36},
    {0xFB38,0xFB3C},{0xFB3E,0xFB3E},{0xFB40,0xFB41},{0xFB43,0xFB44},{0xFB46,0xFBB1},{0xFBD3,0xFD3D},
    {0xFD50,0xFD8F},{0xFD92,0xFDC7},{0xFDF0,0xFDFB},{0xFE70,0xFE74},{0xFE76,0xFEFC},{0xFF10,0xFF19},
    {0xFF21,0xFF3A},{0xFF41,0xFF5A},{0xFF66,0xFFBE},{0xFFC2,0xFFC7},{0xFFCA,0xFFCF},{0xFFD2,0xFFD7},
    {0xFFDA,0xFFDC},{0x10000,0x1000B},{0x1000D,0x10026},{0x10028,0x1003A},{0x1003C,0x1003D},{0x1003F,0x1004D},
    {0x10050,0x1005D},{0x10080,0x100FA},{0x10107,0x10133},{0x10140,0x10178},{0x1018A,0x1018B},{0x10280,0x1029C},
    {0x102A0,0x102D0},{0x102E1,0x102FB},{0x10300,0x10323},{0x1032D,0x1034A},{0x10350,0x10375},{0x10380,0x1039D},
    {0x103A0,0x103C3},{0x103C8,0x103CF},{0x103D1,0x103D5},{0x10400,0x1049D},{0x104A0,0x104A9},{0x104B0,0x104D3},
    {0x104D8,0x104FB},{0x10500,0x10527},{0x10530,0x10563},{0x10570,0x1057A},{0x1057C,0x1058A},{0x1058C,0x10592},
    {0x10594,0x10595},{0x10597,0x105A1},{0x105A3,0x105B1},{0x105B3,0x105B9},{0x105BB,0x105BC},{0x10600,0x10736},
    {0x10740,0x10755},{0x10760,0x10767},{0x10780,0x10785},{0x10787,0x107B0},{0x107B2,0x107BA},{0x10800,0x10805},
    {0x10808,0x10808},{0x1080A,0x10835},{0x10837,0x10838},{0x1083C,0x1083C},{0x1083F,0x10855},{0x10858,0x10876},
    {0x10879,0x1089E},{0x108A7,0x108AF},{0x108E0,0x108F2},{0x108F4,0x108F5},{0x108FB,0x1091B},{0x10920,0x10939},
    {0x10980,0x109B7},{0x109BC,0x109CF},{0x109D2,0x10A00},{0x10A10,0x10A13},{0x10A15,0x10A17},{0x10A19,0x10A35},
    {0x10A40,0x10A48},{0x10A60,0x10A7E},{0x10A80,0x10A9F},{0x10AC0,0x10AC7},{0x10AC9,0x10AE4},{0x10AEB,0x10AEF},
    {0x10B00,0x10B35},{0x10B40,0x10B55},{0x10B58,0x10B72},{0x10B78,0x10B91},{0x10BA9,0x10BAF},{0x10C00,0x10C48},
    {0x10C80,0x10CB2},{0x10CC0,0x10CF2},{0x10CFA,0x10D23},{0x10D30,0x10D39},{0x10E60,0x10E7E},{0x10E80,0x10EA9},
    {0x10EB0,0x10EB1},{0x10F00,0x10F27},{0x10F30,0x10F45},{0x10F51,0x10F54},{0x10F70,0x10F81},{0x10FB0,0x10FCB},
    {0x10FE0,0x10FF6},{0x11003,0x11037},{0x11052,0x1106F},{0x11071,0x11072},{0x11075,0x11075},{0x11083,0x110AF},
    {0x110D0,0x110E8},{0x110F0,0x110F9},{0x11103,0x11126},{0x11136,0x1113F},{0x11144,0x11144},{0x11147,0x11147},
    {0x11150,0x11172},{0x11176,0x11176},{0x11183,0x111B2},{0x111C1,0x111C4},{0x111D0,0x111DA},{0x111DC,0x111DC},
    {0x111E1,0x111F4},{0x11200,0x11211},{0x11213,0x1122B},{0x1123F,0x11240},{0x11280,0x11286},{0x11288,0x11288},
    {0x1128A,0x1128D},{0x1128F,0x1129D},{0x1129F,0x112A8},{0x112B0,0x112DE},{0x112F0,0x112F9},{0x11305,0x1130C},
    {0x1130F,0x11310},{0x11313,0x11328},{0x1132A,0x11330},{0x11332,0x11333},{0x11335,0x11339},{0x1133D,0x1133D},
    {0x11350,0x11350},{0x1135D,0x11361},{0x11400,0x11434},{0x11447,0x1144A},{0x11450,0x11459},{0x1145F,0x11461},
    {0x11480,0x114AF},{0x114C4,0x114C5},{0x114C7,0x114C7},{0x114D0,0x114D9},{0x11580,0x115AE},{0x115D8,0x115DB},
    {0x11600,0x1162F},{0x11644,0x11644},{0x11650,0x11659},{0x11680,0x116AA},{0x116B8,0x116B8},{0x116C0,0x116C9},
    {0x11700,0x1171A},{0x11730,0x1173B},{0x11740,0x11746},{0x11800,0x1182B},{0x118A0,0x118F2},{0x118FF,0x11906},
    {0x11909,0x11909},{0x1190C,0x11913},{0x11915,0x11916},{0x11918,0x1192F},{0x1193F,0x1193F},{0x11941,0x11941},
    {0x11950,0x11959},{0x119A0,0x119A7},{0x119AA,0x119D0},{0x119E1,0x119E1},{0x119E3,0x119E3},{0x11A00,0x11A00},
    {0x11A0B,0x11A32},{0x11A3A,0x11A3A},{0x11A50,0x11A50},{0x11A5C,0x11A89},{0x11A9D,0x11A9D},{0x11AB0,0x11AF8},
    {0x11C00,0x11C08},{0x11C0A,0x11C2E},{0x11C40,0x11C40},{0x11C50,0x11C6C},{0x11C72,0x11C8F},{0x11D00,0x11D06},
    {0x11D08,0x11D09},{0x11D0B,0x11D30},{0x11D46,0x11D46},{0x11D50,0x11D59},{0x11D60,0x11D65},{0x11D67,0x11D68},
    {0x11D6A,0x11D89},{0x11D98,0x11D98},{0x11DA0,0x11DA9},{0x11EE0,0x11EF2},{0x11F02,0x11F02},{0x11F04,0x11F10},
    {0x11F12,0x11F33},{0x11F50,0x11F59},{0x11FB0,0x11FB0},{0x11FC0,0x11FD4},{0x12000,0x12399},{0x12400,0x1246E},
    {0x12480,0x12543},{0x12F90,0x12FF0},{0x13000,0x1342F},{0x13441,0x13446},{0x14400,0x14646},{0x16800,0x16A38},
    {0x16A40,0x16A5E},{0x16A60,0x16A69},{0x16A70,0x16ABE},{0x16AC0,0x16AC9},{0x16AD0,0x16AED},{0x16B00,0x16B2F},
    {0x16B40,0x16B43},{0x16B50,0x16B59},{0x16B5B,0x16B61},{0x16B63,0x16B77},{0x16B7D,0x16B8F},{0x16E40,0x16E96},
    {0x16F00,0x16F4A},{0x16F50,0x16F50},{0x16F93,0x16F9F},{0x16FE0,0x16FE1},{0x16FE3,0x16FE3},{0x17000,0x187F7},
    {0x18800,0x18CD5},{0x18D00,0x18D08},{0x1AFF0,0x1AFF3},{0x1AFF5,0x1AFFB},{0x1AFFD,0x1AFFE},{0x1B000,0x1B122},
    {0x1B132,0x1B132},{0x1B150,0x1B152},{0x1B155,0x1B155},{0x1B164,0x1B167},{0x1B170,0x1B2FB},{0x1BC00,0x1BC6A},
    {0x1BC70,0x1BC7C},{0x1BC80,0x1BC88},{0x1BC90,0x1BC99},{0x1D2C0,0x1D2D3},{0x1D2E0,0x1D2F3},{0x1D360,0x1D378},
    {0x1D400,0x1D454},{0x1D456,0x1D49C},{0x1D49E,0x1D49F},{0x1D4A2,0x1D4A2},{0x1D4A5,0x1D4A6},{0x1D4A9,0x1D4AC},
    {0x1D4AE,0x1D4B9},{0x1D4BB,0x1D4BB},{0x1D4BD,0x1D4C3},{0x1D4C5,0x1D505},{0x1D507,0x1D50A},{0x1D50D,0x1D514},
    {0x1D516,0x1D51C},{0x1D51E,0x1D539},{0x1D53B,0x1D53E},{0x1D540,0x1D544},{0x1D546,0x1D546},{0x1D54A,0x1D550},
    {0x1D552,0x1D6A5},{0x1D6A8,0x1D6C0},{0x1D6C2,0x1D6DA},{0x1D6DC,0x1D6FA},{0x1D6FC,0x1D714},{0x1D716,0x1D734},
    {0x1D736,0x1D74E},{0x1D750,0x1D76E},{0x1D770,0x1D788},{0x1D78A,0x1D7A8},{0x1D7AA,0x1D7C2},{0x1D7C4,0x1D7CB},
    {0x1D7CE,0x1D7FF},{0x1DF00,0x1DF1E},{0x1DF25,0x1DF2A},{0x1E030,0x1E06D},{0x1E100,0x1E12C},{0x1E137,0x1E13D},
    {0x1E140,0x1E149},{0x1E14E,0x1E14E},{0x1E290,0x1E2AD},{0x1E2C0,0x1E2EB},{0x1E2F0,0x1E2F9},{0x1E4D0,0x1E4EB},
    {0x1E4F0,0x1E4F9},{0x1E7E0,0x1E7E6},{0x1E7E8,0x1E7EB},{0x1E7ED,0x1E7EE},{0x1E7F0,0x1E7FE},{0x1E800,0x1E8C4},
    {0x1E8C7,0x1E8CF},{0x1E900,0x1E943},{0x1E94B,0x1E94B},{0x1E950,0x1E959},{0x1EC71,0x1ECAB},{0x1ECAD,0x1ECAF},
    {0x1ECB1,0x1ECB4},{0x1ED01,0x1ED2D},{0x1ED2F,0x1ED3D},{0x1EE00,0x1EE03},{0x1EE05,0x1EE1F},{0x1EE21,0x1EE22},
    {0x1EE24,0x1EE24},{0x1EE27,0x1EE27},{0x1EE29,0x1EE32},{0x1EE34,0x1EE37},{0x1EE39,0x1EE39},{0x1EE3B,0x1EE3B},
    {0x1EE42,0x1EE42},{0x1EE47,0x1EE47},{0x1EE49,0x1EE49},{0x1EE4B,0x1EE4B},{0x1EE4D,0x1EE4F},{0x1EE51,0x1EE52},
    {0x1EE54,0x1EE54},{0x1EE57,0x1EE57},{0x1EE59,0x1EE59},{0x1EE5B,0x1EE5B},{0x1EE5D,0x1EE5D},{0x1EE5F,0x1EE5F},
    {0x1EE61,0x1EE62},{0x1EE64,0x1EE64},{0x1EE67,0x1EE6A},{0x1EE6C,0x1EE72},{0x1EE74,0x1EE77},{0x1EE79,0x1EE7C},
    {0x1EE7E,0x1EE7E},{0x1EE80,0x1EE89},{0x1EE8B,0x1EE9B},{0x1EEA1,0x1EEA3},{0x1EEA5,0x1EEA9},{0x1EEAB,0x1EEBB},
    {0x1F100,0x1F10C},{0x1FBF0,0x1FBF9},{0x20000,0x2A6DF},{0x2A700,0x2B739},{0x2B740,0x2B81D},{0x2B820,0x2CEA1},
    {0x2CEB0,0x2EBE0},{0x2EBF0,0x2EE5D},{0x2F800,0x2FA1D},{0x30000,0x3134A},{0x31350,0x323AF},
    };
    size_t lo=0,hi=sizeof(ranges)/sizeof(ranges[0]);
    while(lo<hi){size_t mid=lo+(hi-lo)/2;if(cp<ranges[mid][0])hi=mid;else if(cp>ranges[mid][1])lo=mid+1;else return 1;}return 0;
}
static inline uint32_t so_redact_fold(uint32_t cp){
    if(cp>='A'&&cp<='Z')return cp+32;
    if(cp==0x130||cp==0x131)return 'i';
    if(cp==0x17f)return 's';if(cp==0x212a)return 'k';return cp;
}
static inline size_t so_redact_literal(const unsigned char *p,size_t n,const char *literal){
    size_t i=0;for(;*literal;literal++){
        if(i>=n)return 0;uint32_t cp;int valid;size_t k=so_utf8_one(p+i,n-i,&cp,&valid);
        if(!valid||so_redact_fold(cp)!=(unsigned char)*literal)return 0;i+=k;
    }return i;
}
static inline size_t so_redact_key(const unsigned char *p,size_t n){
    const char *keys[]={"password","passwd","secret","token","api","private","credential"};
    for(size_t j=0;j<sizeof(keys)/sizeof(keys[0]);j++){
        size_t k=so_redact_literal(p,n,keys[j]);if(!k)continue;
        if(j==4||j==5){if(k<n&&(p[k]=='_'||p[k]=='-'))k++;size_t end=so_redact_literal(p+k,n-k,"key");if(!end)continue;k+=end;}
        return k;
    }return 0;
}
static inline size_t so_redact_spaces(const unsigned char *p,size_t n){
    size_t i=0;while(i<n){uint32_t cp;int valid;size_t k=so_utf8_one(p+i,n-i,&cp,&valid);if(!valid||!so_unicode_space(cp))break;i+=k;}return i;
}
static inline int so_redact_bearer_char(uint32_t cp){
    cp=so_redact_fold(cp);return (cp>='a'&&cp<='z')||(cp>='0'&&cp<='9')||(cp<128&&strchr("._~+/=-",(int)cp)!=NULL&&cp!=0);
}
static inline SORef so_regex_redact(SOValue *input,int bearer){
    if(!so_text_value(input))return so_err("TypeError","redaction requires text");
    const unsigned char *p=(const unsigned char*)input->text;size_t n=so_text_size(input),i=0,last=0;int word=0;SOBuf out={0};SORef result=0;
    while(i<n){uint32_t cp;int valid;size_t k=so_utf8_one(p+i,n-i,&cp,&valid);if(!valid){result=so_err("UnicodeError","invalid redaction input");goto done;}
        size_t key=word?0:bearer?so_redact_literal(p+i,n-i,"bearer"):so_redact_key(p+i,n-i);
        if(key){size_t j=i+key,spaces=so_redact_spaces(p+j,n-j);j+=spaces;int admitted=0;
            if(bearer)admitted=spaces>0;else if(j<n&&(p[j]==':'||p[j]=='=')){j++;j+=so_redact_spaces(p+j,n-j);admitted=1;}
            if(admitted){size_t start=j;int endword=0;while(j<n){uint32_t c;int ok;size_t z=so_utf8_one(p+j,n-j,&c,&ok);if(!ok){result=so_err("UnicodeError","invalid redaction input");goto done;}
                    if(bearer?!so_redact_bearer_char(c):(so_unicode_space(c)||c==','||c==';'))break;endword=so_redact_word(c);j+=z;}
                if(j>start){if(!so_buf(&out,(const char*)p+last,i-last))goto overflow;
                    if(bearer){if(!so_bs(&out,"Bearer [REDACTED]"))goto overflow;}
                    else if(!so_buf(&out,(const char*)p+i,key)||!so_bs(&out,"=[REDACTED]"))goto overflow;
                    last=i=j;word=endword;continue;}
            }
        }word=so_redact_word(cp);i+=k;
    }
    if(!so_buf(&out,(const char*)p+last,n-last))goto overflow;
    result=so_text_span(out.p?out.p:"",out.n);goto done;
    overflow:result=so_err("OverflowError","redaction output exceeds native bound");
    done:free(out.p);return result;
}
static inline SORef so_regex_sub_literal(SOValue *pattern,SOValue *replacement,SOValue *input){
    if(!pattern||pattern->kind!=PY3_SOBJ_REGEX||!so_is_text(replacement)||!so_is_text(input))return so_err("TypeError","compiled regex substitution requires ASCII strings");
    char posix[513];const char *p=pattern->text;
    if(!so_regex_translate(p,posix)||strchr(replacement->text,'\\')||*p=='^'||strchr(p,'$')||strstr(p,"\\Z"))return so_err("ValueError","regex substitution outside reviewed domain");
    unsigned repeats=0;int inclass=0;
    for(;*p;p++){if(*p=='\\'){p++;continue;}if(*p=='['){inclass=1;continue;}if(*p==']'){inclass=0;continue;}if(inclass)continue;if(*p=='+'||*p=='*'||*p=='?'||*p=='{')repeats++;}
    if(repeats>1)return so_err("ValueError","ambiguous regex substitution outside reviewed domain");
    regex_t re;locale_t loc=newlocale(LC_ALL_MASK,"C",(locale_t)0);if(!loc)return 0;locale_t old=uselocale(loc);
    int rc=regcomp(&re,posix,REG_EXTENDED);if(rc){uselocale(old);freelocale(loc);return so_err("ValueError","invalid regex pattern");}
    regmatch_t m;SOBuf out={0};const char *at=input->text;SORef result=0;
    if(!regexec(&re,"",1,&m,0)){result=so_err("ValueError","empty regex matches outside reviewed substitution domain");goto done_sub;}
    for(;;){rc=regexec(&re,at,1,&m,0);if(rc==REG_NOMATCH){if(so_bs(&out,at))result=so_text_span(out.p?out.p:"",out.n);break;}
        if(rc||m.rm_so<0||m.rm_eo<=m.rm_so){result=so_err("RuntimeError","native regex substitution failed");break;}
        if(!so_buf(&out,at,(size_t)m.rm_so)||!so_bs(&out,replacement->text)){result=so_err("OverflowError","regex substitution output exceeds native bound");break;}at+=m.rm_eo;}
    done_sub:free(out.p);regfree(&re);uselocale(old);freelocale(loc);return result;
}
static inline SORef so_round_digits(SOValue *x,SOValue *n){
    if(!so_integer(n)||n->kind==PY3_SOBJ_BIGINT||n->num<0||n->num>15)return so_err("TypeError","round digits outside reviewed domain");
    if(so_integer(x))return x->kind==PY3_SOBJ_BOOL?so_num(PY3_SOBJ_INT,x->num):x->identity;
    if(x->kind!=PY3_SOBJ_FLOAT)return so_err("TypeError","round requires a real numeric object");
    /* Correctly rounded decimal formatting of the exact binary64 operand,
     * followed by correctly rounded conversion back to binary64. No scaling
     * multiplication, which would introduce double-rounding errors. */
    if(fegetround()!=FE_TONEAREST)return so_err("RuntimeError","native rounding mode is not nearest-even");
    locale_t loc=newlocale(LC_NUMERIC_MASK,"C",(locale_t)0);if(!loc)return 0;locale_t old=uselocale(loc);
    char buf[384];int size=snprintf(buf,sizeof buf,"%.*f",(int)n->num,x->real);double v=size>=0&&size<(int)sizeof buf?strtod(buf,NULL):NAN;
    uselocale(old);freelocale(loc);return isfinite(v)?so_real_new(PY3_SOBJ_FLOAT,v,0):so_err("OverflowError","round result outside native domain");
}
/* Bounded Unicode literal-class and decimal-capture regex adapters. */
static inline int so_literal_class_contains(SOValue *alphabet,uint32_t cp){
    size_t len=so_text_size(alphabet);for(size_t i=0;i<len;){uint32_t a;int valid;size_t k=so_utf8_one((unsigned char*)alphabet->text+i,len-i,&a,&valid);if(!valid)return 0;if(a==cp)return 1;i+=k;}return 0;
}
static inline SORef so_regex_class_decimal(SOValue *alphabet,SOValue *input,long long minimum,int capture){
    if(!so_text_value(alphabet)||!so_text_value(input)||minimum<0)return so_err("TypeError","invalid literal-class regex operands");
    size_t len=so_text_size(input),i=0,start=0,count=0;const unsigned char *p=(const unsigned char*)input->text;
    if(capture){if(!len)return so_new(PY3_SOBJ_NONE);uint32_t cp;int valid;size_t k=so_utf8_one(p,len,&cp,&valid);if(!valid||!so_literal_class_contains(alphabet,cp))return so_new(PY3_SOBJ_NONE);i=start=k;}
    while(i<len){uint32_t cp;int valid;size_t k=so_utf8_one(p+i,len-i,&cp,&valid);if(!valid||!(capture?so_re_decimal(cp):so_literal_class_contains(alphabet,cp)))return so_new(PY3_SOBJ_NONE);i+=k;count++;}
    if(count<(size_t)minimum)return so_new(PY3_SOBJ_NONE);
    SORef r=so_new(PY3_SOBJ_MATCH);SOValue *m=so_get(r);if(!m||!so_add(m,0,input->identity))return 0;
    if(capture){SORef group=so_text_span(input->text+start,len-start);if(!group||!so_add(m,0,group))return 0;}return r;
}
static inline SORef so_regex_split_cspace(SOValue *input){
    if(!so_text_value(input))return so_err("TypeError","regex split requires text");SORef r=so_new(PY3_SOBJ_LIST);SOValue *out=so_get(r);if(!out)return 0;
    size_t n=so_text_size(input),i=0,start=0;const unsigned char *p=(const unsigned char*)input->text;int run=0;
    while(i<n){uint32_t cp;int valid;size_t k=so_utf8_one(p+i,n-i,&cp,&valid);if(!valid)return so_err("UnicodeError","invalid text");int sep=cp==','||cp==';'||so_unicode_space(cp);if(sep&&!run){SORef t=so_text_span(input->text+start,i-start);if(!t||!so_add(out,0,t))return 0;}if(sep)start=i+k;run=sep;i+=k;}
    SORef t=so_text_span(input->text+start,n-start);return t&&so_add(out,0,t)?r:0;
}
/* Directory snapshot for immediate consumption. Never follow nested symlinks;
 * traversal failures are explicit, including unreadable and non-ASCII names. */
static inline int so_path_scan_fd(int fd,const char *base,SOValue *out,int recursive,unsigned depth){
    if(depth>128){close(fd);return EOVERFLOW;}DIR *dir=fdopendir(fd);if(!dir){int e=errno;close(fd);return e;}int e=0;
    for(;;){errno=0;struct dirent *ent=readdir(dir);if(!ent){e=errno;break;}const char *name=ent->d_name;if(!strcmp(name,".")||!strcmp(name,".."))continue;
        if(!so_ascii_text(name)){e=EILSEQ;break;}char *path=NULL;const char *prefix=!strcmp(base,".")?"":base;size_t len=strlen(prefix);
        if(asprintf(&path,"%s%s%s",prefix,len&&prefix[len-1]!='/'?"/":"",name)<0){e=ENOMEM;break;}
        SORef item=so_text(PY3_SOBJ_PATH,path);if(!item||!so_add(out,0,item)){free(path);e=EOVERFLOW;break;}
        if(recursive){struct stat st;if(fstatat(fd,name,&st,AT_SYMLINK_NOFOLLOW)){e=errno;free(path);break;}
            if(S_ISDIR(st.st_mode)){int child=openat(fd,name,O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW);if(child<0){e=errno;free(path);break;}e=so_path_scan_fd(child,path,out,1,depth+1);if(e){free(path);break;}}}
        free(path);
    }closedir(dir);return e;
}
static inline SORef so_path_scan(SOValue *base,int recursive){
    if(base->kind!=PY3_SOBJ_PATH)return so_err("TypeError","directory enumeration requires Path");int fd=open(base->text,O_RDONLY|O_DIRECTORY|O_CLOEXEC);if(fd<0)return so_file_error(errno,"directory open failed");
    SORef r=so_new(PY3_SOBJ_LIST);SOValue *out=so_get(r);if(!out){close(fd);return 0;}int e=so_path_scan_fd(fd,base->text,out,recursive,0);return e==EILSEQ?so_err("UnicodeError","directory name outside ASCII path domain"):e?so_file_error(e,"directory enumeration failed"):r;
}
static inline int so_isinstance_kind(SOValue *x,const char *k){
    return (!strcmp(k,"Enum")&&x->kind==PY3_SOBJ_ENUM_MEMBER)||(!strcmp(k,"type")&&so_annotation_class(x))||(!strcmp(k,"SSLContext")&&x->kind==PY3_SOBJ_TLS_CONTEXT)||(!strcmp(k,"str")&&so_text_value(x))||(!strcmp(k,"int")&&so_integer(x))||(!strcmp(k,"bool")&&x->kind==PY3_SOBJ_BOOL)||(!strcmp(k,"dict")&&(x->kind==PY3_SOBJ_DICT||x->dict_base))||(!strcmp(k,"Mapping")&&(x->kind==PY3_SOBJ_DICT||x->kind==PY3_SOBJ_MAPPING_PROXY||x->mapping_slots))||(!strcmp(k,"list")&&x->kind==PY3_SOBJ_LIST)||(!strcmp(k,"tuple")&&x->kind==PY3_SOBJ_TUPLE)||(!strcmp(k,"set")&&x->kind==PY3_SOBJ_SET)||(!strcmp(k,"frozenset")&&x->kind==PY3_SOBJ_FROZENSET)||(!strcmp(k,"Path")&&x->kind==PY3_SOBJ_PATH)||(!strcmp(k,"PathLike")&&so_lexical_path(x))||(!strcmp(k,"PurePosixPath")&&so_lexical_path(x))||(!strcmp(k,"bytes")&&x->kind==PY3_SOBJ_BYTES)||(!strcmp(k,"bytearray")&&x->kind==PY3_SOBJ_BYTEARRAY)||(!strcmp(k,"float")&&x->kind==PY3_SOBJ_FLOAT)||(!strcmp(k,"complex")&&x->kind==PY3_SOBJ_COMPLEX)||(!strcmp(k,"Sequence")&&(so_text_value(x)||x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE||so_binary(x)));
}
/* Scoped POSIX path glob: ordinary relative components, no recursive **,
 * escaping, brackets or symlink traversal guarantees beyond pathlib's
 * nonrecursive wildcard traversal. Include dot names as pathlib does. */
static inline SORef so_path_glob_scoped(SOValue *base,SOValue *pattern){
    if(!base||base->kind!=PY3_SOBJ_PATH||base->text[0]!='/'||!so_is_text(pattern)||!*pattern->text||pattern->text[0]=='/'||strstr(pattern->text,"**")||strpbrk(pattern->text,"[]\\")||strpbrk(base->text,"*?[]\\"))return so_err("ValueError","glob outside scoped relative path domain");
    for(const char *q=pattern->text;*q;q++)if((q==pattern->text||q[-1]=='/')&&q[0]=='.'&&(q[1]=='/'||!q[1]||(q[1]=='.'&&(q[2]=='/'||!q[2]))))return so_err("ValueError","dot path component outside scoped glob domain");
    char *p=NULL;if(asprintf(&p,"%s/%s",base->text,pattern->text)<0)return 0;glob_t matches={0};int rc=glob(p,GLOB_NOSORT|GLOB_PERIOD,NULL,&matches);free(p);
    if(rc&&rc!=GLOB_NOMATCH){globfree(&matches);return so_err("OSError","glob failed");}
    SORef r=so_new(PY3_SOBJ_LIST);SOValue *out=so_get(r);if(!out){globfree(&matches);return 0;}
    for(size_t i=0;i<matches.gl_pathc;i++){const char *q=matches.gl_pathv[i];int skip=0;for(const char *a=q;*a;a++)if((a==q||a[-1]=='/')&&a[0]=='.'&&(a[1]=='/'||!a[1]||(a[1]=='.'&&(a[2]=='/'||!a[2])))){skip=1;break;}if(skip)continue;if(!so_ascii_text(q)){globfree(&matches);return so_err("UnicodeError","glob path outside ASCII domain");}SORef v=so_text(PY3_SOBJ_PATH,q);if(!v||!so_add(out,0,v)){globfree(&matches);return so_err("OverflowError","glob exceeds native bound");}}
    globfree(&matches);return r;
}
#define SO_CRYPTO_FN(var,name,result,...) result (*var)(__VA_ARGS__)=(result (*)(__VA_ARGS__))py3_p256_symbol(name)
/* OpenSSL exact modular arithmetic. Positive moduli only; preserve the
 * noninvertible-base ValueError and never truncate to a machine integer. */
static inline SORef so_pow_mod_positive(SOValue *x,SOValue *y,SOValue *z){
    if(!so_integer(x)||!so_integer(y)||!so_integer(z))return so_err("TypeError","pow requires integer operands");
    SO_CRYPTO_FN(dec,"BN_dec2bn",int,void **,const char *);SO_CRYPTO_FN(ctxnew,"BN_CTX_new",void *,void);SO_CRYPTO_FN(ctxfree,"BN_CTX_free",void,void *);SO_CRYPTO_FN(newbn,"BN_new",void *,void);SO_CRYPTO_FN(freebn,"BN_clear_free",void,void *);SO_CRYPTO_FN(exp,"BN_mod_exp",int,void *,const void *,const void *,const void *,void *);SO_CRYPTO_FN(inv,"BN_mod_inverse",void *,void *,const void *,const void *,void *);SO_CRYPTO_FN(outdec,"BN_bn2dec",char *,const void *);SO_CRYPTO_FN(osslfree,"CRYPTO_free",void,void *,const char *,int);
    if(!dec||!ctxnew||!ctxfree||!newbn||!freebn||!exp||!inv||!outdec||!osslfree)return so_err("RuntimeError","modular arithmetic binding unavailable");
    char a[32],b[32],c[32];snprintf(a,sizeof a,"%lld",x->num);snprintf(b,sizeof b,"%lld",y->num);snprintf(c,sizeof c,"%lld",z->num);const char *xs=x->kind==PY3_SOBJ_BIGINT?x->text:a,*ys=y->kind==PY3_SOBJ_BIGINT?y->text:b,*zs=z->kind==PY3_SOBJ_BIGINT?z->text:c;
    if(*zs=='-'||!strcmp(zs,"0"))return so_err("ValueError","modulus must be positive in native domain");if(!strcmp(zs,"1"))return so_num(PY3_SOBJ_INT,0);
    void *A=NULL,*B=NULL,*M=NULL,*R=newbn(),*I=NULL,*ctx=ctxnew();SORef result=0;int neg=*ys=='-';
    if(!R||!ctx||!dec(&A,xs)||!dec(&B,ys+neg)||!dec(&M,zs))goto done;
    if(neg){I=newbn();if(!I)goto done;if(!inv(I,A,M,ctx)){result=so_err("ValueError","base is not invertible for the given modulus");goto done;}}
    if(exp(R,neg?I:A,B,M,ctx)!=1)goto done;char *out=outdec(R);if(out){result=so_exact_int(out);osslfree(out,NULL,0);}
    done:freebn(A);freebn(B);freebn(M);freebn(R);freebn(I);if(ctx)ctxfree(ctx);return result?result:so_err("RuntimeError","native modular arithmetic failed");
}
/* Native service integer arithmetic. The standalone PyInt ABI is unchanged.
 * Small integer arithmetic uses a signed 128-bit intermediate. Wide operands
 * use the same OpenSSL 3 provider already used for modular inversion.
 * BN_div truncates toward zero, so adjust both quotient and remainder to
 * Python floor division (the remainder has the divisor's sign). */
static inline SORef so_native_integer(const char *op,SOValue *x,SOValue *y){
    int neg=!strcmp(op,"neg"),add=!strcmp(op,"add"),sub=!strcmp(op,"sub"),mul=!strcmp(op,"mul"),div=!strcmp(op,"floordiv"),mod=!strcmp(op,"mod");
    if(!so_integer(x)||(!neg&&!so_integer(y)))return 0;
    if(!(neg||add||sub||mul||div||mod)){
        int cmp=0;if(!so_numeric_extrema_order(x,y,&cmp))return 0;
        if(!strcmp(op,"lt"))return so_num(PY3_SOBJ_BOOL,cmp<0);
        if(!strcmp(op,"le"))return so_num(PY3_SOBJ_BOOL,cmp<=0);
        if(!strcmp(op,"gt"))return so_num(PY3_SOBJ_BOOL,cmp>0);
        if(!strcmp(op,"ge"))return so_num(PY3_SOBJ_BOOL,cmp>=0);
        if(!strcmp(op,"max"))return cmp>=0?x->identity:y->identity;
        if(!strcmp(op,"min"))return cmp<=0?x->identity:y->identity;
        return 0;
    }
    if((div||mod)&&y->kind!=PY3_SOBJ_BIGINT&&!y->num)return so_err("ZeroDivisionError","integer division or modulo by zero");
    if(x->kind!=PY3_SOBJ_BIGINT&&(neg||y->kind!=PY3_SOBJ_BIGINT)){
        __int128 a=x->num,b=neg?0:y->num,r;
        if(neg)r=-a;else if(add)r=a+b;else if(sub)r=a-b;else if(mul)r=a*b;
        else{__int128 q=a/b,m=a%b;if(m&&((m<0)!=(b<0))){q--;m+=b;}r=div?q:m;}
        if(r>=LLONG_MIN&&r<=LLONG_MAX)return so_num(PY3_SOBJ_INT,(long long)r);
    }
    SO_CRYPTO_FN(dec,"BN_dec2bn",int,void **,const char *);
    SO_CRYPTO_FN(newbn,"BN_new",void *,void);
    SO_CRYPTO_FN(freebn,"BN_clear_free",void,void *);
    SO_CRYPTO_FN(ctxnew,"BN_CTX_new",void *,void);
    SO_CRYPTO_FN(ctxfree,"BN_CTX_free",void,void *);
    SO_CRYPTO_FN(badd,"BN_add",int,void *,const void *,const void *);
    SO_CRYPTO_FN(bsub,"BN_sub",int,void *,const void *,const void *);
    SO_CRYPTO_FN(bmul,"BN_mul",int,void *,const void *,const void *,void *);
    SO_CRYPTO_FN(bdiv,"BN_div",int,void *,void *,const void *,const void *,void *);
    SO_CRYPTO_FN(bits,"BN_num_bits",int,const void *);
    SO_CRYPTO_FN(setword,"BN_set_word",int,void *,unsigned long);
    SO_CRYPTO_FN(outdec,"BN_bn2dec",char *,const void *);
    SO_CRYPTO_FN(osslfree,"CRYPTO_free",void,void *,const char *,int);
    if(!dec||!newbn||!freebn||!ctxnew||!ctxfree||!badd||!bsub||!bmul||!bdiv||!bits||!setword||!outdec||!osslfree)
        return so_err("RuntimeError","native integer arithmetic binding unavailable");
    char a[32],b[32];const char *as=so_order_integer_text(x,a),*bs=neg?"0":so_order_integer_text(y,b);
    void *A=NULL,*B=NULL,*R=newbn(),*M=NULL,*one=NULL,*ctx=NULL;SORef result=0;
    if(!R||!dec(&A,as)||!dec(&B,bs))goto done;
    int ok=0;
    if(neg)ok=bsub(R,B,A);else if(add)ok=badd(R,A,B);else if(sub)ok=bsub(R,A,B);
    else if(mul){ctx=ctxnew();if(ctx)ok=bmul(R,A,B,ctx);}
    else{
        ctx=ctxnew();M=newbn();if(!ctx||!M)goto done;
        if(!bits(B)){result=so_err("ZeroDivisionError","integer division or modulo by zero");goto done;}
        ok=bdiv(R,M,A,B,ctx);
        if(ok&&bits(M)&&((*as=='-')!=(*bs=='-'))){
            one=newbn();ok=one&&setword(one,1)&&bsub(R,R,one)&&badd(M,M,B);
        }
    }
    if(ok){char *out=outdec(mod?M:R);if(out){
        size_t digits=strlen(out+(*out=='-'));
        result=digits>SO_MAX_INT_DIGITS?so_err("OverflowError","integer exceeds native domain"):so_exact_int(out);
        osslfree(out,NULL,0);
    }}
    done:freebn(A);freebn(B);freebn(R);freebn(M);freebn(one);if(ctx)ctxfree(ctx);
    return result;
}
#include "service_eth_legacy.h"
#include "service_common.h"
#include "service_os.h"
/* Service signals are deferred to the main logical listener task. The OS
 * handler never allocates, locks, accesses the arena or executes callbacks.
 * Lock-free atomics avoid lost updates across native OS threads. */
_Static_assert(ATOMIC_INT_LOCK_FREE == 2,"signal flags must be lock-free");
static _Atomic unsigned so_signal_pending=0;
static SORef so_signal_root=0;
static inline unsigned so_signal_bit(int signum){return signum==SIGINT?1u:signum==SIGTERM?2u:0u;}
static inline const char *so_signal_key(int signum){return signum==SIGINT?"__so_signal_int":"__so_signal_term";}
static void so_signal_handler(int signum){
    atomic_fetch_or_explicit(&so_signal_pending,so_signal_bit(signum),memory_order_relaxed);
}
static inline SORef so_signal_register(SOValue *frame,SOValue *number,SORef cb){
    SOValue *root=so_global_frame(frame),*callback=so_get(cb);
    if(!root||so_module_context(frame)!=root->identity)return so_err("ValueError","signal only works in main task");
    if(!number||number->kind!=PY3_SOBJ_INT||(number->num!=SIGINT&&number->num!=SIGTERM))return so_err("ValueError","unsupported service signal");
    if(!callback||callback->kind!=PY3_SOBJ_CALLBACK)return so_err("TypeError","signal handler must be a source callback");
    if(so_signal_root&&so_signal_root!=root->identity)return so_err("RuntimeError","signal registration already owned by another root");
    int signum=(int)number->num;struct sigaction action={0},previous;
    action.sa_handler=so_signal_handler;sigemptyset(&action.sa_mask);action.sa_flags=SA_RESTART;
    if(sigaction(signum,&action,&previous))return so_os_error(errno,"signal registration failed");
    if(!so_put_name(root,so_signal_key(signum),cb)){sigaction(signum,&previous,NULL);return 0;}
    so_signal_root=root->identity;return so_new(PY3_SOBJ_NONE);
}
static inline SORef so_signal_take(SOValue *frame,SOValue *number){
    SOValue *root=so_global_frame(frame);
    if(!number||number->kind!=PY3_SOBJ_INT||(number->num!=SIGINT&&number->num!=SIGTERM))return so_err("ValueError","unsupported service signal");
    if(!root||root->identity!=so_signal_root||so_module_context(frame)!=root->identity)return so_new(PY3_SOBJ_NONE);
    int signum=(int)number->num;SORef cb=so_named(root,so_signal_key(signum));unsigned bit=so_signal_bit(signum);
    if(cb&&(atomic_fetch_and_explicit(&so_signal_pending,~bit,memory_order_relaxed)&bit))return cb;
    return so_new(PY3_SOBJ_NONE);
}

#include "service_process.h"
#include "service_crypto_extra.h"
static inline SORef so_primitive(const char *cmd,SORef *args,size_t n){
    SORef a=n?args[0]:0,b=n>1?args[1]:0,c=n>2?args[2]:0;SOValue *x=so_get(a),*y=so_get(b),*z=so_get(c);
    int cx_handled=0;SORef cx=so_cx_dispatch(cmd,args,n,&cx_handled);if(cx_handled)return cx;
    int dt_handled=0;SORef dt=so_dt_dispatch(cmd,args,n,&dt_handled);if(dt_handled)return dt;
    #define CMD(s) (!strcmp(cmd,s))
    #define PREFIX(s) (!strncmp(cmd,s,sizeof(s)-1))
    #define BOOL(v) so_num(PY3_SOBJ_BOOL,(v)!=0)
    if(PREFIX("native_int:")){
        const char *op=cmd+11;
        int unary=!strcmp(op,"neg");
        if(!(unary||!strcmp(op,"add")||!strcmp(op,"sub")||!strcmp(op,"mul")||!strcmp(op,"floordiv")||!strcmp(op,"mod")||!strcmp(op,"lt")||!strcmp(op,"le")||!strcmp(op,"gt")||!strcmp(op,"ge")||!strcmp(op,"max")||!strcmp(op,"min"))||n!=(unary?1:2))return 0;
        if(so_integer(x)&&(unary||so_integer(y)))return so_native_integer(op,x,y);
        return so_primitive(op,args,n);
    }
    if(n&&x&&x->dict_base){
        SORef base=x->dict_base;
        if(n==1&&(CMD("len")||CMD("iter")||CMD("list_from")||CMD("tuple_from")||CMD("set_from")||CMD("truth")||CMD("not"))){
            SORef seq=so_named(x,so_mapping_backing_name(x));SOValue *v=so_get(seq);
            if(!v)return so_err("AttributeError","dict subclass iteration slot not initialized");
            if(v->kind!=PY3_SOBJ_TUPLE&&v->kind!=PY3_SOBJ_LIST)return so_err("TypeError","dict subclass iteration slot requires a sequence");
            if(CMD("tuple_from")&&v->kind==PY3_SOBJ_TUPLE){SORef r=so_new(PY3_SOBJ_TUPLE);if(!r)return 0;for(size_t i=0;i<v->count;i++)if(!so_add(so_get(r),0,v->items[i].v))return 0;return r;}
            return so_primitive(cmd,&seq,1);
        }
        if(CMD("dict_base_init")&&(n==1||n==2)){
            if(n==1)return so_new(PY3_SOBJ_NONE);
            SORef forwarded[]={base,b};return so_primitive("dict_update",forwarded,2);
        }
        if((n==1&&(CMD("keys")||CMD("values")||CMD("items")||CMD("dictcopy")||CMD("repr")||CMD("str")))||(n==2&&(CMD("index")||CMD("itemdel")||CMD("dict_update")))||((n==2||n==3)&&(CMD("get")||CMD("dict_pop")))||(n==3&&(CMD("itemset")||CMD("dict_setdefault")))){
            SORef forwarded[3]={base,b,c};return so_primitive(cmd,forwarded,n);
        }
    }
    if(n&&x&&x->mapping_slots){
        SORef backing=so_mapping_storage(x);
        if((n==1&&(CMD("len")||CMD("truth")||CMD("not")||CMD("iter")||CMD("keys")||CMD("values")||CMD("items")||CMD("dictcopy")||CMD("list_from")||CMD("tuple_from")||CMD("set_from")))||(n==2&&CMD("index"))||((n==2||n==3)&&CMD("get"))){
            if(!backing)return so_err("AttributeError","uninitialized Mapping backing");
            SORef forwarded[3]={backing,b,c};return so_primitive(cmd,forwarded,n);
        }
        if(CMD("itemset")||CMD("itemdel"))return so_err("TypeError","Mapping does not support item mutation");
        if(CMD("dict_setdefault")||CMD("dict_pop")||CMD("dict_update")||CMD("merge"))return so_err("AttributeError","Mapping has no mutating method");
    }
    if(n==2&&y&&y->mapping_slots&&CMD("in")){
        SORef backing=so_mapping_storage(y);if(!backing)return so_err("AttributeError","uninitialized Mapping backing");
        SORef forwarded[]={a,backing};return so_primitive(cmd,forwarded,2);
    }
    if(n==2&&(CMD("eq")||CMD("ne"))&&(x->mapping_slots||y->mapping_slots)){
        int equal=so_record_equal(a,b,0);return equal<0?so_err("TypeError","Mapping equality outside admitted value domain"):BOOL(equal==CMD("eq"));
    }
    if(CMD("mappingproxy_new")&&n==1){
        if(x->kind==PY3_SOBJ_MAPPING_PROXY)a=(SORef)x->num;
        else if(x->kind!=PY3_SOBJ_DICT)return so_err("TypeError","mappingproxy requires an admitted native mapping");
        return so_num(PY3_SOBJ_MAPPING_PROXY,a);
    }
    if(n==2&&y->kind==PY3_SOBJ_MAPPING_PROXY&&CMD("in")){
        SORef forwarded[]={a,(SORef)y->num};return so_primitive(cmd,forwarded,2);
    }
    if(n==2&&(CMD("eq")||CMD("ne"))&&(x->kind==PY3_SOBJ_MAPPING_PROXY||y->kind==PY3_SOBJ_MAPPING_PROXY)){
        SORef forwarded[]={x->kind==PY3_SOBJ_MAPPING_PROXY?(SORef)x->num:a,y->kind==PY3_SOBJ_MAPPING_PROXY?(SORef)y->num:b};return so_primitive(cmd,forwarded,2);
    }
    if(n&&x->kind==PY3_SOBJ_MAPPING_PROXY){
        if((n==1&&(CMD("len")||CMD("truth")||CMD("not")||CMD("iter")||CMD("keys")||CMD("values")||CMD("items")||CMD("dictcopy")||CMD("list_from")||CMD("tuple_from")||CMD("set_from")))||(n==2&&CMD("index"))||((n==2||n==3)&&CMD("get"))){
            SORef forwarded[3]={(SORef)x->num,b,c};return so_primitive(cmd,forwarded,n);
        }
        if(CMD("itemset")||CMD("itemdel"))return so_err("TypeError","mappingproxy does not support item mutation");
        if(CMD("dict_setdefault")||CMD("dict_pop")||CMD("dict_update")||CMD("merge"))return so_err("AttributeError","mappingproxy has no mutating method");
    }
    if(CMD("weakvalue_new")&&!n)return so_new(PY3_SOBJ_WEAK_VALUES);
    if(CMD("weakref_new")&&n==1){if(!so_weakable(x))return so_err("TypeError","object does not support native weak references");return so_num(PY3_SOBJ_WEAKREF,a);}
    if(CMD("weakref_is")&&n==1)return BOOL(x&&x->kind==PY3_SOBJ_WEAKREF);
    if(CMD("weakref_deref")&&n==1){if(!x||x->kind!=PY3_SOBJ_WEAKREF)return so_err("TypeError","expected weak reference");return so_get((SORef)x->num)?(SORef)x->num:so_new(PY3_SOBJ_NONE);}
    if(x&&x->kind==PY3_SOBJ_WEAK_VALUES){
        if(CMD("len")&&n==1)return so_num(PY3_SOBJ_INT,(long long)x->count);
        if((CMD("get")&&(n==2||n==3))||(CMD("index")&&n==2)||
           (CMD("itemset")&&n==3)||(CMD("dict_setdefault")&&n==3)||
           (CMD("dict_pop")&&(n==2||n==3))||(CMD("itemdel")&&n==2)){
            if(!so_hashable(y,0))return so_err("TypeError","unhashable key");
            SORef old=so_lookup(x,b);
            if(CMD("get"))return old?old:n==3?c:so_new(PY3_SOBJ_NONE);
            if(CMD("index"))return old?old:so_err("KeyError","missing key");
            if(CMD("dict_setdefault")&&old)return old;
            if(CMD("itemset")||CMD("dict_setdefault")){
                if(!so_weakable(z))return so_err("TypeError","object does not support native weak references");
                return so_set(x,b,c)?(CMD("dict_setdefault")?c:so_new(PY3_SOBJ_NONE)):0;
            }
            if(!old)return CMD("dict_pop")&&n==3?c:so_err("KeyError","missing key");
            for(size_t i=0;i<x->count;i++)if(so_eq(x->items[i].k,b)){
                memmove(x->items+i,x->items+i+1,(x->count-i-1)*sizeof(SOPair));x->count--;x->version++;break;
            }
            return CMD("itemdel")?so_new(PY3_SOBJ_NONE):old;
        }
        /* No borrowed iterators/views: they require a separate lifetime
         * contract. Reject rather than silently converting to strong maps. */
        if(CMD("iter")||CMD("keys")||CMD("values")||CMD("items")||CMD("dictcopy")||CMD("dict_update"))return so_err("TypeError","weak mapping operation not reviewed");
    }
    if(CMD("in")&&n==2&&y&&y->kind==PY3_SOBJ_WEAK_VALUES){if(!so_hashable(x,0))return so_err("TypeError","unhashable key");return BOOL(so_lookup(y,a)!=0);}
    if(CMD("itemdel")&&n==2&&x&&x->kind==PY3_SOBJ_LIST){
        if(!so_integer(y))return so_err("TypeError","list index must be integer");
        if(y->kind==PY3_SOBJ_BIGINT)return so_err("IndexError","list deletion index out of range");
        long long i=y->num;if(i<0)i+=(long long)x->count;
        if(i<0||(size_t)i>=x->count)return so_err("IndexError","list deletion index out of range");
        memmove(x->items+i,x->items+i+1,(x->count-(size_t)i-1)*sizeof(SOPair));x->count--;x->version++;return so_new(PY3_SOBJ_NONE);
    }
    if(CMD("list_slice_delete")&&n==4){
        SOValue *step=so_get(args[3]);
        if(x->kind!=PY3_SOBJ_LIST)return so_err("TypeError","slice deletion requires list");
        SOValue *bounds[]={y,z,step};long long values[3]={0,0,1};
        for(size_t j=0;j<3;j++){
            SOValue *v=bounds[j];if(!v)return 0;if(v->kind==PY3_SOBJ_NONE)continue;
            if(!so_integer(v))return so_err("TypeError","slice indices must be integers or None");
            values[j]=v->kind==PY3_SOBJ_BIGINT?(v->text[0]=='-'?LLONG_MIN:LLONG_MAX):v->num;
        }
        long long size=(long long)x->count,k=values[2];if(!k)return so_err("ValueError","slice step cannot be zero");
        long long lo=y->kind==PY3_SOBJ_NONE?(k>0?0:size-1):values[0],hi=z->kind==PY3_SOBJ_NONE?(k>0?size:-1):values[1];
        if(y->kind!=PY3_SOBJ_NONE&&lo<0)lo+=size;if(z->kind!=PY3_SOBJ_NONE&&hi<0)hi+=size;
        long long floor=k>0?0:-1,ceil=k>0?size:size-1;
        if(lo<floor)lo=floor;if(lo>ceil)lo=ceil;if(hi<floor)hi=floor;if(hi>ceil)hi=ceil;
        if((k>0&&lo>=hi)||(k<0&&lo<=hi))return so_new(PY3_SOBJ_NONE);
        /* Compact once, preserving survivor order and all object identities. */
        size_t w=0;for(long long i=0;i<size;i++){
            int remove=k>0?(i>=lo&&i<hi&&(i-lo)%k==0):(i<=lo&&i>hi&&(lo-i)%k==0);
            if(!remove)x->items[w++]=x->items[i];
        }
        x->count=w;x->version++;return so_new(PY3_SOBJ_NONE);
    }
    if(CMD("itemdel")&&n==2&&x&&x->kind==PY3_SOBJ_DICT){
        if(!so_hashable(y,0))return so_err("TypeError","unhashable key");
        for(size_t i=0;i<x->count;i++)if(so_eq(x->items[i].k,b)){
            memmove(x->items+i,x->items+i+1,(x->count-i-1)*sizeof(SOPair));x->count--;x->version++;return so_new(PY3_SOBJ_NONE);
        }
        return so_err("KeyError","missing key");
    }
    if(CMD("eth_account_from_key")&&n==1)return so_eth_account_address(x);
    if(CMD("eth_account_sign_legacy")&&n==2)return so_eth_sign_legacy(x,y);
    if(CMD("int_from_bytes")&&n==3)return so_from_bytes(x,y,z);
    if(CMD("int_to_bytes")&&n==4)return so_to_bytes(x,y,z,so_get(args[3]));
    if(CMD("bytes_construct")&&n<=1)return so_bytes_construct(x);
    if(CMD("bytearray_construct")&&n<=1)return so_bytearray_new(x);
    if(CMD("append")&&n==2&&x->kind==PY3_SOBJ_BYTEARRAY)return so_bytearray_append(x,y);
    if(CMD("list_extend")&&n==2&&x->kind==PY3_SOBJ_BYTEARRAY)return so_bytearray_extend(x,y);
    if(CMD("bytearray_slice_set")&&n==4)return so_bytearray_slice_set(x,y,z,so_get(args[3]));
    if(CMD("itemset")&&n==3&&x->kind==PY3_SOBJ_BYTEARRAY){if(!so_is_number(y)||!so_integer(z))return so_err("TypeError","bytearray index and value must be integers");long long i=y->num;if(i<0)i+=x->num;if(i<0||i>=x->num)return so_err("IndexError","bytearray index out of range");if(z->kind==PY3_SOBJ_BIGINT||z->num<0||z->num>255)return so_err("ValueError","byte must be in range(0, 256)");x->text[i]=(char)z->num;return so_new(PY3_SOBJ_NONE);}
    if(CMD("isascii")&&n==1&&(so_is_text(x)||so_binary(x))){size_t k=so_binary(x)?(size_t)x->num:strlen(x->text);for(size_t i=0;i<k;i++)if((unsigned char)x->text[i]>127)return BOOL(0);return BOOL(1);}
    if(PREFIX("os_const:")&&!n)return so_os_constant(cmd+9);
    if(CMD("os_mkdir_mode")&&n==4&&x->kind==PY3_SOBJ_PATH&&y->kind==PY3_SOBJ_BOOL&&z->kind==PY3_SOBJ_BOOL){SOValue *mode=so_get(args[3]);if(mode->kind!=PY3_SOBJ_INT||mode->num<0||mode->num>07777)return so_err("ValueError","mkdir mode outside reviewed domain");return so_mkdir(x->text,(int)y->num,(int)z->num,(mode_t)mode->num);}
    if(CMD("tempfile_gettempdir")&&n==0)return so_tempfile_gettempdir();
    if(CMD("os_mkstemp")&&n==3)return so_os_mkstemp(x,y,z);
    if(CMD("os_open")&&n==3)return so_os_open(x,y,z);
    if(CMD("os_fdopen")&&n==3)return so_os_fdopen(x,y,z);
    if((CMD("os_close")||CMD("os_fsync"))&&n==1)return so_os_descriptor(cmd,x,NULL);
    if(CMD("os_fchmod")&&n==2)return so_os_descriptor(cmd,x,y);
    if(CMD("file_fileno")&&n==1){if(x->kind!=PY3_SOBJ_FILE)return so_err("TypeError","expected file");return x->file?so_num(PY3_SOBJ_INT,fileno(x->file)):so_err("ValueError","I/O operation on closed file.");}
    if((CMD("os_stat")||CMD("os_lstat")||CMD("os_is_symlink")||CMD("os_is_dir")||CMD("os_lexists")||CMD("os_exists")||CMD("os_getsize"))&&n==1)return so_os_stat(cmd,x);
    if((CMD("stat_S_ISDIR")||CMD("stat_S_ISREG")||CMD("stat_S_ISLNK"))&&n==1)return so_os_mode_test(cmd,x);
    if(CMD("shutil_rmtree")&&n==2)return so_os_rmtree(x,y);
    if(CMD("os_mkdir_one")&&n==1&&so_pathlike(x)){if(mkdir(x->text,0777))return so_file_error(errno,"mkdir failed");return so_new(PY3_SOBJ_NONE);}
    if(CMD("os_link")&&n==2&&so_pathlike(x)&&so_pathlike(y)){if(link(x->text,y->text))return so_file_error(errno,"link failed");return so_new(PY3_SOBJ_NONE);}
    if(CMD("os_unlink")&&n==1&&so_pathlike(x)){if(unlink(x->text))return so_file_error(errno,"unlink failed");return so_new(PY3_SOBJ_NONE);}
    if(CMD("os_pid_exists")&&n==1)return so_os_pid_exists(x);
    if(CMD("os_process_identity")&&n==1)return so_os_process_identity(x);
    if((CMD("os_process_create_time")||CMD("os_process_is_running")||CMD("os_process_cmdline")||CMD("os_process_status")||CMD("os_process_ppid"))&&n==1)return so_os_process_observe(cmd,x);
    if(CMD("os_getpid")&&!n)return so_num(PY3_SOBJ_INT,getpid());
    if(CMD("os_geteuid")&&!n)return so_num(PY3_SOBJ_INT,(long long)geteuid());
    if(CMD("stat_S_IMODE")&&n==1){if(!so_integer(x))return so_err("TypeError","expected integer mode");if(x->kind==PY3_SOBJ_BIGINT||x->num<0||(unsigned long long)x->num>UINT_MAX)return so_err("OverflowError","mode outside native unsigned range");return so_num(PY3_SOBJ_INT,(long long)(x->num&07777));}
    if(CMD("os_chmod")&&n==2&&so_pathlike(x)&&so_is_number(y)&&y->num>=0&&y->num<=0777777){if(chmod(x->text,(mode_t)y->num))return so_file_error(errno,"chmod failed");return so_new(PY3_SOBJ_NONE);}
    if((CMD("eth_keccak_bytes")||CMD("eth_keccak_text"))&&n==1){
        int binary=CMD("eth_keccak_bytes");if(binary?!so_binary(x):x->kind!=PY3_SOBJ_STR)return so_err("TypeError","invalid Keccak input");
        unsigned char out[32];so_keccak256((unsigned char*)x->text,binary?(size_t)x->num:strlen(x->text),out);return so_bytes_new(out,32);}
    if(CMD("eth_checksum")&&n==1){
        if(x->kind!=PY3_SOBJ_STR)return so_err("TypeError","checksum requires text address");
        const char *p=x->text;if(!strncmp(p,"0x",2)||!strncmp(p,"0X",2))p+=2;if(strlen(p)!=40)return so_err("ValueError","invalid Ethereum address length");
        char out[43]="0x";unsigned char hash[32];static const char digits[]="0123456789abcdef";
        for(size_t i=0;i<40;i++){int k=so_hex((unsigned char)p[i]);if(k<0)return so_err("ValueError","invalid Ethereum address digit");out[i+2]=digits[k];}out[42]=0;
        so_keccak256((unsigned char*)out+2,40,hash);for(size_t i=0;i<40;i++){unsigned h=i%2?hash[i/2]&15:hash[i/2]>>4;if(h>=8&&out[i+2]>='a')out[i+2]-=32;}
        return so_text(PY3_SOBJ_STR,out);}
    if(CMD("sha256_state_new")&&n==1)return so_sha256_state_new(x);
    if(CMD("sha256_state_update")&&n==2)return so_sha256_state_method(cmd,x,y);
    if((CMD("sha256_state_digest")||CMD("sha256_state_hexdigest"))&&n==1)return so_sha256_state_method(cmd,x,NULL);
    if((CMD("gzip_compress")||CMD("gzip_decompress"))&&so_binary(x)){
        static void *zlib_lib;static int zlib_tried;
        if(!zlib_tried){zlib_tried=1;zlib_lib=dlopen("libz.so.1",RTLD_NOW|RTLD_LOCAL);}
        if(!zlib_lib)return so_err("RuntimeError","zlib binding unavailable");
        typedef struct{const unsigned char *next_in;unsigned avail_in;size_t total_in;unsigned char *next_out;unsigned avail_out;size_t total_out;char *msg;void *state;void *zalloc,*zfree,*opaque;int data_type;size_t adler;size_t reserved;}so_zstream;
        int (*dinit2)(so_zstream*,int,int,int,int,int,const char*,int)=(int(*)(so_zstream*,int,int,int,int,int,const char*,int))dlsym(zlib_lib,"deflateInit2_");int (*iinit2)(so_zstream*,int,const char*,int)=(int(*)(so_zstream*,int,const char*,int))dlsym(zlib_lib,"inflateInit2_");
        int (*run)(so_zstream*,int)=(int(*)(so_zstream*,int))dlsym(zlib_lib,CMD("gzip_compress")?"deflate":"inflate");
        int (*end)(so_zstream*)=(int(*)(so_zstream*))dlsym(zlib_lib,CMD("gzip_compress")?"deflateEnd":"inflateEnd");
        const char *(*zver)(void)=(const char*(*)(void))dlsym(zlib_lib,"zlibVersion");
        if(!dinit2||!iinit2||!run||!end||!zver)return so_err("RuntimeError","zlib binding unavailable");
        so_zstream zs;memset(&zs,0,sizeof zs);zs.next_in=(unsigned char*)x->text;zs.avail_in=(unsigned)x->num;
        int level=CMD("gzip_compress")&&n==2&&so_is_number(y)?(int)y->num:6;if(level<0)level=0;if(level>9)level=9;
        int rc=CMD("gzip_compress")?dinit2(&zs,level,8,31,8,0,zver(),(int)sizeof zs):iinit2(&zs,31,zver(),(int)sizeof zs);
        if(rc)return so_err("RuntimeError","zlib init failed");
        size_t cap=x->num*2+65536,len=0;unsigned char *buf=malloc(cap);if(!buf){end(&zs);return 0;}
        for(;;){if(len==cap){cap*=2;unsigned char *nb=realloc(buf,cap);if(!nb){free(buf);end(&zs);return 0;}buf=nb;}
            zs.next_out=buf+len;zs.avail_out=(unsigned)(cap-len);rc=run(&zs,CMD("gzip_compress")?4:0);len=cap-zs.avail_out;
            if(rc==1)break;if(rc!=0){free(buf);end(&zs);return so_err("OSError","gzip stream error");}}
        end(&zs);SORef r=so_bytes_new(buf,len);free(buf);return r;}
    if(CMD("crypto:sha256_bytes")&&n==1&&so_binary(x)){SO_CRYPTO_FN(sha,"SHA256",unsigned char *,const unsigned char *,size_t,unsigned char *);unsigned char out[32];return sha&&sha((unsigned char*)x->text,(size_t)x->num,out)?so_bytes_new(out,32):so_err("RuntimeError","SHA256 binding unavailable");}
    if(CMD("crypto:sha1_bytes")&&n==1&&so_binary(x)){SO_CRYPTO_FN(sha,"SHA1",unsigned char *,const unsigned char *,size_t,unsigned char *);unsigned char out[20];return sha&&sha((unsigned char*)x->text,(size_t)x->num,out)?so_bytes_new(out,20):so_err("RuntimeError","SHA1 binding unavailable");}
    if(CMD("secret_compare_digest")&&n==2){int t=so_is_text(x)&&so_is_text(y),b=so_binary(x)&&so_binary(y);if(!t&&!b)return so_err("TypeError","compare_digest requires matching text or binary values");size_t a=t?strlen(x->text):(size_t)x->num,m=t?strlen(y->text):(size_t)y->num;if(t&&(!so_ascii_text(x->text)||!so_ascii_text(y->text)))return so_err("TypeError","non-ASCII text not supported");if(a!=m)return BOOL(0);SO_CRYPTO_FN(cmp,"CRYPTO_memcmp",int,const void *,const void *,size_t);return cmp?BOOL(cmp(x->text,y->text,a)==0):so_err("RuntimeError","constant-time binding unavailable");}
    if(CMD("secret_randbelow")&&n==1)return so_secure_randbelow(x);
    if(CMD("secret_choice")&&n==1)return so_secure_choice(x);
    if(CMD("os_urandom")&&n==1){
        if(!so_integer(x))return so_err("TypeError","urandom requires integer length");
        if(x->kind==PY3_SOBJ_BIGINT||x->num>SO_MAX_TEXT)return so_err("OverflowError","urandom exceeds native bound");
        if(x->num<0)return so_err("ValueError","negative urandom length");
        size_t k=(size_t)x->num;unsigned char *p=malloc(k?k:1);if(!p)return 0;
        SORef r=so_entropy(p,k)?so_bytes_new(p,k):so_err("OSError","OS entropy unavailable");free(p);return r;
    }
    if(CMD("deepcopy_builtin")&&n==1)return so_deepcopy_builtin(a);
    if(CMD("secret_token_hex")&&n==1&&so_is_number(x)&&x->num>=0&&x->num<=4096){SO_CRYPTO_FN(random,"RAND_bytes",int,unsigned char *,int);unsigned char buf[4096];char out[8193];static const char h[]="0123456789abcdef";size_t k=(size_t)x->num;if(k&&(!random||random(buf,(int)k)!=1))return so_err("RuntimeError","secure random source unavailable");for(size_t i=0;i<k;i++){out[i*2]=h[buf[i]>>4];out[i*2+1]=h[buf[i]&15];}out[2*k]=0;return so_text(PY3_SOBJ_STR,out);}
    if(CMD("path_rmdir")&&n==1&&x->kind==PY3_SOBJ_PATH){if(rmdir(x->text))return so_file_error(errno,"rmdir failed");return so_new(PY3_SOBJ_NONE);}
    if((CMD("path_iterdir")||CMD("path_rglob_all"))&&n==1){SORef snapshot=so_path_scan(x,CMD("path_rglob_all"));SOValue *v=so_get(snapshot);return v&&v->kind==PY3_SOBJ_LIST?so_primitive("iter",&snapshot,1):snapshot;}
    if(CMD("path_glob_scoped")&&n==2)return so_path_glob_scoped(x,y);
    if(CMD("path_stat_mode")&&n==1&&x->kind==PY3_SOBJ_PATH){struct stat st;if(stat(x->text,&st))return so_file_error(errno,"Path.stat failed");return so_num(PY3_SOBJ_INT,(long long)st.st_mode);}
    if(CMD("pow_mod_positive")&&n==3)return so_pow_mod_positive(x,y,z);
    if(CMD("add")&&n==2&&x->kind==PY3_SOBJ_BYTES&&y->kind==PY3_SOBJ_BYTES){size_t n=(size_t)x->num,m=(size_t)y->num;if(n+m>SO_MAX_TEXT)return so_err("OverflowError","binary concatenation exceeds native domain");char *buf=malloc(n+m+1);if(!buf)return 0;memcpy(buf,x->text,n);memcpy(buf+n,y->text,m);SORef r=so_bytes_new(buf,n+m);free(buf);return r;}
    if(CMD("path_absolute")&&n==1){
        if(x->kind!=PY3_SOBJ_PATH)return so_err("TypeError","absolute requires Path");
        if(x->text[0]=='/')return a;
        char *cwd=NULL,*joined=NULL;size_t k=0,len=0;
        if(!py3_path_cwd(&cwd,&k))return so_err("OSError","working directory unavailable");
        int ok=py3_path_join(cwd,k,x->text,strlen(x->text),&joined,&len);free(cwd);
        if(!ok)return so_err("ValueError","path outside native domain");
        SORef r=so_text(PY3_SOBJ_PATH,joined);free(joined);return r;
    }
    if(CMD("path_resolve")&&n==2)return so_path_resolve(x,y);
    if(CMD("path_relative_to")&&n==2)return so_path_relative_to(x,y);
    if(CMD("path_with_suffix")&&n==2){
        if(!so_lexical_path(x)||!so_is_text(y))return so_err("TypeError","with_suffix requires native Path and ASCII suffix");
        const char *suffix=y->text,*path=x->text,*name=strrchr(path,'/');name=name?name+1:path;
        if(!*name||!strcmp(name,"."))return so_err("ValueError","path has an empty name");
        if(*suffix&&(*suffix!='.'||!suffix[1]||strchr(suffix,'/')))return so_err("ValueError","invalid suffix");
        const char *dot=strrchr(name,'.');size_t k=strlen(path),m=strlen(suffix);if(dot&&dot!=name&&dot[1])k=(size_t)(dot-path);
        if(!m&&k-(size_t)(name-path)==1&&*name=='.')return so_err("ValueError","invalid path name");
        if(k+m>SO_MAX_TEXT)return so_err("OverflowError","path too long");char *buf=malloc(k+m+1);if(!buf)return 0;memcpy(buf,path,k);memcpy(buf+k,suffix,m+1);SORef r=so_text(x->kind,buf);free(buf);return r;
    }
    if(CMD("windows_path_is_absolute")&&n==1){
        if(!so_text_value(x))return so_err("TypeError","PureWindowsPath requires text in this domain");
        const unsigned char *p=(const unsigned char*)x->text;size_t len=so_text_size(x);
        #define WSEP(c) ((c)=='/'||(c)=='\\')
        if(len>=2&&WSEP(p[0])&&WSEP(p[1])){
            /* Standard UNC paths; ambiguous or device namespace paths are
             * not silently mapped onto a host-dependent pathlib version. */
            size_t i=2;while(i<len&&!WSEP(p[i]))i++;
            if(i==2||i==len||i+1==len||WSEP(p[i+1])||(i==3&&(p[2]=='?'||p[2]=='.')))return so_err("ValueError","Windows path outside reviewed UNC domain");
            return BOOL(1);
        }
        if(len>=2&&p[1]==':'&&!((p[0]>='A'&&p[0]<='Z')||(p[0]>='a'&&p[0]<='z')))return so_err("ValueError","Windows drive outside reviewed domain");
        int absolute=len>=3&&p[1]==':'&&WSEP(p[2]);
        #undef WSEP
        return BOOL(absolute);
    }
    if(CMD("is_absolute")&&n==1&&so_lexical_path(x))return BOOL(x->text[0]=='/');
    if(CMD("exists")&&n==1&&x->kind==PY3_SOBJ_PATH){struct stat st;if(!stat(x->text,&st))return BOOL(1);if(errno==ENOENT||errno==ENOTDIR||errno==ELOOP||errno==EBADF)return BOOL(0);return so_file_error(errno,"Path.exists failed");}
    if(CMD("path_expanduser")&&n==1)return so_path_expanduser(x);
    if(CMD("status_enum_value")&&n==2){
        if(y->kind!=PY3_SOBJ_TUPLE)return so_err("TypeError","HTTP status table required");
        for(size_t i=0;i<y->count;i++)if(so_eq(a,y->items[i].v))return y->items[i].v;
        return so_err("ValueError","invalid HTTP status value");
    }
    if(CMD("regex_compile")&&n==1)return so_regex_compile(x);
    if((CMD("regex_redact_assignment")||CMD("regex_redact_bearer"))&&n==1)return so_regex_redact(x,CMD("regex_redact_bearer"));
    if(CMD("regex_sub_compiled")&&n==3)return so_regex_sub_literal(x,y,z);
    if(CMD("regex_optional_fullmatch")&&n==2){
        if(x->kind!=PY3_SOBJ_LIST||x->count!=2||!so_text_value(y))return so_err("TypeError","optional fullmatch requires two patterns and text");
        /* Positive ASCII arms cannot consume non-ASCII or embedded NUL. */
        for(size_t i=0;i<so_text_size(y);i++)if(!(unsigned char)y->text[i]||(unsigned char)y->text[i]>127)return so_new(PY3_SOBJ_NONE);
        for(size_t i=0;i<x->count;i++){SOValue *pat=so_get(x->items[i].v);SORef ref=so_regex_match(pat,y,1);SOValue *v=so_get(ref);if(!v||v->kind!=PY3_SOBJ_NONE)return ref;}
        return so_new(PY3_SOBJ_NONE);
    }
    if((CMD("regex_sub_space_run")||CMD("regex_sub_non_upper_alnum"))&&n==2){
        if(!so_text_value(x)||!so_text_value(y))return so_err("TypeError","regex substitution requires text");
        SOBuf out={0};size_t i=0,len=so_text_size(y);int in_run=0;SORef r=0;
        while(i<len){uint32_t cp;int valid;size_t k=so_utf8_one((const unsigned char*)y->text+i,len-i,&cp,&valid);if(!valid)goto sub_done;
            int match=CMD("regex_sub_space_run")?so_unicode_space(cp):!((cp>='A'&&cp<='Z')||(cp>='0'&&cp<='9'));
            if(match){if(!in_run&&!so_buf(&out,x->text,so_text_size(x)))goto sub_done;}
            else if(!so_buf(&out,y->text+i,k))goto sub_done;
            in_run=match;i+=k;}
        r=so_text_span(out.p?out.p:"",out.n);
        sub_done:free(out.p);return r;
    }
    if(CMD("regex_first_match")&&n==2){
        if(x->kind!=PY3_SOBJ_LIST||!x->count||x->count>16)return so_err("TypeError","regex alternatives require a bounded list");
        for(size_t i=0;i<x->count;i++){SOValue *pat=so_get(x->items[i].v);SORef ref=so_regex_match(pat,y,0);SOValue *v=so_get(ref);if(!v||v->kind!=PY3_SOBJ_NONE)return ref;}
        return so_new(PY3_SOBJ_NONE);
    }
    if(CMD("regex_fullmatch")&&n==2)return so_regex_match(x,y,1);
    if((CMD("regex_fullmatch_compiled")||CMD("regex_match_compiled"))&&n==2){if(x->kind!=PY3_SOBJ_REGEX)return so_err("TypeError","receiver is not a compiled regex");return so_regex_match(x,y,CMD("regex_fullmatch_compiled"));}
    if(CMD("regex_named_segments_sub")&&n==1)return so_regex_named_segments_sub(x);
    if(CMD("regex_named_segments_match")&&n==2)return so_regex_named_segments_match(x,y);
    if(CMD("regex_decimal_capture")&&n==2)return so_regex_class_decimal(x,y,1,1);
    if(CMD("regex_class_run")&&n==3&&y->kind==PY3_SOBJ_INT)return so_regex_class_decimal(x,z,y->num,0);
    if(CMD("regex_split_comma_semicolon_space")&&n==1)return so_regex_split_cspace(x);
    if(CMD("regex_groupdict")&&n==1)return so_regex_groupdict(x);
    if(CMD("regex_groups")&&n==1){
        if(x->kind!=PY3_SOBJ_MATCH)return so_err("AttributeError","object has no groups");
        SORef r=so_new(PY3_SOBJ_TUPLE);SOValue *v=so_get(r);if(!v)return 0;
        for(size_t i=1;i<x->count;i++)if(!so_add(v,0,x->items[i].v))return 0;
        return r;
    }
    if(CMD("regex_group")&&n==2){
        if(x->kind!=PY3_SOBJ_MATCH)return so_err("AttributeError","object has no match group");
        if(x->count){
            if(so_text_value(y)){SORef r=so_lookup(x,b);return r?r:so_err("IndexError","no such group");}
            if(!so_integer(y)||y->kind==PY3_SOBJ_BIGINT||y->num<0||(size_t)y->num>=x->count)return so_err("IndexError","no such group");
            return x->items[y->num].v;
        }
        if(!so_integer(y)||y->kind==PY3_SOBJ_BIGINT||y->num)return so_err("IndexError","no such group");
        return x->num?so_bytes_new(x->text,strlen(x->text)):so_text_span(x->text,strlen(x->text));
    }
    if(CMD("format_fixed")&&n==2){
        if((!so_integer(x)&&x->kind!=PY3_SOBJ_FLOAT)||!so_is_number(y)||y->num<0||y->num>20)return so_err("TypeError","fixed formatting outside native domain");
        if(fegetround()!=FE_TONEAREST)return so_err("RuntimeError","native rounding mode is not nearest-even");
        locale_t loc=newlocale(LC_NUMERIC_MASK,"C",(locale_t)0);if(!loc)return 0;locale_t old=uselocale(loc);
        double value,im;int valid=so_real_parts(x,&value,&im)&&isfinite(value);char buf[384];int count=valid?snprintf(buf,sizeof buf,"%.*f",(int)y->num,value):-1;
        uselocale(old);freelocale(loc);return count>=0&&(size_t)count<sizeof buf?so_text(PY3_SOBJ_STR,buf):so_err("OverflowError","fixed formatting outside native domain");
    }
    if(CMD("format_general")&&n==1){
        if(!so_integer(x)&&x->kind!=PY3_SOBJ_FLOAT)return so_err("TypeError","general formatting requires real number");
        if(fegetround()!=FE_TONEAREST)return so_err("RuntimeError","native rounding mode is not nearest-even");
        locale_t loc=newlocale(LC_NUMERIC_MASK,"C",(locale_t)0);if(!loc)return 0;locale_t old=uselocale(loc);
        double value,im;int valid=so_real_parts(x,&value,&im)&&isfinite(value);char buf[64];int count=valid?snprintf(buf,sizeof buf,"%.6g",value):-1;
        uselocale(old);freelocale(loc);return count>=0&&(size_t)count<sizeof buf?so_text(PY3_SOBJ_STR,buf):so_err("OverflowError","general formatting outside native domain");
    }
    if(CMD("int_hex")&&n==1)return so_integer(x)?so_format_hex(x,0,1):so_err("TypeError","hex requires integer");
    if((CMD("format_decimal_width")||CMD("format_decimal_dynamic_width"))&&n==2){
        if(CMD("format_decimal_dynamic_width")&&y->kind!=PY3_SOBJ_INT)return so_err("TypeError","dynamic width requires a bounded integer");
        if(!so_integer(x)||!so_integer(y)||y->kind==PY3_SOBJ_BIGINT||y->num<0||y->num>999)return so_err("TypeError","decimal formatting outside native domain");
        char small[32],out[SO_MAX_INT_DIGITS+1002];const char *p=x->kind==PY3_SOBJ_BIGINT?x->text:small;
        if(x->kind!=PY3_SOBJ_BIGINT)snprintf(small,sizeof small,"%lld",x->num);
        size_t j=0;if(*p=='-'){out[j++]='-';p++;}size_t len=strlen(p);
        while(j+len<(size_t)y->num)out[j++]='0';memcpy(out+j,p,len+1);
        return so_text(PY3_SOBJ_STR,out);
    }
    if(CMD("format_hex_width")&&n==2)return so_integer(x)&&so_integer(y)&&y->kind!=PY3_SOBJ_BIGINT&&y->num>=0&&y->num<=999?so_format_hex(x,(size_t)y->num,0):so_err("TypeError","hex formatting outside native domain");
    if(CMD("round_digits")&&n==2)return so_round_digits(x,y);
    if(CMD("str_partition")&&n==2){
        if(!so_text_value(x)||!so_text_value(y))return so_err("TypeError","partition requires str operands");
        size_t xn=so_text_size(x),yn=so_text_size(y);if(!yn)return so_err("ValueError","empty separator");
        size_t i=0;for(;yn<=xn&&i<=xn-yn;i++)if(!memcmp(x->text+i,y->text,yn))break;
        int found=yn<=xn&&i<=xn-yn;SORef empty=so_text_span("",0),left=found?so_text_span(x->text,i):a,mid=found?b:empty,right=found?so_text_span(x->text+i+yn,xn-i-yn):empty;
        SORef r=so_new(PY3_SOBJ_TUPLE);SOValue *v=so_get(r);return v&&left&&mid&&right&&so_add(v,0,left)&&so_add(v,0,mid)&&so_add(v,0,right)?r:0;
    }
    if((CMD("str_rjust")||CMD("str_ljust"))&&n==3){
        if(!so_is_text(x)||!so_integer(y)||!so_is_text(z)||strlen(z->text)!=1)return so_err("TypeError","padding requires integer width and single fill character");
        size_t len=strlen(x->text);if(y->kind==PY3_SOBJ_BIGINT)return y->text[0]=='-'?a:so_err("OverflowError","padding exceeds native domain");
        if(y->num<=0||(unsigned long long)y->num<=len)return a;if(y->num>SO_MAX_TEXT)return so_err("OverflowError","padding exceeds native domain");
        size_t width=(size_t)y->num;char *buf=malloc(width+1);if(!buf)return 0;memset(buf,z->text[0],width);memcpy(buf+(CMD("str_rjust")?width-len:0),x->text,len);buf[width]=0;SORef r=so_text(PY3_SOBJ_STR,buf);free(buf);return r;}
    if(CMD("compile_lab_id")&&n==1&&so_is_text(x)&&!strcmp(x->text,"[a-f0-9]{32}\\Z"))return so_new(PY3_SOBJ_LAB_ID_PATTERN);
    if(CMD("compiled_fullmatch")&&n==2&&x->kind==PY3_SOBJ_LAB_ID_PATTERN&&so_is_text(y)){size_t k=strlen(y->text);return BOOL(k==32&&strspn(y->text,"abcdef0123456789")==32);}
    if(CMD("type_name")&&n==1){const char *key=so_type_key(x);if(key){const char *dot=strrchr(key,'.');return so_text(PY3_SOBJ_STR,dot?dot+1:key);}}
    if(CMD("type_name")&&n==1&&x->exception_record){const char *name=strrchr(x->tag,'.');return so_text(PY3_SOBJ_STR,name?name+1:x->tag);}
    if(CMD("type_name")&&n==1&&x->kind==PY3_SOBJ_EXC&&x->count){SOValue *err=so_get(x->items[0].v);return err&&err->kind==PY3_SOBJ_ERROR?so_text(PY3_SOBJ_STR,so_sql_error_name(err->tag)):0;}
    if(CMD("argparse_error")&&n==2&&x->kind==PY3_SOBJ_PARSER&&so_is_text(y))return so_err("ValueError",y->text);
    if(CMD("monotonic_seconds")&&!n){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))return so_err("OSError","monotonic clock failed");return so_real_new(PY3_SOBJ_FLOAT,(double)t.tv_sec+(double)t.tv_nsec/1e9,0);}
    if(CMD("identity")&&n==1)return so_num(PY3_SOBJ_INT,a);
    if(CMD("decimal_new")&&n==2)return so_decimal_new(a,b);
    if(CMD("decimal_input")&&n==1)return so_decimal_input(a);
    if(CMD("decimal_pair")&&(n==1||n==2))return BOOL(x->kind==PY3_SOBJ_DECIMAL||(n==2&&y->kind==PY3_SOBJ_DECIMAL));
    if(CMD("decimal_coefficient")&&n==1&&x->kind==PY3_SOBJ_DECIMAL)return x->items[0].v;
    if(CMD("decimal_exponent")&&n==1&&x->kind==PY3_SOBJ_DECIMAL)return x->items[1].v;
    if(n==1&&x->kind==PY3_SOBJ_DECIMAL&&(CMD("str")||CMD("repr")||CMD("decimal_fixed")))return so_decimal_text(x,CMD("decimal_fixed"),CMD("repr"));
    if(CMD("tls_context")&&n==1&&x&&x->kind==PY3_SOBJ_INT)return so_tls_context(x->num,0);
    if(CMD("tls_default_context")&&!n)return so_tls_context(16,1);
    if(CMD("tls_load_chain")&&n==3)return so_tls_load_chain(x,y,z);
    if(CMD("type_name")&&n==1&&x->kind==PY3_SOBJ_DATACLASS_MISSING)return so_text(PY3_SOBJ_STR,"_MISSING_TYPE");
    if(CMD("type_name")&&n==1&&x->kind==PY3_SOBJ_DATACLASS_FIELD)return so_text(PY3_SOBJ_STR,"Field");
    if(CMD("type_name")&&n==1&&x->kind==PY3_SOBJ_BOUNDED_SEMAPHORE)return so_text(PY3_SOBJ_STR,"BoundedSemaphore");
    if(CMD("type_name")&&n==1&&x->kind==PY3_SOBJ_TLS_CONTEXT)return so_text(PY3_SOBJ_STR,"SSLContext");
    if(CMD("uuid4")&&!n)return so_uuid4();
    if(CMD("common_csv")&&n==1)return so_common_csv(x);
    if(CMD("common_html")&&n==2)return so_common_html(x,y);
    if((CMD("common_math_ceil")||CMD("common_math_floor")||CMD("common_math_isfinite")||CMD("common_math_fsum"))&&n==1)return so_common_math(cmd,x);
    if(CMD("common_quote")&&n==1)return so_common_quote(x);
    if(CMD("common_split")&&n==2)return so_common_split(x,y);
    if((CMD("common_struct_pack4")||CMD("common_struct_pack8")||CMD("common_struct_unpack4")||CMD("common_struct_unpack8"))&&n==1)return so_common_struct(x,cmd[strlen(cmd)-1]-'0',CMD("common_struct_unpack4")||CMD("common_struct_unpack8"));
    if((CMD("common_hex")||CMD("common_unhex"))&&n==1)return so_common_hex(x,CMD("common_unhex"));
    if((CMD("common_regex_match")||CMD("common_regex_search"))&&n==2)return so_regex_match(x,y,CMD("common_regex_search")?2:0);
    if(CMD("common_regex_sub")&&n==3)return so_common_literal_sub(x,y,z);

    if(CMD("type_name")&&n==1&&x->kind==PY3_SOBJ_UUID)return so_text(PY3_SOBJ_STR,"UUID");
    if(CMD("random_seed")&&n==1)return so_random_new(x,0);
    if(CMD("random_system")&&!n)return so_random_new(NULL,1);
    if(CMD("random_choice")&&n==2)return so_random_choice(x,y);
    if((CMD("bit_and")||CMD("bit_or")||CMD("bit_xor")||CMD("bit_left")||CMD("bit_right"))&&n==2)return so_integer_bits(cmd,x,y);
    if(CMD("bit_invert")&&n==1)return so_integer_bits(cmd,x,NULL);
    if(CMD("sys_maxsize")&&!n)return so_num(PY3_SOBJ_INT,(long long)PTRDIFF_MAX);
    if(CMD("platform_machine")&&!n){struct utsname u;if(uname(&u))return so_err("OSError","uname failed");return so_ascii_text(u.machine)?so_text(PY3_SOBJ_STR,u.machine):so_err("UnicodeError","machine name outside ASCII domain");}
    if((CMD("path_cwd")||CMD("path_home"))&&!n){char *out=NULL;size_t len=0;if(!(CMD("path_cwd")?py3_path_cwd(&out,&len):py3_path_home(&out,&len)))return so_err("OSError","path lookup failed");SORef r=so_text(PY3_SOBJ_PATH,out);free(out);return r;}
    if(CMD("temporal_disabled_guard")&&!n){const char *p=getenv("MAIN_COMPUTER_STABLE_TEMPORAL_ADDRESS");if(p){while(*p&&isspace((unsigned char)*p))p++;if(*p)return so_err("RuntimeError","Temporal configured but excluded from native deployment profile");}return so_new(PY3_SOBJ_NONE);}
    if(CMD("environment")&&!n){if(!so_get(so_env_ref))so_env_ref=so_new(PY3_SOBJ_ENV);return so_env_ref;}
    if(CMD("int_base")&&n==2)return so_int_base(x,y);
    if(CMD("float_convert")&&n==1)return so_float_convert(x);
    if(CMD("wall_seconds")&&!n){struct timespec t;if(clock_gettime(CLOCK_REALTIME,&t))return so_err("OSError","wall clock failed");return so_real_new(PY3_SOBJ_FLOAT,(double)t.tv_sec+(double)t.tv_nsec/1e9,0);}
    if(CMD("posix_normcase")&&n==1)return so_is_text(x)?a:so_err("TypeError","path must be text");
    if(CMD("posix_normpath")&&n==1)return so_posix_normpath(x);
    if(x&&x->kind==PY3_SOBJ_ENV){
        if((CMD("get")&&(n==2||n==3))||(CMD("index")&&n==2)){if(!so_env_key(y))return so_err("TypeError","invalid environment key");const char *v=getenv(y->text);if(!v)return CMD("index")?so_err("KeyError","missing environment key"):n==3?c:so_new(PY3_SOBJ_NONE);return so_ascii_text(v)?so_text(PY3_SOBJ_STR,v):so_err("UnicodeError","environment value outside ASCII domain");}
        if(CMD("itemset")&&n==3){if(!so_env_key(y)||!so_is_text(z))return so_err("TypeError","environment requires text key and value");for(size_t i=0;i<SO_URL_JOBS;i++)if(so_url_jobs[i])return so_err("RuntimeError","environment mutation during outbound request not admitted");return setenv(y->text,z->text,1)?so_err("OSError","setenv failed"):so_new(PY3_SOBJ_NONE);}
        if((CMD("items")||CMD("keys")||CMD("values")||CMD("iter")||CMD("dictcopy")||CMD("len"))&&n==1){SORef snap=so_env_snapshot();SOValue *d=so_get(snap);if(!d||d->kind==PY3_SOBJ_ERROR)return snap;return CMD("dictcopy")?snap:so_primitive(cmd,&snap,1);}
        if(CMD("truth")&&n==1){extern char **environ;return BOOL(environ&&*environ);}
    }
    if(CMD("in")&&n==2&&y&&y->kind==PY3_SOBJ_ENV)return so_env_key(x)?BOOL(getenv(x->text)!=NULL):so_err("TypeError","invalid environment key");
    if(CMD("envlen")&&!n){extern char **environ;size_t k=0;for(char **p=environ;p&&*p;p++)k++;return so_num(PY3_SOBJ_INT,(long long)k);}
    if((CMD("open_mode")||CMD("path_open_mode"))&&n==3)return so_file_open_mode(x,y,z,CMD("path_open_mode"));
    if(CMD("open_text")&&n==1)return so_file_open(x,0);
    if(CMD("open_binary")&&n==1)return so_file_open(x,1);
    if(CMD("tempfile")&&n==2)return so_tempfile_mode(x,y,NULL,1);
    if(CMD("tempfile_text")&&n==3)return so_tempfile_mode(x,y,z,0);
    if(CMD("tempfile_ascii")&&n==3){SORef r=so_tempfile_mode(x,y,z,0);SOValue *v=so_get(r);if(v&&v->kind==PY3_SOBJ_FILE)v->file_ascii=1;return r;}
    if(CMD("file_close")&&n==1)return so_file_close(x);
    if(CMD("file_read")&&n==1)return so_file_read(x);
    if(CMD("file_write")&&n==2)return so_file_write(x,y);
    if((CMD("file_flush")||CMD("file_fsync"))&&n==1&&x->kind==PY3_SOBJ_FILE){if(!x->file)return so_err("ValueError","I/O operation on closed file.");int rc=CMD("file_flush")?fflush(x->file):fsync(fileno(x->file));return rc?so_file_error(errno,"file synchronization failed"):so_new(PY3_SOBJ_NONE);}
    if(CMD("read_bytes")&&n==1&&x->kind==PY3_SOBJ_PATH){SORef f=so_file_open(x,1);SOValue *v=so_get(f);if(!v||v->kind==PY3_SOBJ_ERROR)return f;SORef result=so_file_read(v),closed=so_file_close(v);SOValue *c=so_get(closed);return c&&c->kind==PY3_SOBJ_ERROR?closed:result;}
    if(CMD("unlink")&&n==2&&x->kind==PY3_SOBJ_PATH&&y->kind==PY3_SOBJ_BOOL){if(unlink(x->text)&&!(errno==ENOENT&&y->num))return so_file_error(errno,"unlink failed");return so_new(PY3_SOBJ_NONE);}
    if(CMD("os_replace")&&n==2&&so_pathlike(x)&&so_pathlike(y)){if(rename(x->text,y->text))return so_file_error(errno,"rename failed");return so_new(PY3_SOBJ_NONE);}
    if(PREFIX("crypto:"))return so_crypto(cmd,args,n);
    if(CMD("b64encode")&&n==1)return so_binary_encode(x,0);
    if(CMD("tls_pem_der")&&n==1){
        const char *begin="-----BEGIN CERTIFICATE-----",*end="-----END CERTIFICATE-----";
        if(!x||x->kind!=PY3_SOBJ_STR)return so_err("TypeError","ASCII PEM text required");
        size_t size=strlen(x->text),bl=strlen(begin),el=strlen(end);while(size&&isspace((unsigned char)x->text[size-1]))size--;
        if(size<bl+el||strncmp(x->text,begin,bl)||memcmp(x->text+size-el,end,el))return so_err("ValueError","invalid PEM certificate boundaries");
        char *body=malloc(size+1);if(!body)return 0;size_t j=0;
        for(size_t i=bl;i<size-el;i++){unsigned char ch=x->text[i];if(!isspace(ch))body[j++]=(char)ch;}body[j]=0;
        SORef text=so_text(PY3_SOBJ_STR,body);free(body);if(!text)return 0;
        return so_primitive("b64decode_strict",&text,1);
    }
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
    if(CMD("encode")&&n==1&&so_text_value(x))return so_bytes_new(x->text,so_text_size(x));
    if(CMD("encode_ascii")&&n==1&&so_text_value(x)){size_t k=so_text_size(x);for(size_t i=0;i<k;i++)if((unsigned char)x->text[i]>127)return so_err("UnicodeEncodeError","non-ASCII codepoint");return so_bytes_new(x->text,k);}
    if(CMD("encode_latin1_replace")&&n==1&&so_text_value(x)){SOBuf out={0};size_t i=0,k=so_text_size(x);while(i<k){uint32_t cp;int valid;size_t z=so_utf8_one((unsigned char*)x->text+i,k-i,&cp,&valid);if(!valid||!so_bc(&out,cp<=255?(char)cp:'?')){free(out.p);return 0;}i+=z;}SORef r=so_bytes_new(out.p?out.p:"",out.n);free(out.p);return r;}
    if((CMD("decode_ascii_ignore")||CMD("decode_utf8_ignore"))&&n==1){
        if(!so_binary(x))return so_err("TypeError","decode requires bytes or bytearray");
        SOBuf out={0};size_t i=0,len=(size_t)x->num;SORef r=0;
        while(i<len){size_t k=1;int valid=(unsigned char)x->text[i]<128;uint32_t cp;
            if(CMD("decode_utf8_ignore"))k=so_utf8_one((const unsigned char*)x->text+i,len-i,&cp,&valid);
            if(valid&&!so_buf(&out,x->text+i,k))goto ignore_done;i+=k;}
        r=so_text_span(out.p?out.p:"",out.n);
        ignore_done:free(out.p);return r;}
    if((CMD("decode")||CMD("decode_utf8_replace"))&&n==1&&so_binary(x))return so_utf8_decode(x->text,(size_t)x->num,CMD("decode_utf8_replace"));
    if(CMD("decode_latin1")&&n==1&&so_binary(x)){
        SOBuf out={0};for(size_t i=0;i<(size_t)x->num;i++){unsigned char ch=x->text[i];char pair[2]={(char)(0xc0|(ch>>6)),(char)(0x80|(ch&63))};if(!(ch<128?so_bc(&out,(char)ch):so_buf(&out,pair,2))){free(out.p);return 0;}}
        SORef r=so_text_span(out.p?out.p:"",out.n);free(out.p);return r;
    }
    if(CMD("isspace")&&n==1){
        if(so_binary(x)){size_t n=(size_t)x->num;if(!n)return BOOL(0);for(size_t i=0;i<n;i++){unsigned char ch=x->text[i];if(!(ch==32||(ch>=9&&ch<=13)))return BOOL(0);}return BOOL(1);}
        if(!so_text_value(x))return so_err("TypeError","isspace receiver must be text or binary");
        size_t n=so_text_size(x);if(!n)return BOOL(0);for(size_t i=0;i<n;){uint32_t cp;int valid;size_t k=so_utf8_one((unsigned char*)x->text+i,n-i,&cp,&valid);if(!valid||!so_unicode_space(cp))return BOOL(0);i+=k;}return BOOL(1);
    }
    if((CMD("removeprefix")||CMD("removesuffix"))&&n==2){
        int binary=so_binary(x);if(binary?!so_binary(y):!so_text_value(x)||!so_text_value(y))return so_err("TypeError","prefix/suffix requires compatible text or binary");
        size_t k=binary?(size_t)x->num:so_text_size(x),m=binary?(size_t)y->num:so_text_size(y);size_t start=0,end=k;
        if(m&&m<=k&&!memcmp(x->text+(CMD("removeprefix")?0:k-m),y->text,m)){if(CMD("removeprefix"))start=m;else end=k-m;}
        if(binary){SORef r=so_bytes_new(x->text+start,end-start);if(r&&x->kind==PY3_SOBJ_BYTEARRAY){SOValue *v=so_get(r);v->kind=PY3_SOBJ_BYTEARRAY;v->binary_capacity=end-start;}return r;}return so_text_span(x->text+start,end-start);
    }
    if(CMD("decode_ascii")&&n==1&&so_binary(x)){for(size_t i=0;i<(size_t)x->num;i++)if((unsigned char)x->text[i]>127)return so_err("UnicodeDecodeError","non-ASCII byte");return so_text_span(x->text,(size_t)x->num);}
    if(CMD("len")&&n==1&&x->kind==PY3_SOBJ_WTEXT)return so_num(PY3_SOBJ_INT,(long long)so_codepoints(x->text,so_text_size(x)));
    if((CMD("strip")||CMD("strip_chars")||CMD("rstrip")||CMD("lstrip"))&&(n==1||n==2)){
        int left=!CMD("rstrip"),right=!CMD("lstrip");SOValue *chars=n==2?y:NULL;
        if(so_text_value(x))return so_text_trim(x,chars,left,right);
        if(so_binary(x))return so_binary_trim(x,chars,left,right);
        return so_err("TypeError","strip receiver must be text or binary");
    }
    if(CMD("len")&&n==1&&so_binary(x))return so_num(PY3_SOBJ_INT,x->num);
    if(PREFIX("scalar:")){unsigned op=(unsigned)strtoul(cmd+7,NULL,10);return so_scalar_adapter(op,args,n);}
    if(CMD("format_hex16")&&n==1)return so_format_hex16(x);
    if(CMD("pow_domain")&&n==2){if(!so_integer(x)||!so_integer(y)||y->kind==PY3_SOBJ_BIGINT||y->num<0||y->num>512)return so_err("ValueError","power outside bounded nonnegative integer domain");return b;}
    if((CMD("script_exit")||CMD("entry_fail"))&&n==1){
        /* Entry boundary, CPython semantics: raise SystemExit(main())
         * where main raised, or an uncaught exception from a plain
         * main() guard, arrives here as an error value. It must map
         * to the process exit and stderr, never be masked by a
         * domain TypeError about the status itself. */
        if(x->kind==PY3_SOBJ_ERROR){
            if(x->tag&&!strcmp(x->tag,"SystemExit")){
                char *end=NULL;long code=strtol(x->text,&end,10);
                if(end&&*end==0&&end!=x->text){fflush(NULL);exit((int)(((code%256)+256)%256));}
                if(so_message_size(x))fprintf(stderr,"%.*s\n",(int)so_message_size(x),x->text);
                fflush(stderr);exit(so_message_size(x)?1:0);
            }
            SORef formatted=so_primitive("trace_format",&a,1);SOValue *f=so_get(formatted);
            if(f&&so_text_value(f))fwrite(f->text,1,so_text_size(f),stderr);
            else fprintf(stderr,"%s: %.*s\n",x->tag?x->tag:"Exception",(int)so_message_size(x),x->text);
            fflush(stderr);exit(1);
        }
        if(CMD("entry_fail")){
            /* Plain main() guard: a non-None, non-error return is an
             * unexpected service result, not stdout data. */
            SORef shown=so_primitive("probe",&a,1);SOValue *v=so_get(shown);
            if(v&&so_text_value(v))fprintf(stderr,"%.*s\n",(int)so_text_size(v),v->text);
            fflush(stderr);exit(1);
        }
        if(x->kind==PY3_SOBJ_NONE)return a;
        if(so_is_number(x)){long long code=((x->num%256)+256)%256;if(!code)return so_new(PY3_SOBJ_NONE);fflush(NULL);exit((int)code);}
        if(so_text_value(x)){fwrite(x->text,1,so_text_size(x),stderr);fputc('\n',stderr);fflush(stderr);exit(1);}
        return so_err("TypeError","script exit status outside native entry domain");
    }
    if(CMD("intpair")&&(n==1||n==2))return BOOL(so_integer(x)&&(n==1||so_integer(y)));
    if(CMD("int")&&n==1){if(x->kind==PY3_SOBJ_BIGINT)return a;if(so_is_number(x))return so_num(PY3_SOBJ_INT,x->num);if(x->kind==PY3_SOBJ_FLOAT){char b[384];int k=snprintf(b,sizeof b,"%.0f",trunc(x->real));if(k<1||(size_t)k>SO_MAX_INT_DIGITS+(b[0]=='-'))return so_err("OverflowError","integer exceeds native domain");SORef r=so_exact_int(b);return r?r:so_err("OverflowError","integer exceeds native domain");}if(so_is_text(x)){SORef r=so_parse_int(x->text);return r?r:so_err("ValueError","invalid literal for int()");}return so_err("TypeError","int() requires number or string");}
    if(CMD("argparser")&&n==3&&(x->kind==PY3_SOBJ_NONE||so_text_value(x))&&y->kind==PY3_SOBJ_BOOL&&z->kind==PY3_SOBJ_BOOL){SORef r=so_new(PY3_SOBJ_PARSER);SOValue *v=so_get(r);if(!v)return 0;v->num=y->num;if(so_text_value(x)){v->text=strdup(x->text);if(!v->text)return 0;}return r;}
    if(CMD("argadd")&&(n==7||n==8))return so_argadd(x,args,n);
    if(CMD("argparse")&&n==2)return so_argparse(x,y);
    if(CMD("popen_new")&&n==3){if(x->kind!=PY3_SOBJ_LIST&&x->kind!=PY3_SOBJ_TUPLE||!x->count)return so_err("ValueError","Popen requires nonempty argv");
        char **argv=calloc(x->count+1,sizeof(char*));if(!argv)return 0;
        for(size_t i=0;i<x->count;i++){SOValue *v=so_get(x->items[i].v);if(!so_is_text(v)){free(argv);return so_err("TypeError","Popen argv must be text");}argv[i]=v->text;}
        posix_spawn_file_actions_t act;if(posix_spawn_file_actions_init(&act)){free(argv);return so_err("OSError","spawn unavailable");}
        SOValue *streams[2]={y,z};int fds[2]={1,2};
        for(int i=0;i<2;i++)if(streams[i]->kind==PY3_SOBJ_INT&&streams[i]->num==-3)posix_spawn_file_actions_addopen(&act,fds[i],"/dev/null",O_WRONLY,0);
        pid_t pid;extern char **environ;int rc=posix_spawnp(&pid,argv[0],&act,NULL,argv,environ);
        posix_spawn_file_actions_destroy(&act);free(argv);
        if(rc)return so_file_error(rc,"Popen spawn failed");
        SORef r=so_url_obj("native.subprocess.Popen");SOValue *v=so_get(r);if(!v)return 0;
        if(!so_put_name(v,"pid",so_num(PY3_SOBJ_INT,pid))||!so_put_name(v,"returncode",so_new(PY3_SOBJ_NONE)))return 0;return r;}
    if((CMD("popen_poll")||CMD("popen_kill")||CMD("popen_wait"))&&x->kind==PY3_SOBJ_OBJECT){
        SORef pidr=so_lookup(x,so_text(PY3_SOBJ_STR,"pid"));SOValue *pv=so_get(pidr);if(!pv)return so_err("RuntimeError","not a Popen object");
        SORef rcr=so_lookup(x,so_text(PY3_SOBJ_STR,"returncode"));SOValue *rcv=so_get(rcr);
        if(rcv&&rcv->kind==PY3_SOBJ_INT){if(CMD("popen_kill"))return so_new(PY3_SOBJ_NONE);return rcr;}
        if(CMD("popen_kill")){kill((pid_t)pv->num,SIGKILL);return so_new(PY3_SOBJ_NONE);}
        double timeout=-1;if(CMD("popen_wait")&&n==2&&y->kind!=PY3_SOBJ_NONE){double im;if(!so_real_parts(y,&timeout,&im))return so_err("TypeError","wait timeout must be a number");}
        struct timespec t0;clock_gettime(CLOCK_MONOTONIC,&t0);
        for(;;){int st;pid_t p=waitpid((pid_t)pv->num,&st,WNOHANG);
            if(p==(pid_t)pv->num){int code=WIFEXITED(st)?WEXITSTATUS(st):WIFSIGNALED(st)?-WTERMSIG(st):0;SORef cr=so_num(PY3_SOBJ_INT,code);so_put_name(x,"returncode",cr);return cr;}
            if(p<0&&errno==ECHILD){SORef cr=so_num(PY3_SOBJ_INT,0);so_put_name(x,"returncode",cr);return cr;}
            if(CMD("popen_poll"))return so_new(PY3_SOBJ_NONE);
            struct timespec now;clock_gettime(CLOCK_MONOTONIC,&now);double el=(now.tv_sec-t0.tv_sec)+(now.tv_nsec-t0.tv_nsec)/1e9;
            if(timeout>=0&&el>=timeout)return so_err("TimeoutExpired","Popen wait timed out");
            struct timespec sl={0,10000000};nanosleep(&sl,NULL);}}
    if(CMD("sys_executable")&&n==0){char buf[4096];ssize_t k=readlink("/proc/self/exe",buf,sizeof buf-1);if(k<0)return so_err("OSError","executable path unavailable");buf[k]=0;return so_text(PY3_SOBJ_STR,buf);}
    if(CMD("counter_new")&&n==1){SORef out=so_new(PY3_SOBJ_DICT);SOValue *d=so_get(out);if(!d)return 0;
        if(x->kind==PY3_SOBJ_NONE)return out;
        if(x->kind==PY3_SOBJ_DICT){for(size_t i=0;i<x->count;i++)if(!so_add(d,x->items[i].k,x->items[i].v))return 0;return out;}
        if(x->kind!=PY3_SOBJ_LIST&&x->kind!=PY3_SOBJ_TUPLE&&x->kind!=PY3_SOBJ_SET&&x->kind!=PY3_SOBJ_FROZENSET)return so_err("TypeError","Counter requires an iterable");
        for(size_t i=0;i<x->count;i++){SORef k=x->items[i].v;SORef old=so_lookup(d,k);
            if(old){SOValue *ov=so_get(old);if(!so_set(d,k,so_num(PY3_SOBJ_INT,ov->num+1)))return 0;}
            else if(!so_add(d,k,so_num(PY3_SOBJ_INT,1)))return 0;}
        return out;}
    if((CMD("queue")||CMD("deque"))&&n==1)return so_queue_new(x,CMD("deque"));
    if(x&&x->kind==PY3_SOBJ_QUEUE&&(!strcmp(cmd,"put_nowait")||!strcmp(cmd,"get_nowait")||!strcmp(cmd,"append")||!strcmp(cmd,"appendleft")||!strcmp(cmd,"pop")||!strcmp(cmd,"popleft")||!strcmp(cmd,"qsize")||!strcmp(cmd,"empty")||!strcmp(cmd,"full")||!strcmp(cmd,"task_done")||!strcmp(cmd,"len")))return so_queue_method(cmd,x,args,n);
    if(((CMD("collect_quiescent")&&n==1)||(CMD("collect_roots_quiescent")&&n>=1))&&x->kind==PY3_SOBJ_FRAME){if(so_gc_global||so_pending_waits||so_active_tasks||so_active_pumps)return BOOL(0);return so_collect_roots_quiescent(args,n)?BOOL(1):0;}
    if(CMD("event")&&!n)return so_sync_object(PY3_SOBJ_EVENT);
    if(CMD("condition")&&n==1)return so_condition_new(x);
    if(n&&x->kind==PY3_SOBJ_EVENT){if(CMD("is_set")&&n==1)return BOOL(x->held);if((CMD("set")||CMD("clear"))&&n==1){x->held=CMD("set");if(x->held){long long now=so_ws_clock();if(now<0)return 0;so_sync_notify(x,now);}return so_new(PY3_SOBJ_NONE);}}
    if(CMD("thread_name")&&n==1)return so_text_value(x)||x->kind==PY3_SOBJ_NONE?so_new(PY3_SOBJ_NONE):so_err("TypeError","thread name must be text");
    if(CMD("signal_register")&&n==3)return so_signal_register(x,y,c);
    if(CMD("signal_take")&&n==2)return so_signal_take(x,y);
    if(CMD("thread_current")&&n==1&&x->kind==PY3_SOBJ_FRAME)return so_thread_current(so_get(so_module_context(x)));
    if(CMD("thread_main")&&n==1&&x->kind==PY3_SOBJ_FRAME)return so_thread_current(so_global_frame(x));
    if(CMD("thread_join_check")&&n==2&&x->kind==PY3_SOBJ_FRAME){
        if(y->kind==PY3_SOBJ_QUEUE)return so_new(PY3_SOBJ_NONE);
        if(y->kind!=PY3_SOBJ_THREAD)return so_err("TypeError","expected thread or queue");
        if(y->thread_ident&&y->thread_ident==so_module_context(x))return so_err("RuntimeError","cannot join current thread");
        if(!y->tag)return so_err("RuntimeError","cannot join runtime-owned thread");
        if(!y->held)return so_err("RuntimeError","cannot join thread before it is started");
        return so_new(PY3_SOBJ_NONE);
    }
    if(PREFIX("thread:" )&&n>=1&&x->kind==PY3_SOBJ_FRAME){SORef r=so_sync_object(PY3_SOBJ_THREAD);SOValue *v=so_get(r);if(!v)return 0;size_t k=strlen(cmd+7)+1;if(so_bytes+k>SO_MAX_HEAP_BYTES)return 0;v->tag=strdup(cmd+7);if(!v->tag)return 0;so_bytes+=k;char name[48];snprintf(name,sizeof name,"Thread-%u",r);v->thread_name_ref=so_text(PY3_SOBJ_STR,name);v->thread_daemon=1;if(!v->thread_name_ref)return 0;for(size_t i=0;i<n;i++)if(!so_add(v,0,args[i]))return 0;return r;}
    if(n&&x->kind==PY3_SOBJ_THREAD){
        if(CMD("attr:name")&&n==1)return x->thread_name_ref;
        if(CMD("attr:ident")&&n==1)return x->thread_ident?so_num(PY3_SOBJ_INT,x->thread_ident):so_new(PY3_SOBJ_NONE);
        if(CMD("attr:daemon")&&n==1)return BOOL(x->thread_daemon);
        if((CMD("thread_set_name")||CMD("attrset:name"))&&n==2){
            if(CMD("thread_set_name")&&(y->kind==PY3_SOBJ_NONE||(so_text_value(y)&&!so_text_size(y))))return a;
            if(!so_text_value(y))return so_err("TypeError","thread name must be text");
            x->thread_name_ref=b;return CMD("thread_set_name")?a:so_new(PY3_SOBJ_NONE);
        }
        if(CMD("timer_configure")&&n==2&&!x->held&&!x->timer){double seconds,im;if(!so_real_parts(y,&seconds,&im)||im||!isfinite(seconds)||seconds<0||seconds>86400)return so_err("ValueError","invalid timer interval");x->timer=1;x->timer_ms=(long long)ceil(seconds*1000);return a;}
        if(CMD("timer_cancel")&&n==1&&x->timer){x->timer_cancelled=1;return so_new(PY3_SOBJ_NONE);}
        if(CMD("attrset:daemon")&&n==2&&x->timer&&!x->held&&y->kind==PY3_SOBJ_BOOL&&y->num)return so_new(PY3_SOBJ_NONE);
        if(PREFIX("thread_is:")&&n==1)return BOOL(x->tag&&!strcmp(x->tag,cmd+10));
        if(CMD("thread_arg")&&n==2&&so_is_number(y)&&y->num>=0&&(size_t)y->num<x->count)return x->items[y->num].v;
        if(CMD("thread_begin")&&n==1){if(!x->tag)return so_err("RuntimeError","cannot start runtime-owned thread");pthread_mutex_lock(&x->lock);int started=x->held;if(!started){SORef context=so_new_task_context(x->items[0].v);if(!context){pthread_mutex_unlock(&x->lock);return 0;}x->items[0].v=context;so_get(context)->thread_descriptor=a;x->thread_ident=context;if(x->timer)x->timer_due=so_ws_clock()+x->timer_ms;x->held=1;so_active_tasks++;}pthread_mutex_unlock(&x->lock);return started?so_err("RuntimeError","threads can only be started once"):so_new(PY3_SOBJ_NONE);}
        if(CMD("thread_done")&&n==2){pthread_mutex_lock(&x->lock);if(!x->tag||x->held!=1){pthread_mutex_unlock(&x->lock);return 0;}x->held=2;x->num=y->kind==PY3_SOBJ_ERROR;x->count=0;so_active_tasks--;pthread_cond_broadcast(&x->cond);pthread_mutex_unlock(&x->lock);return x->num?0:so_new(PY3_SOBJ_NONE);}
        if(CMD("is_alive")&&n==1){pthread_mutex_lock(&x->lock);int alive=x->held==1;pthread_mutex_unlock(&x->lock);return BOOL(alive);}
    }
    if(CMD("none")&&!n)return so_new(PY3_SOBJ_NONE);
    if(CMD("true")&&!n)return BOOL(1);
    if(CMD("false")&&!n)return BOOL(0);
    if(CMD("frame")&&n<=1){if(n&&x->kind!=PY3_SOBJ_FRAME)return 0;SORef r=so_new(PY3_SOBJ_FRAME);if(r)so_get(r)->num=a;return r;}
    /* A generator retains its lexical frame as a traced edge. The program
       counter is a compiled continuation index, never an interpreted opcode. */
    if(PREFIX("gen_new:")&&n==1&&x->kind==PY3_SOBJ_FRAME){SORef r=so_new(PY3_SOBJ_GENERATOR);SOValue *v=so_get(r);if(!v)return 0;size_t k=strlen(cmd+8)+1;if(so_bytes+k>SO_MAX_HEAP_BYTES)return 0;v->tag=strdup(cmd+8);if(!v->tag)return 0;so_bytes+=k;v->cursor=SIZE_MAX;return so_add(v,0,a)?r:0;}
    if(CMD("needs_iter_consume")&&n==1)return BOOL(x->kind==PY3_SOBJ_GENERATOR||x->kind==PY3_SOBJ_ITER||x->kind==PY3_SOBJ_ENUMERATE);
    if(CMD("is_generator")&&n==1)return BOOL(x->kind==PY3_SOBJ_GENERATOR);
    if(PREFIX("gen_is:")&&n==1)return BOOL(x->kind==PY3_SOBJ_GENERATOR&&x->tag&&!strcmp(x->tag,cmd+7));
    if(n>=1&&x->kind==PY3_SOBJ_GENERATOR){
        if(CMD("gen_enter")&&n==1){if(x->held)return so_err("ValueError","generator already executing");if(x->exhausted)return BOOL(0);x->held=1;return BOOL(1);}
        if(CMD("gen_frame")&&n==1&&x->held&&x->count==1)return x->items[0].v;
        if((PREFIX("gen_state:")||PREFIX("gen_set:"))&&n==1&&x->held){int set=PREFIX("gen_set:");char *end=NULL;const char *p=cmd+(set?8:10);unsigned long long i=strtoull(p,&end,10);if(end==p||*end||i>=SIZE_MAX)return 0;if(!set)return BOOL(x->cursor==(size_t)i);x->cursor=(size_t)i;return so_new(PY3_SOBJ_NONE);}
        if(CMD("gen_leave")&&n==2&&x->held){x->held=0;if(y->kind==PY3_SOBJ_ERROR){x->exhausted=1;x->count=0;if(!strcmp(y->tag,"StopIteration"))return so_err("RuntimeError","generator raised StopIteration");}return b;}
    }
    if(PREFIX("callback:")&&n==1&&x->kind==PY3_SOBJ_FRAME){SORef r=so_new(PY3_SOBJ_CALLBACK);SOValue *v=so_get(r);if(!v)return 0;size_t k=strlen(cmd+9)+1;if(so_bytes+k>SO_MAX_HEAP_BYTES)return 0;v->tag=strdup(cmd+9);if(!v->tag)return 0;so_bytes+=k;return so_add(v,0,a)?r:0;}
    if(CMD("callback_metadata")&&n==5){
        if(x->kind!=PY3_SOBJ_CALLBACK)return so_err("TypeError","source callback required");
        static const char *names[]={"__name__","__qualname__","__module__","__doc__"};
        for(size_t i=0;i<4;i++){
            SOValue *v=so_get(args[i+1]);if(!v||(!so_text_value(v)&&(i!=3||v->kind!=PY3_SOBJ_NONE)))return so_err("TypeError","invalid source callback metadata");
            if(!so_named(x,names[i])&&!so_put_name(x,names[i],args[i+1]))return 0;
        }
        return a;
    }
    if(CMD("callback_wraps")&&n==2){
        if(x->kind!=PY3_SOBJ_CALLBACK||y->kind!=PY3_SOBJ_CALLBACK)return so_err("TypeError","wraps requires source function objects");
        static const char *names[]={"__name__","__qualname__","__module__","__doc__"};
        for(size_t i=0;i<4;i++){
            SORef value=so_named(y,names[i]);if(!value)return so_err("TypeError","wrapped function metadata outside supported domain");
            if(!so_put_name(x,names[i],value))return 0;
        }
        return so_put_name(x,"__wrapped__",b)?a:0;
    }
    if(PREFIX("callback_is:")&&n==1)return BOOL(x->kind==PY3_SOBJ_CALLBACK&&x->tag&&!strcmp(x->tag,cmd+12));
    if(CMD("callback_frame")&&n==1&&x->kind==PY3_SOBJ_CALLBACK)return x->items[0].v;
    /* Depth is fixed by the compiler's lexical symbol table, not chosen by
     * whether an intervening frame happens to contain a live value. */
    if((PREFIX("capture_get:")||PREFIX("capture_put:"))&&x&&x->kind==PY3_SOBJ_FRAME){
        int write=PREFIX("capture_put:");if(n!=(size_t)(write?2:1))return 0;
        char *end=NULL;unsigned long depth=strtoul(cmd+12,&end,10);if(!depth||depth>1024||!end||*end!=':'||!end[1])return 0;
        SOValue *owner=x;while(depth--){owner=so_get(so_named(owner,"__so_parent"));if(!owner||owner->kind!=PY3_SOBJ_FRAME)return 0;}
        if(write)return so_put_name(owner,end+1,b)?so_new(PY3_SOBJ_NONE):0;
        SORef value=so_named(owner,end+1);return value?value:so_err("NameError","unbound free variable");
    }
    if(PREFIX("getcapture:")&&n==1&&x->kind==PY3_SOBJ_FRAME){SOValue *parent=so_get(so_named(x,"__so_parent"));if(!parent||parent->kind!=PY3_SOBJ_FRAME)return 0;SORef v=so_named(parent,cmd+11);return v?v:so_err("NameError","unbound free variable");}
    if(PREFIX("record_exception_slots:")){SORef r=so_record_new(cmd+sizeof("record_exception_slots:")-1,args,n);if(r){so_get(r)->exception_record=1;so_get(r)->slotted_record=1;}return r;}
    if(PREFIX("record_exception:")){SORef r=so_record_new(cmd+17,args,n);if(r)so_get(r)->exception_record=1;return r;}
    if(PREFIX("record_slots:")){SORef r=so_record_new(cmd+sizeof("record_slots:")-1,args,n);if(r)so_get(r)->slotted_record=1;return r;}
    if(CMD("record_exception_init")&&n>=2){
        if(!x->exception_record||x->exception_message||!so_text_value(y))return so_err("TypeError","exception record requires one initial string message");
        for(size_t i=2;i<n;i++){SOValue *key=so_get(args[i]);if(!key||key->kind!=PY3_SOBJ_STR||!so_text_value(so_get(so_named(x,key->text))))return so_err("TypeError","exception string fields must be text");}
        SORef t=so_new(PY3_SOBJ_TUPLE);if(!t||!so_add(so_get(t),0,b))return 0;
        x->exception_args=t;x->exception_message=b;return so_new(PY3_SOBJ_NONE);
    }
    if(CMD("raise_exception_value")&&(n==1||n==2)){
        if(n==2&&y->kind!=PY3_SOBJ_EXC&&!y->exception_record&&y->kind!=PY3_SOBJ_NONE)return so_err("TypeError","exception cause must be an exception or None");
        if(x->exception_record)return so_primitive("record_exception_raise",args,n);
        if(x->kind!=PY3_SOBJ_EXC||!x->count)return so_err("TypeError","exceptions must derive from BaseException");
        SORef r=x->items[0].v;SOValue *e=so_get(r);
        if(!e||e->kind!=PY3_SOBJ_ERROR)return so_err("TypeError","invalid exception carrier");
        if(n==2)e->exception_cause=b;
        e->exception_payload=a;
        return r;
    }
    if(CMD("record_exception_raise")&&(n==1||n==2)){
        if(!x->exception_record||!x->exception_message)return so_err("TypeError","raise requires an initialized exception record");
        if(n==2&&y->kind!=PY3_SOBJ_EXC&&!y->exception_record&&y->kind!=PY3_SOBJ_NONE)return so_err("TypeError","exception cause must be an exception or None");
        const char *name=strrchr(x->tag,'.');SORef r=so_err_text(name?name+1:x->tag,so_get(x->exception_message));SOValue *e=so_get(r);if(!e)return 0;
        e->exception_payload=a;if(n==2)x->exception_cause=b;return r;
    }
    if((CMD("exception_base_is:Exception")||CMD("exception_base_is:BaseException"))&&n==1){
        if(x->exception_record)return BOOL(1);
        SOValue *e=x->kind==PY3_SOBJ_EXC&&x->count?so_get(x->items[0].v):NULL;
        return BOOL(e&&e->kind==PY3_SOBJ_ERROR&&(CMD("exception_base_is:BaseException")||strcmp(e->tag,"KeyboardInterrupt")));
    }
    if(PREFIX("record:"))return so_record_new(cmd+7,args,n);
    if(PREFIX("record_mutable:")){SORef r=so_record_new(cmd+15,args,n);if(r)so_get(r)->frozen_record=2;return r;}
    if(PREFIX("record_type_declare:")&&n==2){
        char *end=NULL;long flags=strtol(cmd+20,&end,10);
        if(!end||*end!=':'||flags<1||flags>31||!(flags&3)||(flags&3)==3||y->kind!=PY3_SOBJ_CALLBACK)return 0;
        const char *tag=end+1;if(!so_type_fields(x,tag))return so_err("TypeError","record schema not declared");
        SORef r=so_type_ref(x,tag);SOValue *t=so_get(r);if(!t||t->num)return so_err("RuntimeError","record type already declared");
        if(!so_put_name(t,"__init__",b))return 0;t->num=flags;return so_new(PY3_SOBJ_NONE);
    }
    if(PREFIX("record_type_get:")&&n==1){SORef r=so_type_ref(x,cmd+16);SOValue *t=so_get(r);return t&&t->num?r:so_err("NameError","record class not yet initialized");}
    if(CMD("record_type_callable")&&n==1)return BOOL(x->kind==PY3_SOBJ_TYPE_REF&&x->num!=0);
    if(CMD("record_type_allocate")&&n==1){
        if(x->kind!=PY3_SOBJ_TYPE_REF||!x->num)return so_err("TypeError","not a linked record class");
        SORef r=so_record_new(x->text,NULL,0);SOValue *v=so_get(r);if(!v)return 0;
        v->frozen_record=x->num&3;v->slotted_record=!!(x->num&4);v->exception_record=!!(x->num&8);v->record_pending=1;return r;
    }
    if(PREFIX("record_initialize:")&&n>=2){
        const char *tag=cmd+18;SOValue *schema=so_get(so_type_fields(x,tag));
        if(y->kind!=PY3_SOBJ_OBJECT||!y->record_pending||!y->tag||strcmp(y->tag,tag)||y->count||!schema||(n-2)!=2*schema->count)return so_err("TypeError","invalid record initialization");
        for(size_t i=0;i<schema->count;i++){
            SOValue *k=so_get(args[2+2*i]),*field=so_get(schema->items[i].v);
            if(!k||k->kind!=PY3_SOBJ_STR||!field||!field->text||strcmp(k->text,field->text))return so_err("TypeError","invalid record field order");
        }
        for(size_t i=2;i<n;i+=2)if(!so_add(y,args[i],args[i+1]))return 0;
        y->record_pending=0;return so_new(PY3_SOBJ_NONE);
    }
    if(CMD("record_type_finish")&&n==2){
        if(x->kind!=PY3_SOBJ_OBJECT||x->record_pending||y->kind!=PY3_SOBJ_NONE)return so_err("TypeError","constructor must initialize record and return None");return a;
    }
    if(PREFIX("enum_declare:")&&n>=1)return so_enum_declare(x,cmd+13,args+1,n-1);
    if(PREFIX("enum_type_get:")&&n==1){SORef r=so_type_ref(x,cmd+14);return so_enum_is(so_get(r))?r:so_err("NameError","enum not yet declared");}
    if(PREFIX("enum_member_get:")&&n==1){const char *end=strrchr(cmd+16,':');if(!end)return 0;char *tag=strndup(cmd+16,(size_t)(end-(cmd+16)));if(!tag)return 0;SOValue *t=so_get(so_type_ref(x,tag));free(tag);if(!so_enum_is(t))return so_err("NameError","enum not yet declared");SORef r=so_named(t,end+1);return r?r:so_err("AttributeError","unknown enum member");}
    if(CMD("annotation_ellipsis")&&n==1)return so_annotation_ellipsis(x);
    if(CMD("annotation_typevar")&&n==1){if(!so_text_value(x))return so_err("TypeError","TypeVar name must be str");return so_text(PY3_SOBJ_TYPEVAR,x->text);}
    if(CMD("annotation_generic")&&n>=3)return so_annotation_new(b,args+2,n-2);
    if(CMD("annotation_union")&&n==3)return so_annotation_union(x,b,args[2]);
    if(CMD("annotation_origin")&&n==2){
        SOValue *origin=y->kind==PY3_SOBJ_ANNOTATION&&y->count==2?so_get(y->items[0].v):NULL;
        if(!origin&&y->kind==PY3_SOBJ_TYPE_REF&&!strcmp(y->text,"typing.Mapping"))return so_type_ref(x,"collections.abc.Mapping");
        if(!origin||!strcmp(origin->text,"dataclasses.InitVar"))return so_new(PY3_SOBJ_NONE);
        if(!strcmp(origin->text,"typing.Mapping"))return so_type_ref(x,"collections.abc.Mapping");return y->items[0].v;
    }
    if(CMD("annotation_args")&&n==2){SOValue *origin=y->kind==PY3_SOBJ_ANNOTATION&&y->count==2?so_get(y->items[0].v):NULL;return origin&&strcmp(origin->text,"dataclasses.InitVar")?y->items[1].v:so_new(PY3_SOBJ_TUPLE);}
    if(PREFIX("type_is:")&&n==1)return BOOL(x->kind==PY3_SOBJ_TYPE_REF&&!strcmp(x->text,cmd+8));
    if(CMD("enum_type_is")&&n==1)return BOOL(so_enum_is(x));
    if(CMD("enum_subclass")&&n==1){if(x->kind!=PY3_SOBJ_TYPE_REF)return so_err("TypeError","issubclass requires a type");return BOOL(so_enum_is(x)||!strcmp(x->text,"enum.Enum"));}
    if(CMD("enum_convert")&&n==2)return so_enum_convert(x,b);
    if(CMD("enum_convert_packed")&&n==3){SOValue *kw=so_get(args[2]);if(!y||!(y->kind==PY3_SOBJ_LIST||y->kind==PY3_SOBJ_TUPLE)||y->count!=1||!kw||kw->kind!=PY3_SOBJ_DICT||kw->count)return so_err("TypeError","enum conversion requires one positional argument");return so_enum_convert(x,y->items[0].v);}
    if(PREFIX("type_ref:")&&n==1)return so_type_ref(x,cmd+9);
    if(CMD("type_of")&&n==2){const char *key=so_type_key(y);return key?so_type_ref(x,key):so_err("TypeError","type outside admitted reflection domain");}
    if(CMD("type_instance")&&n==2){
        if(y->kind!=PY3_SOBJ_TYPE_REF)return so_err("TypeError","isinstance requires admitted type descriptor");
        if(!strcmp(y->text,"builtins.object"))return BOOL(1);
        if(!strcmp(y->text,"builtins.type"))return BOOL(so_annotation_class(x));
        if(!strcmp(y->text,"pathlib.Path"))return BOOL(x->kind==PY3_SOBJ_PATH);
        if(!strcmp(y->text,"pathlib.PurePosixPath"))return BOOL(so_lexical_path(x));
        if(!strcmp(y->text,"typing.Mapping")||!strcmp(y->text,"collections.abc.Mapping"))return BOOL(so_isinstance_kind(x,"Mapping"));
        if(!strcmp(y->text,"typing.Any"))return so_err("TypeError","typing.Any cannot be used with isinstance");
        if(!strcmp(y->text,"enum.Enum"))return BOOL(x->kind==PY3_SOBJ_ENUM_MEMBER);
        if(so_enum_is(y))return BOOL(x->kind==PY3_SOBJ_ENUM_MEMBER&&x->tag&&!strcmp(x->tag,y->text));
        if(!strcmp(y->text,"builtins.int")&&x->kind==PY3_SOBJ_BOOL)return BOOL(1);
        if(!strcmp(y->text,"builtins.dict")&&(x->dict_base||x->kind==PY3_SOBJ_DICT))return BOOL(1);
        const char *key=so_type_key(x);return key?BOOL(!strcmp(key,y->text)):so_err("TypeError","instance outside admitted type reflection domain");
    }
    if(CMD("is_dataclass")&&n==1)return BOOL(x->kind==PY3_SOBJ_OBJECT&&x->frozen_record);
    if(CMD("is_dataclass_reflected")&&n==2)return BOOL((y->kind==PY3_SOBJ_TYPE_REF&&so_type_fields(x,y->text)!=0)||(y->kind==PY3_SOBJ_OBJECT&&y->frozen_record));
    if(CMD("dataclass_missing")&&n==1)return so_dataclass_missing(x);
    if(PREFIX("record_fields_declare:")&&n>=1)return so_record_fields_declare(x,cmd+sizeof("record_fields_declare:")-1,args+1,n-1);
    if(PREFIX("record_fields_schema:")&&n>=1)return so_record_fields(x,cmd+sizeof("record_fields_schema:")-1,args+1,n-1);
    if(CMD("record_fields_instance")&&n==2){
        if(y&&y->kind==PY3_SOBJ_TYPE_REF){
            SOValue *schema=so_get(so_type_fields(x,y->text));if(!schema)return so_err("TypeError","fields() requires a dataclass type or instance");
            SORef r=so_new(PY3_SOBJ_TUPLE);SOValue *out=so_get(r);if(!out)return 0;
            for(size_t i=0;i<schema->count;i++)if(!so_add(out,0,schema->items[i].v))return 0;return r;
        }
        if(!y||y->kind!=PY3_SOBJ_OBJECT||!y->frozen_record||!y->tag)return so_err("TypeError","fields() requires a dataclass type or instance");
        if(y->count>SO_MAX_SLOTS)return 0;SORef names[SO_MAX_SLOTS];for(size_t i=0;i<y->count;i++)names[i]=y->items[i].k;
        return so_record_fields(x,y->tag,names,y->count);
    }
    if(CMD("record_asdict")&&n==1)return so_record_asdict(a);
    /* Build constructor keywords from declared fields, not arbitrary instance
     * attributes. Explicit changes win; the live constructor validates extra
     * keywords. Never mutate either input. */
    if(CMD("record_replace_arguments")&&n==3){
        SOValue *changes=so_get(args[2]);
        if(!y||y->kind!=PY3_SOBJ_OBJECT||!y->frozen_record||y->record_pending||y->exception_record||!y->tag)
            return so_err("TypeError","replace() requires an initialized ordinary dataclass instance");
        if(!changes||changes->kind!=PY3_SOBJ_DICT)return so_err("TypeError","replacement keywords must be a dictionary");
        SOValue *type=so_get(so_type_ref(x,y->tag));
        if(!type||!type->num)return so_err("TypeError","record class not initialized");
        if(type->num&16)return so_err("TypeError","replace with InitVar records needs constructor argument linkage");
        SOValue *schema=so_get(so_type_fields(x,y->tag));
        if(!schema||schema->kind!=PY3_SOBJ_TUPLE)return so_err("TypeError","record schema not declared");
        SORef r=so_new(PY3_SOBJ_DICT);SOValue *out=so_get(r);if(!out)return 0;
        for(size_t i=0;i<changes->count;i++){
            SOValue *key=so_get(changes->items[i].k);
            if(!key||key->kind!=PY3_SOBJ_STR)return so_err("TypeError","replacement keywords must be strings");
            if(!so_add(out,changes->items[i].k,changes->items[i].v))return 0;
        }
        for(size_t i=0;i<schema->count;i++){
            SOValue *field=so_get(schema->items[i].v);
            if(!field||field->kind!=PY3_SOBJ_DATACLASS_FIELD||!field->text)return 0;
            if(so_named(out,field->text))continue;
            SORef value=so_named(y,field->text);
            if(!value)return so_err("AttributeError","dataclass field missing from instance");
            if(!so_put_name(out,field->text,value))return 0;
        }
        return r;
    }
    if(CMD("record_replace")&&n>=1)return so_record_replace(x,args+1,n-1);
    if(CMD("record_replace_map")&&n==2&&x->kind==PY3_SOBJ_LIST&&x->count==1&&y->kind==PY3_SOBJ_DICT){
        if(y->count>SO_MAX_SLOTS/2)return so_err("OverflowError","too many replacement fields");SORef changes[SO_MAX_SLOTS];for(size_t i=0;i<y->count;i++){changes[i*2]=y->items[i].k;changes[i*2+1]=y->items[i].v;}
        return so_record_replace(so_get(x->items[0].v),changes,y->count*2);}

    if(PREFIX("record_init_set:")&&n==2&&x->kind==PY3_SOBJ_OBJECT&&x->frozen_record&&so_named(x,cmd+16)){
        if(x->exception_record&&x->exception_message)return so_err("FrozenInstanceError","exception record already initialized");
        return so_put_name(x,cmd+16,b)?so_new(PY3_SOBJ_NONE):0;}
    if((CMD("record_post_init_enter")||CMD("record_post_init_leave"))&&n==2){
        SORef owner=so_module_context(x);if(!owner||y->kind!=PY3_SOBJ_OBJECT||!y->frozen_record)return so_err("TypeError","record post-init scope requires record and task");
        if(CMD("record_post_init_enter")){if(y->post_init_owner)return so_err("RuntimeError","record post-init scope already active");y->post_init_owner=owner;}
        else{if(y->post_init_owner!=owner)return so_err("RuntimeError","record post-init scope owner mismatch");y->post_init_owner=0;}
        return so_new(PY3_SOBJ_NONE);
    }
    if(CMD("record_post_init_set")&&n==4){
        SORef owner=so_module_context(x);if(!owner||y->post_init_owner!=owner)return so_err("FrozenInstanceError","record post-init scope not active for task");
        SORef forwarded[]={b,c,args[3]};return so_primitive("record_init_set_dynamic",forwarded,3);
    }
    if(CMD("record_init_set_dynamic")&&n==3){
        if(x->kind!=PY3_SOBJ_OBJECT||!x->frozen_record||y->kind!=PY3_SOBJ_STR||!so_named(x,y->text))return so_err("AttributeError","initialization requires a declared record field");
        if(x->exception_record&&x->exception_message)return so_err("FrozenInstanceError","exception record already initialized");
        return so_put_name(x,y->text,c)?so_new(PY3_SOBJ_NONE):0;}

    if(CMD("record_default")&&n==1)return so_record_default_ok(x,0)?a:so_err("TypeError","unsupported frozen record default value");
    if(PREFIX("object_mapping:")&&!n){
        /* command: object_mapping:<0|1 hash declaration, or 2 dict subtype>:<class>:<delegated slot>:<slots...> */
        const char *p=cmd+sizeof("object_mapping:")-1;
        if((*p!='0'&&*p!='1'&&*p!='2')||p[1]!=':')return 0;int declared_hash=*p=='1',dict_subtype=*p=='2';p+=2;
        const char *end=strchr(p,':');if(!end||end==p)return 0;
        char *tag=strndup(p,(size_t)(end-p));if(!tag)return 0;
        SORef obj=so_new(PY3_SOBJ_OBJECT);SOValue *v=so_get(obj);
        size_t tag_size=strlen(tag)+1;if(!v||so_bytes+tag_size>SO_MAX_HEAP_BYTES){free(tag);return 0;}
        v->tag=tag;so_bytes+=tag_size;v->mapping_declared_hash=declared_hash;if(dict_subtype){v->dict_base=so_new(PY3_SOBJ_DICT);if(!v->dict_base)return 0;}
        v->mapping_slots=so_new(PY3_SOBJ_TUPLE);SOValue *slots=so_get(v->mapping_slots);if(!slots)return 0;
        p=end+1;while(*p){end=strchr(p,':');size_t size=end?(size_t)(end-p):strlen(p);if(!size||size>200)return 0;
            char name[201];memcpy(name,p,size);name[size]=0;SORef ref=so_text(PY3_SOBJ_STR,name);if(!ref||!so_add(slots,0,ref))return 0;
            if(!end)break;p=end+1;}
        return slots->count?obj:0;
    }
    if(PREFIX("object_slots:")&&!n){
        const char *p=cmd+sizeof("object_slots:")-1,*end=strchr(p,':');if(!end||end==p)return 0;
        size_t size=(size_t)(end-p)+1;if(size>SO_MAX_HEAP_BYTES-so_bytes)return 0;
        SORef obj=so_new(PY3_SOBJ_OBJECT);SOValue *v=so_get(obj);
        if(!v||size>SO_MAX_HEAP_BYTES-so_bytes||!(v->tag=strndup(p,size-1)))return 0;
        so_bytes+=size;v->slotted_record=1;v->ordinary_slots=so_new(PY3_SOBJ_TUPLE);
        SOValue *slots=so_get(v->ordinary_slots);if(!slots)return 0;
        p=end+1;while(*p){end=strchr(p,':');size_t length=end?(size_t)(end-p):strlen(p);if(!length||length>200)return 0;
            char name[201];memcpy(name,p,length);name[length]=0;SORef ref=so_text(PY3_SOBJ_STR,name);if(!ref||!so_add(slots,0,ref))return 0;
            if(!end)break;p=end+1;}
        return obj;
    }
    if(PREFIX("object:")&&!n){SORef r=so_new(PY3_SOBJ_OBJECT);if(r){SOValue *v=so_get(r);size_t k=strlen(cmd+7)+1;if(so_bytes+k>SO_MAX_HEAP_BYTES)return 0;v->tag=strdup(cmd+7);if(!v->tag)return 0;so_bytes+=k;}return r;}
    if(CMD("module")&&n==1&&x->kind==PY3_SOBJ_FRAME)return so_module_context(x);
    if(CMD("task_identity")&&n==1&&x->kind==PY3_SOBJ_FRAME){SORef owner=so_module_context(x);return owner?so_num(PY3_SOBJ_INT,owner):0;}
    if(CMD("global_root")&&n==1){SOValue *root=so_global_frame(x);return root?root->identity:0;}
    if(PREFIX("import_name:")&&n==1){if(x->kind!=PY3_SOBJ_STR)return so_err("TypeError","module name must be a string");return BOOL(!strcmp(x->text,cmd+12));}
    if(CMD("import_missing")&&n==1){if(x->kind!=PY3_SOBJ_STR)return so_err("TypeError","module name must be a string");char msg[1024];snprintf(msg,sizeof(msg),"No module named '%s'",x->text);return so_err("ModuleNotFoundError",msg);}
    if(PREFIX("module_handle:")&&n==1){SOValue *root=so_global_frame(x);if(!root)return 0;SORef prior=so_named(root,cmd);if(prior)return prior;SORef r=so_new(PY3_SOBJ_MODULE);SOValue *v=so_get(r);if(!v)return 0;size_t size=strlen(cmd+14)+1;if(so_bytes+size>SO_MAX_HEAP_BYTES)return 0;v->tag=strdup(cmd+14);if(!v->tag)return 0;so_bytes+=size;return so_add(v,0,root->identity)&&so_put_name(root,cmd,r)?r:0;}
    if(CMD("is_module")&&n==1)return BOOL(x->kind==PY3_SOBJ_MODULE);
    if(PREFIX("module_is:")&&n==1)return BOOL(x->kind==PY3_SOBJ_MODULE&&x->tag&&!strcmp(x->tag,cmd+10));
    if(PREFIX("module_callback:")&&n==1&&x->kind==PY3_SOBJ_MODULE&&x->count){SORef old=so_named(x,cmd);if(old)return old;char call[1024];if(snprintf(call,sizeof(call),"callback:%s",cmd+16)>=(int)sizeof(call))return 0;SORef root=x->items[0].v;SORef cb=so_primitive(call,&root,1);return cb&&so_get(cb)->kind==PY3_SOBJ_CALLBACK&&so_put_name(x,cmd,cb)?cb:0;}
    if(PREFIX("module_init_failed:")&&n==1){SOValue *root=so_global_frame(x);if(!root)return 0;const char *name=cmd+19;size_t k=strlen(name);char marker[1024],handle[1024];if(snprintf(marker,sizeof(marker),"init:%s",name)>=(int)sizeof(marker)||snprintf(handle,sizeof(handle),"module_handle:%s",name)>=(int)sizeof(handle))return 0;for(size_t i=0;i<root->count;){SOValue *key=so_get(root->items[i].k);if(key&&key->kind==PY3_SOBJ_STR&&(!strcmp(key->text,marker)||!strcmp(key->text,handle)||(!strncmp(key->text,name,k)&&key->text[k]=='.'&&!strchr(key->text+k+1,'.'))||(!strncmp(key->text,"__so_record_fields:",19)&&!strncmp(key->text+19,name,k)&&key->text[19+k]=='.'&&!strchr(key->text+20+k,'.'))||(!strncmp(key->text,"__so_type_ref:",14)&&!strncmp(key->text+14,name,k)&&key->text[14+k]=='.'&&!strchr(key->text+15+k,'.')))){memmove(root->items+i,root->items+i+1,(root->count-i-1)*sizeof(SOPair));root->count--;}else i++;}return so_new(PY3_SOBJ_NONE);}
    if(PREFIX("init:")&&n==1&&x->kind==PY3_SOBJ_FRAME){if(so_named(x,cmd))return BOOL(0);SORef flag=BOOL(1);return flag&&so_put_name(x,cmd,flag)?flag:0;}
    if(PREFIX("delete_local:")&&n==1&&x->kind==PY3_SOBJ_FRAME){const char *name=cmd+13;for(size_t i=0;i<x->count;i++){SOValue *key=so_get(x->items[i].k);if(key&&key->kind==PY3_SOBJ_STR&&!strcmp(key->text,name)){memmove(x->items+i,x->items+i+1,(x->count-i-1)*sizeof(SOPair));x->count--;x->version++;return so_new(PY3_SOBJ_NONE);}}return so_err("UnboundLocalError","unbound name");}
    if((PREFIX("del:")||PREFIX("delg:"))&&n==1&&x->kind==PY3_SOBJ_FRAME){int global=cmd[3]=='g';SOValue *f=global?so_global_frame(x):x;if(!f)return 0;const char *name=cmd+(global?5:4);for(size_t i=0;i<f->count;i++){SOValue *key=so_get(f->items[i].k);if(key&&key->kind==PY3_SOBJ_STR&&!strcmp(key->text,name)){memmove(f->items+i,f->items+i+1,(f->count-i-1)*sizeof(SOPair));f->count--;f->version++;break;}}return so_new(PY3_SOBJ_NONE);}
    if((PREFIX("get:")||PREFIX("getg:"))&&n==1&&x->kind==PY3_SOBJ_FRAME){int global=cmd[3]=='g';SOValue *f=global?so_global_frame(x):x;if(!f)return 0;SORef r=so_named(f,cmd+(global?5:4));return r?r:so_err(global?"NameError":"UnboundLocalError","unbound name");}
    if((PREFIX("put:")||PREFIX("putg:"))&&n==2&&x->kind==PY3_SOBJ_FRAME){int global=cmd[3]=='g';SOValue *f=global?so_global_frame(x):x;if(!f)return 0;return so_put_name(f,cmd+(global?5:4),b)?so_new(PY3_SOBJ_NONE):0;}
    if(CMD("attr:pid")&&n==1&&x->kind==PY3_SOBJ_PROCESS_IDENTITY)return so_num(PY3_SOBJ_INT,x->num);
    if(PREFIX("attr:")&&n==1){if(x->kind==PY3_SOBJ_CALLBACK){SORef meta=so_named(x,cmd+5);return meta?meta:so_attr_error(x,cmd+5);}
        if(x->kind==PY3_SOBJ_TYPEVAR&&!strcmp(cmd+5,"__name__"))return so_text(PY3_SOBJ_STR,x->text);
        if(x->kind==PY3_SOBJ_ENUM_MEMBER){if(!strcmp(cmd+5,"name")||!strcmp(cmd+5,"value")){SORef r=so_named(x,cmd+5);if(r)return r;}return so_attr_error(x,cmd+5);}
        if(x->kind==PY3_SOBJ_TYPE_REF){if(so_enum_is(x)){SORef member=so_named(x,cmd+5);if(member)return member;}if(x->num&&!strcmp(cmd+5,"__init__")){SORef init=so_named(x,"__init__");return init?init:so_err("AttributeError","missing initializer");}if(!strcmp(cmd+5,"__name__")){const char *dot=strrchr(x->text,'.');return so_text(PY3_SOBJ_STR,dot?dot+1:x->text);}return so_attr_error(x,cmd+5);}
        if(x->kind==PY3_SOBJ_DATACLASS_FIELD){if(!strcmp(cmd+5,"name"))return so_text(PY3_SOBJ_STR,x->text);SORef meta=so_named(x,cmd+5);if(meta)return meta;return so_attr_error(x,cmd+5);}if(x->kind==PY3_SOBJ_TLS_CONTEXT)return so_tls_attr(x,cmd+5);if(x->kind==PY3_SOBJ_UUID)return so_uuid_attr(x,cmd+5);
        if(x->kind==PY3_SOBJ_EXC&&x->count){SOValue *e=so_get(x->items[0].v);if(!strcmp(cmd+5,"__cause__"))return e->exception_cause?e->exception_cause:so_new(PY3_SOBJ_NONE);SORef r=so_named(e,cmd+5);if(r)return r;}
        if(x->exception_record){if(!strcmp(cmd+5,"args"))return x->exception_args?x->exception_args:so_err("RuntimeError","exception record not initialized");if(!strcmp(cmd+5,"__cause__"))return x->exception_cause?x->exception_cause:so_new(PY3_SOBJ_NONE);}
        if(x->kind==PY3_SOBJ_OBJECT||x->kind==PY3_SOBJ_STAT){SORef r=so_named(x,cmd+5);return r?r:so_attr_error(x,cmd+5);}
        if(x->kind==PY3_SOBJ_FILE&&!strcmp(cmd+5,"name"))return x->file_descriptor_name?so_num(PY3_SOBJ_INT,strtol(x->text,NULL,10)):so_text(PY3_SOBJ_STR,x->text);
        if(x->kind==PY3_SOBJ_FILE&&!strcmp(cmd+5,"closed"))return BOOL(!x->file);
        if(so_lexical_path(x)&&!strcmp(cmd+5,"parts"))return so_path_parts(x);
        if(so_lexical_path(x)&&!strcmp(cmd+5,"parent"))return so_path_op(27,a,0);
        if(so_lexical_path(x)&&!strcmp(cmd+5,"parents"))return so_path_parents(a);
        if(so_lexical_path(x)&&!strcmp(cmd+5,"name"))return so_path_op(33,a,0);return so_attr_error(x,cmd+5);}
    if(PREFIX("attrset:")&&n==2&&x->kind==PY3_SOBJ_ENUM_MEMBER)return so_err("AttributeError","enum members are immutable");
    if(PREFIX("attrset:")&&n==2&&x->kind==PY3_SOBJ_TYPE_REF){if(x->num&&!strcmp(cmd+8,"__init__")&&y->kind==PY3_SOBJ_CALLBACK)return so_put_name(x,"__init__",b)?so_new(PY3_SOBJ_NONE):0;return so_err("AttributeError","type attribute mutation outside admitted constructor domain");}
    if(PREFIX("attrset:")&&n==2&&x->kind==PY3_SOBJ_TLS_CONTEXT)return so_tls_attrset(x,cmd+8,y);
    if(PREFIX("attrset:")&&n==2&&x->kind==PY3_SOBJ_DATACLASS_FIELD)return so_err("AttributeError","dataclass field mutation not admitted");
    if(PREFIX("attrset:")&&n==2&&x->kind==PY3_SOBJ_STAT)return so_err("AttributeError","stat_result is immutable");
    if(PREFIX("attrset:")&&n==2&&x->kind==PY3_SOBJ_UUID)return so_err("AttributeError","UUID objects are immutable");
    if(PREFIX("attrset:")&&n==2&&x->kind==PY3_SOBJ_OBJECT&&x->ordinary_slots){
        SOValue *slots=so_get(x->ordinary_slots);const char *name=cmd+8;
        for(size_t i=0;slots&&i<slots->count;i++){SOValue *slot=so_get(slots->items[i].v);if(slot&&!strcmp(name,slot->text))return so_put_name(x,name,b)?so_new(PY3_SOBJ_NONE):0;}
        return so_err("AttributeError","unknown ordinary slot");
    }
    if(PREFIX("attrset:")&&n==2&&x->kind==PY3_SOBJ_OBJECT&&x->mapping_slots){
        SOValue *slots=so_get(x->mapping_slots);const char *name=cmd+8;size_t i=0;
        for(;slots&&i<slots->count;i++){SOValue *slot=so_get(slots->items[i].v);if(slot&&!strcmp(name,slot->text))break;}
        if(!slots||i==slots->count)return so_err("AttributeError","unknown Mapping slot");
        if(i==0&&x->dict_base){if(y->kind!=PY3_SOBJ_TUPLE&&y->kind!=PY3_SOBJ_LIST)return so_err("TypeError","dict subtype iteration slot requires sequence");}
        if(i==0&&!x->dict_base){
            if(so_mapping_storage(x))return so_err("AttributeError","Mapping backing replacement outside admitted domain");
            if(y->kind!=PY3_SOBJ_DICT&&y->kind!=PY3_SOBJ_MAPPING_PROXY)return so_err("TypeError","Mapping backing requires native dict or mappingproxy");
        }
        return so_put_name(x,name,b)?so_new(PY3_SOBJ_NONE):0;
    }
    if(PREFIX("attrset:")&&n==2&&x->kind==PY3_SOBJ_EXC&&x->count){SOValue *e=so_get(x->items[0].v);const char *name=cmd+8;if(!e||e->kind!=PY3_SOBJ_ERROR||!strcmp(name,"args")||!strncmp(name,"__",2))return so_err("AttributeError","exception attribute outside ordinary domain");return so_put_name(e,name,b)?so_new(PY3_SOBJ_NONE):0;}
    if(PREFIX("attrset:")&&n==2&&x->kind==PY3_SOBJ_OBJECT){if(x->frozen_record==1){char msg[1024];if(snprintf(msg,sizeof(msg),"cannot assign to field '%s'",cmd+8)>=(int)sizeof(msg))return 0;return so_err("FrozenInstanceError",msg);}if(x->frozen_record==2&&!so_named(x,cmd+8))return 0;return so_put_name(x,cmd+8,b)?so_new(PY3_SOBJ_NONE):0;}
    if(PREFIX("isclass:")&&n==1)return BOOL(x->kind==PY3_SOBJ_OBJECT&&x->tag&&!strcmp(x->tag,cmd+8));
    /* Native source trace: innermost statement per execution frame. Keep
     * bounded location strings, never references to live execution frames. */
    if(PREFIX("trace_at:")&&n==2&&x->kind==PY3_SOBJ_ERROR&&y->kind==PY3_SOBJ_FRAME){
        if(x->exception_trace_frame==b)return a;
        x->exception_trace_frame=b;
        if(x->exception_trace_truncated)return a;
        if(!x->exception_trace)x->exception_trace=so_new(PY3_SOBJ_LIST);
        SOValue *trace=so_get(x->exception_trace);
        if(!trace||trace->count>=64){x->exception_trace_truncated=1;return a;}
        SORef site=so_text(PY3_SOBJ_STR,cmd+9);
        if(!site||!so_add(trace,0,site))x->exception_trace_truncated=1;
        return a;
    }
    if(CMD("trace_format")&&n==1&&x->kind==PY3_SOBJ_ERROR){
        SOBuf out={0};SORef result=0;SOValue *trace=so_get(x->exception_trace);
        if(!so_bs(&out,"Native traceback (recorded source statements, most recent call last):\n"))goto trace_done;
        if(x->exception_trace_truncated&&!so_bs(&out,"  [outer frames omitted]\n"))goto trace_done;
        if(trace)for(size_t i=trace->count;i>0;i--){SOValue *site=so_get(trace->items[i-1].v);if(!site||!so_bs(&out,"  ")||!so_bs(&out,site->text)||!so_bs(&out,"\n"))goto trace_done;}
        if(!so_bs(&out,x->tag)||!so_bs(&out,": ")||!so_buf(&out,x->text,so_message_size(x))||!so_bs(&out,"\n"))goto trace_done;
        result=so_text_span(out.p,out.n);
        trace_done:free(out.p);return result;
    }
    if(CMD("catch")&&n==1&&x->kind==PY3_SOBJ_ERROR){if(x->exception_payload)return x->exception_payload;SORef r=so_message_new(PY3_SOBJ_EXC,x->text,so_message_size(x));return r&&so_add(so_get(r),0,a)?r:0;}
    if((PREFIX("source_error:")||PREFIX("source_error_from:")||PREFIX("source_error_value:"))&&n>=1){
        int cause=PREFIX("source_error_from:");size_t end=n-(size_t)cause;
        if(!end||(end-1)%2)return 0;
        if(cause&&so_get(args[n-1])->kind!=PY3_SOBJ_EXC&&!so_get(args[n-1])->exception_record&&so_get(args[n-1])->kind!=PY3_SOBJ_NONE)return so_err("TypeError","exception cause must be an exception or None");
        SORef msg=so_str(a,0);SOValue *m=so_get(msg);if(!so_text_value(m))return 0;
        SORef r=so_err_text(cmd+(cause?18:PREFIX("source_error_value:")?19:13),m);SOValue *e=so_get(r);if(!e)return 0;
        for(size_t i=1;i<end;i+=2){SOValue *k=so_get(args[i]);if(!k||k->kind!=PY3_SOBJ_STR||!so_add(e,args[i],args[i+1]))return 0;}
        if(cause)e->exception_cause=args[n-1];return PREFIX("source_error_value:")?so_primitive("catch",&r,1):r;
    }
    if(PREFIX("error_from:")&&n==2&&so_text_value(x)){if(y->kind!=PY3_SOBJ_EXC&&!y->exception_record&&y->kind!=PY3_SOBJ_NONE)return so_err("TypeError","exception cause must be an exception or None");SORef r=so_err_text(cmd+11,x);if(r)so_get(r)->exception_cause=b;return r;}
    if(PREFIX("error:")&&n==1&&so_text_value(x))return so_err_text(cmd+6,x);
    if(PREFIX("erris:")&&n==1&&x->kind==PY3_SOBJ_ERROR){const char *k=cmd+6;return BOOL(!strcmp(k,x->tag)||(!strcmp(k,"SubprocessError")&&(!strcmp(x->tag,"TimeoutExpired")||!strcmp(x->tag,"CalledProcessError")))||(!strcmp(k,"SQLiteError")&&!strncmp(x->tag,"SQLite",6))||(!strcmp(k,"SQLiteDatabaseError")&&(!strcmp(x->tag,"SQLiteOperationalError")||!strcmp(x->tag,"SQLiteIntegrityError")||!strcmp(x->tag,"SQLiteProgrammingError")))||(!strcmp(k,"Exception")&&strcmp(x->tag,"KeyboardInterrupt"))||!strcmp(k,"BaseException")||(!strcmp(k,"ConnectionClosed")&&(!strcmp(x->tag,"ConnectionClosedOK")||!strcmp(x->tag,"ConnectionClosedError")))||(!strcmp(k,"ImportError")&&!strcmp(x->tag,"ModuleNotFoundError"))||(!strcmp(k,"ArithmeticError")&&(!strcmp(x->tag,"ZeroDivisionError")||!strcmp(x->tag,"OverflowError")||!strcmp(x->tag,"FloatingPointError")||!strcmp(x->tag,"InvalidOperation")))||(!strcmp(k,"LookupError")&&(!strcmp(x->tag,"KeyError")||!strcmp(x->tag,"IndexError")))||(!strcmp(k,"NameError")&&!strcmp(x->tag,"UnboundLocalError"))||(!strcmp(k,"AttributeError")&&!strcmp(x->tag,"FrozenInstanceError"))||(!strcmp(k,"ValueError")&&(!strcmp(x->tag,"JSONDecodeError")||!strcmp(x->tag,"BinasciiError")||(!strcmp(x->tag,"UnicodeDecodeError")||!strcmp(x->tag,"UnicodeEncodeError"))))||(!strcmp(k,"UnicodeError")&&(!strcmp(x->tag,"UnicodeDecodeError")||!strcmp(x->tag,"UnicodeEncodeError")))||(!strcmp(k,"URLError")&&!strcmp(x->tag,"HTTPError"))||(!strcmp(k,"OSError")&&(!strcmp(x->tag,"SSLError")||!strcmp(x->tag,"URLError")||!strcmp(x->tag,"HTTPError")||!strcmp(x->tag,"FileNotFoundError")||!strcmp(x->tag,"FileExistsError")||!strcmp(x->tag,"PermissionError")||!strcmp(x->tag,"NotADirectoryError")||!strcmp(x->tag,"IsADirectoryError")||!strcmp(x->tag,"TimeoutError")||!strcmp(x->tag,"ConnectionError")||!strcmp(x->tag,"BlockingIOError")||!strcmp(x->tag,"InterruptedError")||!strcmp(x->tag,"BrokenPipeError")||!strcmp(x->tag,"ConnectionResetError")||!strcmp(x->tag,"ConnectionAbortedError")||!strcmp(x->tag,"ConnectionRefusedError")))||(!strcmp(k,"ConnectionError")&&(!strcmp(x->tag,"BrokenPipeError")||!strcmp(x->tag,"ConnectionResetError")||!strcmp(x->tag,"ConnectionAbortedError")||!strcmp(x->tag,"ConnectionRefusedError"))));}
    if(CMD("protocol_repr_result")&&n==1)return so_text_value(x)?a:so_err("TypeError","__repr__ returned non-string");
    if(CMD("protocol_hash_result")&&n==1){if(!so_integer(x))return so_err("TypeError","__hash__ returned non-int");if(x->kind==PY3_SOBJ_INT&&x->num!=-1)return a;long long h;return so_builtin_hash(x,0,&h)?so_num(PY3_SOBJ_INT,h):so_err("TypeError","unsupported hash result");}
    if(CMD("hash")&&n==1){long long h;return so_builtin_hash(x,0,&h)?so_num(PY3_SOBJ_INT,h):so_err("TypeError","hash outside admitted native value domain");}
    if((CMD("repr")||CMD("str"))&&n==1&&(x->kind==PY3_SOBJ_DICT||x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE)){
        SOBuf buf={0};SORef ancestors[64];int ok=so_container_repr(&buf,a,ancestors,0);SORef r=ok?so_text_span(buf.p,buf.n):so_err("TypeError","container representation outside admitted native domain");free(buf.p);return r;
    }
    if(CMD("repr")&&n==1)return so_str(a,1);
    if(CMD("str")&&n==1)return so_str(a,0);
    if(CMD("truth")&&n==1)return BOOL(so_truth(x));
    if(CMD("not")&&n==1)return BOOL(!so_truth(x));
    if(CMD("isnone")&&n==1)return BOOL(x->kind==PY3_SOBJ_NONE);
    if(CMD("is_thread")&&n==1)return BOOL(x->kind==PY3_SOBJ_THREAD);
    if(CMD("is_ws_connection")&&n==1)return BOOL(x->kind==PY3_SOBJ_WS_CONNECTION);
    if(CMD("is_ws_server")&&n==1)return BOOL(x->kind==PY3_SOBJ_WS_SERVER);
    if(CMD("is_file_handle")&&n==1)return BOOL(x->kind==PY3_SOBJ_FILE);
    if(PREFIX("method_error:")&&n==1)return so_attr_error(x,cmd+13);
    if(PREFIX("isexact:")&&n==1){const char *k=cmd+8;return BOOL((!strcmp(k,"int")&&(x->kind==PY3_SOBJ_INT||x->kind==PY3_SOBJ_BIGINT))||(!strcmp(k,"bool")&&x->kind==PY3_SOBJ_BOOL)||(!strcmp(k,"str")&&so_text_value(x))||(!strcmp(k,"dict")&&x->kind==PY3_SOBJ_DICT)||(!strcmp(k,"list")&&x->kind==PY3_SOBJ_LIST)||(!strcmp(k,"tuple")&&x->kind==PY3_SOBJ_TUPLE)||(!strcmp(k,"set")&&x->kind==PY3_SOBJ_SET));}
    if(PREFIX("isinstance:")&&n==1)return BOOL(so_isinstance_kind(x,cmd+11));
    if((PREFIX("isinstance_any:")||PREFIX("exception_is:"))&&n==1){
        int ex=PREFIX("exception_is:");const char *p=cmd+(ex?13:15);SOValue *err=ex&&x->kind==PY3_SOBJ_EXC&&x->count?so_get(x->items[0].v):NULL;
        while(*p){const char *end=strchr(p,',');size_t k=end?(size_t)(end-p):strlen(p);char name[256];if(!k||k>=sizeof name)return 0;memcpy(name,p,k);name[k]=0;
            if(ex){if(err&&err->kind==PY3_SOBJ_ERROR){char check[280];snprintf(check,sizeof check,"erris:%s",name);SORef ref=err->identity;SOValue *match=so_get(so_primitive(check,&ref,1));if(!match)return 0;if(so_truth(match))return BOOL(1);}else if(x->exception_record&&x->tag){const char *shortname=strrchr(x->tag,'.');if(!strcmp(shortname?shortname+1:x->tag,name))return BOOL(1);}}else if(so_isinstance_kind(x,name))return BOOL(1);if(!end)break;p=end+1;}
        return BOOL(0);}

    if(CMD("is")&&n==2){if(a==b)return BOOL(1);if(x->kind==PY3_SOBJ_ANNOTATION||y->kind==PY3_SOBJ_ANNOTATION||x->kind==PY3_SOBJ_TYPEVAR||y->kind==PY3_SOBJ_TYPEVAR||x->kind==PY3_SOBJ_ELLIPSIS||y->kind==PY3_SOBJ_ELLIPSIS||x->kind==PY3_SOBJ_ENUM_MEMBER||y->kind==PY3_SOBJ_ENUM_MEMBER||x->kind==PY3_SOBJ_TYPE_REF||y->kind==PY3_SOBJ_TYPE_REF||x->kind==PY3_SOBJ_MAPPING_PROXY||y->kind==PY3_SOBJ_MAPPING_PROXY)return BOOL(0);if(x->kind==PY3_SOBJ_DATACLASS_MISSING||y->kind==PY3_SOBJ_DATACLASS_MISSING||x->kind==PY3_SOBJ_DATACLASS_FIELD||y->kind==PY3_SOBJ_DATACLASS_FIELD||x->kind==PY3_SOBJ_BOUNDED_SEMAPHORE||y->kind==PY3_SOBJ_BOUNDED_SEMAPHORE)return BOOL(0);if((x->kind==PY3_SOBJ_OBJECT&&x->tag&&!strcmp(x->tag,"builtins.object"))||(y->kind==PY3_SOBJ_OBJECT&&y->tag&&!strcmp(y->tag,"builtins.object")))return BOOL(0);if(x->kind==PY3_SOBJ_NONE||y->kind==PY3_SOBJ_NONE)return BOOL(x->kind==y->kind);if(x->kind==PY3_SOBJ_BOOL||y->kind==PY3_SOBJ_BOOL)return BOOL(x->kind==y->kind&&x->num==y->num);if(so_is_container(x)||x->kind==PY3_SOBJ_OBJECT||x->kind==PY3_SOBJ_LOCK||x->kind==PY3_SOBJ_QUEUE||x->kind==PY3_SOBJ_PARSER||x->kind==PY3_SOBJ_EVENT||x->kind==PY3_SOBJ_CONDITION||x->kind==PY3_SOBJ_THREAD||x->kind==PY3_SOBJ_KEY||x->kind==PY3_SOBJ_CALLBACK||x->kind==PY3_SOBJ_GENERATOR||x->kind==PY3_SOBJ_REGEX||x->kind==PY3_SOBJ_MATCH||x->kind==PY3_SOBJ_MODULE||x->kind==PY3_SOBJ_ITER||x->kind==PY3_SOBJ_WS_CONNECTION||x->kind==PY3_SOBJ_WS_SERVER||x->kind==PY3_SOBJ_TCP_SOCKET||x->kind==PY3_SOBJ_FILE)return BOOL(a==b);return 0;}
    if((CMD("eq")||CMD("ne"))&&n==2){if(x->frozen_record||y->frozen_record){int eq=so_record_equal(a,b,0);return eq<0?0:BOOL(eq==CMD("eq"));}if(so_is_container(x)||so_is_container(y)){int eq=so_record_equal(a,b,0);return eq<0?0:BOOL(eq==CMD("eq"));}return BOOL(so_eq(a,b)==CMD("eq"));}
    if((CMD("lt")||CMD("le")||CMD("gt")||CMD("ge"))&&n==2){if(so_real_kind(x)||so_real_kind(y)){
        if(x->kind==PY3_SOBJ_COMPLEX||y->kind==PY3_SOBJ_COMPLEX)return 0;
        double a,b,c,d;if(!so_real_parts(x,&a,&b)||!so_real_parts(y,&c,&d))return 0;
        if(so_integer(x)&&!so_real_equal_integer(a,x)||so_integer(y)&&!so_real_equal_integer(c,y))return 0;
        return BOOL(CMD("lt")?a<c:CMD("le")?a<=c:CMD("gt")?a>c:a>=c);}
        int cmp;if(so_is_number(x)&&so_is_number(y))cmp=x->num<y->num?-1:x->num>y->num;else if(so_is_text(x)&&so_is_text(y))cmp=strcmp(x->text,y->text);else return so_err("TypeError","unsupported comparison");return BOOL(CMD("lt")?cmp<0:CMD("le")?cmp<=0:CMD("gt")?cmp>0:cmp>=0);}
    if(CMD("mod")&&n==2&&x->kind==PY3_SOBJ_STR){
        /* Bounded old-style %s/%d/%% formatting; unsupported format directives
         * are refused, never passed to printf as an unchecked format. */
        SOBuf out={0};const char *fmt=x->text;size_t i=0,count=y->kind==PY3_SOBJ_TUPLE?y->count:1;SORef r=0;
        for(;*fmt;fmt++){if(*fmt!='%'){if(!so_bc(&out,*fmt))goto format_done;continue;}
            fmt++;if(*fmt=='%'){if(!so_bc(&out,'%'))goto format_done;continue;}
            if((*fmt!='s'&&*fmt!='d')||i>=count){r=so_err("TypeError","unsupported native percent-format directive or argument count");goto format_done;}
            SORef arg=y->kind==PY3_SOBJ_TUPLE?y->items[i].v:b;i++;
            SOValue *av=so_get(arg);if(*fmt=='d'&&!so_integer(av)){r=so_err("TypeError","native %d requires integer");goto format_done;}
            SOValue *part=so_get(so_str(*fmt=='d'&&av->kind==PY3_SOBJ_BOOL?so_num(PY3_SOBJ_INT,av->num):arg,0));
            if(!so_text_value(part)||!so_buf(&out,part->text,so_text_size(part)))goto format_done;
        }
        r=i==count?so_text_span(out.p?out.p:"",out.n):so_err("TypeError","not all arguments converted during string formatting");
        format_done:free(out.p);return r;
    }
    /* Binary sequence repetition uses explicit lengths, including embedded NUL.
     * native_int:mul delegates here when either operand is non-integer. */
    if(CMD("mul")&&n==2&&(so_binary(x)||so_binary(y))){
        SOValue *seq=so_binary(x)?x:y,*times=seq==x?y:x;
        if(!so_integer(times))return so_err("TypeError","binary repetition requires an integer");
        if(times->kind==PY3_SOBJ_BIGINT)return so_err("OverflowError","repetition count exceeds native index domain");
        long long k=times->num;size_t len=(size_t)seq->num,size=0;
        if(k>0&&len){
            if((unsigned long long)k>SO_MAX_TEXT/len)return so_err("OverflowError","binary repetition exceeds native domain");
            size=len*(size_t)k;
        }
        if(size&&seq->kind==PY3_SOBJ_BYTES&&k==1)return seq->identity;
        /* Repeat by doubling the initialized prefix; never read a C string. */
        char *buf=malloc(size?size:1);if(!buf)return 0;
        if(size){memcpy(buf,seq->text,len);for(size_t done=len;done<size;){
            size_t copy=done<size-done?done:size-done;memcpy(buf+done,buf,copy);done+=copy;
        }}
        SORef r=so_bytes_new(buf,size);free(buf);SOValue *out=so_get(r);
        if(out&&seq->kind==PY3_SOBJ_BYTEARRAY){out->kind=PY3_SOBJ_BYTEARRAY;out->binary_capacity=size;}
        return r;
    }
    /* Python list/tuple repetition is shallow: copy handles, not objects.
     * Admit either operand order, retaining the arena's existing slot bound. */
    if(CMD("mul")&&n==2){
        SOValue *seq=NULL,*times=NULL;
        if(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE){seq=x;times=y;}
        else if(y->kind==PY3_SOBJ_LIST||y->kind==PY3_SOBJ_TUPLE){seq=y;times=x;}
        if(seq){
            if(!so_integer(times))return so_err("TypeError","sequence repetition requires an integer");
            if(times->kind==PY3_SOBJ_BIGINT)return so_err("OverflowError","repetition count exceeds native index domain");
            long long k=times->num;
            if(k>0&&seq->count&&(unsigned long long)k>SO_MAX_SLOTS/seq->count)
                return so_err("OverflowError","sequence repetition exceeds native slot bound");
            if(seq->kind==PY3_SOBJ_TUPLE&&(k==1||!seq->count))return seq->identity;
            SORef r=so_new(seq->kind);SOValue *out=so_get(r);if(!out)return 0;
            if(k<=0||!seq->count)return r;
            for(long long i=0;i<k;i++)for(size_t j=0;j<seq->count;j++)
                if(!so_add(out,0,seq->items[j].v))return 0;
            return r;
        }
    }
    if((CMD("add")||CMD("sub")||CMD("mul"))&&n==2){if(so_real_kind(x)||so_real_kind(y))return so_real_arithmetic(cmd,x,y);if(so_is_number(x)&&so_is_number(y)){long long v;int bad=CMD("add")?__builtin_add_overflow(x->num,y->num,&v):CMD("sub")?__builtin_sub_overflow(x->num,y->num,&v):__builtin_mul_overflow(x->num,y->num,&v);return bad?0:so_num(PY3_SOBJ_INT,v);}
        if(CMD("mul")&&so_is_text(x)&&so_is_number(y)){size_t size=strlen(x->text);long long k=y->num;if(k<=0||!size)return so_text(PY3_SOBJ_STR,"");if((unsigned long long)k>SO_MAX_TEXT/size)return 0;char *buf=malloc(size*(size_t)k+1);if(!buf)return 0;for(long long i=0;i<k;i++)memcpy(buf+i*size,x->text,size);buf[size*k]=0;SORef r=so_text(PY3_SOBJ_STR,buf);free(buf);return r;}
        if(CMD("add")&&so_text_value(x)&&so_text_value(y)){SOBuf buf={0};SORef r=so_buf(&buf,x->text,so_text_size(x))&&so_buf(&buf,y->text,so_text_size(y))?so_text_span(buf.p?buf.p:"",buf.n):0;free(buf.p);return r;}
        /* Sequence concatenation: list+list and tuple+tuple only, shallow. */
        if(CMD("add")&&x->kind==y->kind&&(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE)){
            if(x->count+y->count>SO_MAX_SLOTS)return so_err("OverflowError","sequence concatenation exceeds native slot bound");
            SORef r=so_new(x->kind);SOValue *out=so_get(r);if(!out)return 0;
            for(size_t i=0;i<x->count;i++)if(!so_add(out,0,x->items[i].v))return 0;
            for(size_t i=0;i<y->count;i++)if(!so_add(out,0,y->items[i].v))return 0;
            return r;
        }
        /* Binary concatenation with bytearray on either side; the result
         * kind follows the left operand, as in CPython. */
        if(CMD("add")&&so_binary(x)&&so_binary(y)){
            size_t n=(size_t)x->num,m=(size_t)y->num;
            if(n+m>SO_MAX_TEXT)return so_err("OverflowError","binary concatenation exceeds native domain");
            char *buf=malloc(n+m+1);if(!buf)return 0;memcpy(buf,x->text,n);memcpy(buf+n,y->text,m);
            SORef r=so_bytes_new(buf,n+m);free(buf);SOValue *out=so_get(r);
            if(out&&x->kind==PY3_SOBJ_BYTEARRAY){out->kind=PY3_SOBJ_BYTEARRAY;out->binary_capacity=n+m;}
            return r;
        }
        /* Set difference keeps the left operand's kind. */
        if(CMD("sub")&&so_set_kind(x)&&so_set_kind(y)){
            SORef r=so_new(x->kind);SOValue *out=so_get(r);if(!out)return 0;
            for(size_t i=0;i<x->count;i++)if(!so_lookup(y,x->items[i].k)&&!so_add(out,x->items[i].k,x->items[i].v))return 0;
            return r;
        }
        {char message[256];const char *xn=so_type_key(x),*yn=so_type_key(y);
         snprintf(message,sizeof message,"unsupported operands for %s: %s and %s",cmd,xn?xn:"object",yn?yn:"object");
         return so_err("TypeError",message);}}
    /* Numeric abs: no lossy integer conversion or signed-minimum overflow. */
    if(CMD("abs")&&n==1){
        if(so_integer(x)){
            if(x->kind==PY3_SOBJ_BOOL)return so_num(PY3_SOBJ_INT,x->num);
            char small[32];const char *p=so_order_integer_text(x,small);
            return *p=='-'?so_exact_int(p+1):a;
        }
        if(x&&x->kind==PY3_SOBJ_FLOAT)return so_real_new(PY3_SOBJ_FLOAT,fabs(x->real),0);
        if(x&&x->kind==PY3_SOBJ_COMPLEX){
            double magnitude=hypot(x->real,x->imag);
            return isfinite(magnitude)?so_real_new(PY3_SOBJ_FLOAT,magnitude,0):so_err("OverflowError","absolute value too large");
        }
        return so_err("TypeError","bad operand type for abs");
    }
    if(CMD("ord")&&n==1){
        if(!so_is_text(x)||!x->text||!*x->text)return so_err("TypeError","ord() expected a character");
        const unsigned char *u=(const unsigned char*)x->text;unsigned long cp;int len;
        if(*u<0x80){cp=*u;len=1;}else if((*u&0xE0)==0xC0){cp=*u&0x1F;len=2;}else if((*u&0xF0)==0xE0){cp=*u&0x0F;len=3;}else if((*u&0xF8)==0xF0){cp=*u&0x07;len=4;}else return so_err("TypeError","ord() invalid utf8");
        for(int i=1;i<len;i++){if((u[i]&0xC0)!=0x80)return so_err("TypeError","ord() invalid utf8");cp=(cp<<6)|(u[i]&0x3F);}
        if(u[len])return so_err("TypeError","ord() expected a character");
        return so_num(PY3_SOBJ_INT,(long long)cp);
    }
    if(CMD("neg")&&n==1&&so_real_kind(x))return so_real_new(x->kind,-x->real,x->kind==PY3_SOBJ_COMPLEX?-x->imag:0);
    if(CMD("neg")&&n==1&&so_is_number(x))return x->num==LLONG_MIN?0:so_num(PY3_SOBJ_INT,-x->num);
    if((CMD("max")||CMD("min"))&&n==2){int cmp;if(!so_numeric_extrema_order(x,y,&cmp))return so_err("TypeError","min/max operands outside native ordering domain");return (CMD("max")?cmp>=0:cmp<=0)?a:b;}
    if(CMD("len")&&n==1){if(so_is_text(x))return so_num(PY3_SOBJ_INT,(long long)strlen(x->text));if(so_is_container(x))return so_num(PY3_SOBJ_INT,(long long)x->count);if(x->kind==PY3_SOBJ_VIEW)return so_num(PY3_SOBJ_INT,(long long)so_get((SORef)x->num)->count);return so_err("TypeError","object has no length");}
    if(CMD("str_replace")&&n==3&&so_is_text(x)&&so_is_text(y)&&so_is_text(z)){
        if(!*y->text)return so_err("ValueError","empty replacement needle outside native subset");
        SOBuf out={0};const char *p=x->text,*hit;size_t needle=strlen(y->text);int good=1;
        while((hit=strstr(p,y->text))){for(;p<hit;p++)if(!so_bc(&out,*p)){good=0;break;}if(!good||!so_bs(&out,z->text)){good=0;break;}p=hit+needle;}
        SORef r=good&&so_bs(&out,p)?so_text(PY3_SOBJ_STR,out.p?out.p:""):0;free(out.p);return r;}
    if((CMD("lower")||CMD("upper"))&&n==1&&so_is_text(x)){char *t=strdup(x->text);if(!t)return 0;for(char *p=t;*p;p++){if(CMD("lower")&&*p>='A'&&*p<='Z')*p+=32;else if(CMD("upper")&&*p>='a'&&*p<='z')*p-=32;}SORef r=so_text(PY3_SOBJ_STR,t);free(t);return r;}
    if((CMD("startswith")||CMD("endswith"))&&n==2&&so_is_text(x)&&so_is_text(y)){size_t i=strlen(x->text),j=strlen(y->text);return BOOL(i>=j&&!memcmp(x->text+(CMD("endswith")?i-j:0),y->text,j));}
    if(CMD("slice")&&n==4&&(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE||so_binary(x)||so_is_text(x))){
        SOValue *step=so_get(args[3]);if(!step||(step->kind!=PY3_SOBJ_NONE&&!so_is_number(step)))return 0;
        long long k=step->kind==PY3_SOBJ_NONE?1:step->num;if(!k)return so_err("ValueError","slice step cannot be zero");
        int binary=so_binary(x);long long size=binary?x->num:so_is_text(x)?(long long)strlen(x->text):(long long)x->count;
        if((y->kind!=PY3_SOBJ_NONE&&!so_is_number(y))||(z->kind!=PY3_SOBJ_NONE&&!so_is_number(z)))return 0;
        long long lo=y->kind==PY3_SOBJ_NONE?(k>0?0:size-1):y->num,hi=z->kind==PY3_SOBJ_NONE?(k>0?size:-1):z->num;
        if(y->kind!=PY3_SOBJ_NONE&&lo<0)lo+=size;if(z->kind!=PY3_SOBJ_NONE&&hi<0)hi+=size;
        long long floor=k>0?0:-1,ceil=k>0?size:size-1;
        if(lo<floor)lo=floor;if(lo>ceil)lo=ceil;if(hi<floor)hi=floor;if(hi>ceil)hi=ceil;
        SORef r=so_is_text(x)||binary?0:so_new(x->kind);SOValue *v=so_get(r);SOBuf out={0};
        for(long long i=lo;k>0?i<hi:i>hi;){if(so_is_text(x)||binary){if(!so_bc(&out,x->text[i])){free(out.p);return 0;}}else if(!v||!so_add(v,0,x->items[i].v))return 0;
            if(__builtin_add_overflow(i,k,&i))break;}
        if(so_is_text(x)||binary){r=binary?so_bytes_new(out.p?out.p:"",out.n):so_text(PY3_SOBJ_STR,out.p?out.p:"");free(out.p);if(r&&binary&&x->kind==PY3_SOBJ_BYTEARRAY){SOValue *b=so_get(r);b->kind=PY3_SOBJ_BYTEARRAY;b->binary_capacity=(size_t)b->num;}}return r;}
    if(CMD("range")&&n>=1&&n<=3&&so_is_number(x)&&(n<2||so_is_number(y))&&(n<3||so_is_number(z))){
        long long start=n==1?0:x->num,end=n==1?x->num:y->num,step=n==3?z->num:1;if(!step)return so_err("ValueError","range() arg 3 must not be zero");
        SORef r=so_new(PY3_SOBJ_LIST);SOValue *v=so_get(r);if(!v)return 0;
        for(long long i=start;step>0?i<end:i>end;){SORef item=so_num(PY3_SOBJ_INT,i);if(!item||!so_add(v,0,item))return 0;if(__builtin_add_overflow(i,step,&i))break;}return r;}
    if(CMD("enumerate")&&(n==1||n==2)&&(n==1||so_is_number(y))&&(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE||so_binary(x)||so_is_text(x))){
        SORef r=so_num(PY3_SOBJ_ENUMERATE,n==2?y->num:0);SOValue *v=so_get(r);return v&&so_add(v,0,a)?r:0;}
    if(CMD("setadd")&&n==2&&x->kind==PY3_SOBJ_SET){if(!so_hashable(y,0))return so_err("TypeError","unhashable set member");return (so_lookup(x,b)||so_add(x,b,b))?so_new(PY3_SOBJ_NONE):0;}
    if(PREFIX("log_default:")&&n>=2){
        if(!so_is_text(x)||!*x->text)return so_err("TypeError","named logger required");
        const char *level=cmd+12;
        if(!strcmp(level,"debug")||!strcmp(level,"info"))return so_new(PY3_SOBJ_NONE);
        if(strcmp(level,"warning")&&strcmp(level,"error")&&strcmp(level,"critical"))return so_err("ValueError","unsupported logging level");
        SORef msg=so_str(b,0);SOValue *t=so_get(msg);if(!so_text_value(t))return 0;
        if(n>2){SORef tuple=so_new(PY3_SOBJ_TUPLE);SOValue *v=so_get(tuple);if(!v)return 0;for(size_t i=2;i<n;i++)if(!so_add(v,0,args[i]))return 0;
            SORef pair[]={msg,tuple};msg=so_primitive("mod",pair,2);t=so_get(msg);if(!t||t->kind==PY3_SOBJ_ERROR)return msg;if(!so_text_value(t))return 0;}
        flockfile(stderr);int ok=fwrite(t->text,1,so_text_size(t),stderr)==so_text_size(t)&&fputc('\n',stderr)!=EOF&&fflush(stderr)==0;funlockfile(stderr);
        return ok?so_new(PY3_SOBJ_NONE):so_err("OSError","logging stream write failed");
    }
    if(PREFIX("print:")&&n==2&&y->kind==PY3_SOBJ_BOOL){SOValue *t=so_get(so_str(a,0));if(!t)return 0;FILE *f=!strcmp(cmd+6,"stderr")?stderr:stdout;if(!so_text_value(t)||fwrite(t->text,1,so_text_size(t),f)!=so_text_size(t)||fputc('\n',f)==EOF||(y->num&&fflush(f)))return 0;return so_new(PY3_SOBJ_NONE);}
    if(PREFIX("write:")&&n==1&&so_is_text(x)){FILE *f=!strcmp(cmd+6,"stderr")?stderr:stdout;size_t len=strlen(x->text);return fwrite(x->text,1,len,f)==len?so_num(PY3_SOBJ_INT,(long long)len):0;}
    if(PREFIX("flush:")&&!n)return fflush(!strcmp(cmd+6,"stderr")?stderr:stdout)==0?so_new(PY3_SOBJ_NONE):0;
    if((CMD("isalnum")||CMD("isdigit")||CMD("isalpha")||CMD("isdecimal"))&&n==1&&x->kind==PY3_SOBJ_STR){if(!*x->text)return BOOL(0);for(const unsigned char *p=(unsigned char*)x->text;*p;p++){int digit=*p>='0'&&*p<='9',alpha=(*p>='a'&&*p<='z')||(*p>='A'&&*p<='Z');if(!((CMD("isdigit")||CMD("isdecimal"))?digit:CMD("isalpha")?alpha:alpha||digit))return BOOL(0);}return BOOL(1);}
    if(CMD("bytes_join")&&n==2){
        if(!x||x->kind!=PY3_SOBJ_BYTES||!y||(y->kind!=PY3_SOBJ_LIST&&y->kind!=PY3_SOBJ_TUPLE))return so_err("TypeError","bytes join requires a binary sequence");
        size_t size=0;
        for(size_t i=0;i<y->count;i++){
            SOValue *v=so_get(y->items[i].v);if(!so_binary(v))return so_err("TypeError","join requires bytes-like items");
            size_t sep=i?(size_t)x->num:0,len=(size_t)v->num;
            if(sep>SO_MAX_TEXT-size||len>SO_MAX_TEXT-size-sep)return so_err("OverflowError","binary join exceeds native domain");
            size+=sep+len;
        }
        char *out=malloc(size+1);if(!out)return 0;size_t offset=0;
        for(size_t i=0;i<y->count;i++){
            SOValue *v=so_get(y->items[i].v);size_t sep=i?(size_t)x->num:0,len=(size_t)v->num;
            if(sep){memcpy(out+offset,x->text,sep);offset+=sep;}if(len){memcpy(out+offset,v->text,len);offset+=len;}
        }
        SORef r=so_bytes_new(out,size);free(out);return r;
    }
    if(CMD("str_join")&&n==2&&so_text_value(x)&&(y->kind==PY3_SOBJ_LIST||y->kind==PY3_SOBJ_TUPLE)){SOBuf out={0};int ok=1;for(size_t i=0;i<y->count;i++){SOValue *v=so_get(y->items[i].v);if(!so_text_value(v)){free(out.p);return so_err("TypeError","join requires strings");}if((i&&!so_buf(&out,x->text,so_text_size(x)))||!so_buf(&out,v->text,so_text_size(v))){ok=0;break;}}SORef r=ok?so_text_span(out.p?out.p:"",out.n):0;free(out.p);return r;}
    if((CMD("list")||CMD("tuple")||CMD("dict")||CMD("set"))){enum SOKind k=CMD("list")?PY3_SOBJ_LIST:CMD("tuple")?PY3_SOBJ_TUPLE:CMD("dict")?PY3_SOBJ_DICT:PY3_SOBJ_SET;if(k==PY3_SOBJ_DICT&&n%2)return 0;SORef r=so_new(k);SOValue *v=so_get(r);if(!v)return 0;for(size_t i=0;i<n;i++){if(k==PY3_SOBJ_DICT){SORef key=args[i],val=args[++i];if(!so_hashable(so_get(key),0))return so_err("TypeError","unhashable key");if(!so_set(v,key,val))return 0;}else if(k!=PY3_SOBJ_SET||!so_lookup(v,args[i])){if(k==PY3_SOBJ_SET&&!so_hashable(so_get(args[i]),0))return so_err("TypeError","unhashable set member");if(!so_add(v,k==PY3_SOBJ_SET?args[i]:0,args[i]))return 0;}}return r;}
    if(CMD("defaultdict_new")&&n==1){
        static const char *factories[]={"none","int","list","dict","set","str","tuple","bool","float"};
        if(!so_is_text(x))return so_err("TypeError","invalid default factory");
        for(unsigned i=0;i<sizeof(factories)/sizeof(factories[0]);i++)if(!strcmp(x->text,factories[i])){
            SORef r=so_new(PY3_SOBJ_DICT);SOValue *d=so_get(r);if(d)d->defaultdict_factory=(int)i+1;return r;
        }return so_err("TypeError","unsupported default factory");
    }
    if(CMD("index")&&n==2)return so_index(x,b);
    if(CMD("itemset")&&n==3){if(x->kind==PY3_SOBJ_DICT){if(!so_hashable(y,0))return so_err("TypeError","unhashable key");return so_set(x,b,c)?so_new(PY3_SOBJ_NONE):0;}if(x->kind==PY3_SOBJ_LIST&&so_is_number(y)){long long i=y->num;if(i<0)i+=(long long)x->count;if(i<0||(size_t)i>=x->count)return so_err("IndexError","index out of range");x->items[i].v=c;return so_new(PY3_SOBJ_NONE);}return so_err("TypeError","unsupported item assignment");}
    if(CMD("list_insert")&&n==3){
        if(x->kind!=PY3_SOBJ_LIST||!so_integer(y))return so_err("TypeError","insert requires list and integer index");
        long long pos=y->kind==PY3_SOBJ_BIGINT?(y->text[0]=='-'?LLONG_MIN:LLONG_MAX):y->num;
        long long count=(long long)x->count;
        if(pos<0)pos=pos < -count?0:pos+count;if(pos>count)pos=count;
        if(!so_add(x,0,c))return so_err("OverflowError","list exceeds native bound");
        memmove(x->items+pos+1,x->items+pos,(size_t)(count-pos)*sizeof(*x->items));x->items[pos]=(SOPair){0,c};
        return so_new(PY3_SOBJ_NONE);
    }
    if(CMD("append")&&n==2&&x->kind==PY3_SOBJ_LIST)return so_add(x,0,b)?so_new(PY3_SOBJ_NONE):0;
    if(CMD("list_index")&&n==2&&(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE)){for(size_t i=0;i<x->count;i++)if(so_eq(b,x->items[i].v))return so_num(PY3_SOBJ_INT,(long long)i);return so_err("ValueError","value not in list");}
    if(CMD("list_count")&&n==2&&(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE)){long long c2=0;for(size_t i=0;i<x->count;i++)if(so_eq(b,x->items[i].v))c2++;return so_num(PY3_SOBJ_INT,c2);}
    if(CMD("get")&&(n==2||n==3)&&x->kind==PY3_SOBJ_DICT){if(!so_hashable(y,0))return so_err("TypeError","unhashable key");SORef r=so_lookup(x,b);return r?r:n==3?c:so_new(PY3_SOBJ_NONE);}
    if(CMD("in")&&n==2){if(y->kind==PY3_SOBJ_DICT||so_set_kind(y)){if(!so_hashable(x,0))return so_err("TypeError","unhashable key");return BOOL(so_lookup(y,a)!=0);}if(y->kind==PY3_SOBJ_LIST||y->kind==PY3_SOBJ_TUPLE){for(size_t i=0;i<y->count;i++)if(so_eq(a,y->items[i].v))return BOOL(1);return BOOL(0);}if(so_is_text(x)&&so_is_text(y))return BOOL(strstr(y->text,x->text)!=NULL);return so_err("TypeError","not iterable");}
    if(CMD("frozenset")&&!n)return so_new(PY3_SOBJ_FROZENSET);
    if(CMD("frozenset_from")&&n==1){if(x->kind==PY3_SOBJ_FROZENSET)return a;SORef r=so_primitive("set_from",args,1);SOValue *v=so_get(r);if(v&&v->kind==PY3_SOBJ_SET)v->kind=PY3_SOBJ_FROZENSET;return r;}
    if((CMD("list_from")||CMD("tuple_from")||CMD("set_from"))&&n==1){
        enum SOKind k=CMD("list_from")?PY3_SOBJ_LIST:CMD("tuple_from")?PY3_SOBJ_TUPLE:PY3_SOBJ_SET;
        if(x->kind!=PY3_SOBJ_LIST&&x->kind!=PY3_SOBJ_TUPLE&&!so_set_kind(x)&&x->kind!=PY3_SOBJ_DICT&&x->kind!=PY3_SOBJ_STR&&x->kind!=PY3_SOBJ_VIEW)return so_err("TypeError","iterable outside native materialization domain");
        if(k==PY3_SOBJ_TUPLE&&x->kind==k)return a;SORef r=so_new(k);SOValue *v=so_get(r);if(!v)return 0;
        SOValue *source=x->kind==PY3_SOBJ_VIEW?so_get((SORef)x->num):x;if(!source)return 0;size_t count=source->kind==PY3_SOBJ_STR?strlen(source->text):source->count;
        for(size_t i=0;i<count;i++){SORef value;if(x->kind==PY3_SOBJ_VIEW){if(x->held==1)value=source->items[i].k;else if(x->held==2)value=source->items[i].v;else{value=so_new(PY3_SOBJ_TUPLE);if(!value||!so_add(so_get(value),0,source->items[i].k)||!so_add(so_get(value),0,source->items[i].v))return 0;}}else if(x->kind==PY3_SOBJ_STR){char ch[2]={x->text[i],0};value=so_text(PY3_SOBJ_STR,ch);}else value=x->kind==PY3_SOBJ_DICT?x->items[i].k:x->items[i].v;
            if(!value)return 0;if(k==PY3_SOBJ_SET){if(!so_hashable(so_get(value),0))return so_err("TypeError","unhashable set member");if(so_lookup(v,value))continue;}
            if(!so_add(v,k==PY3_SOBJ_SET?value:0,value))return 0;}return r;}
    if(CMD("list_extend")&&n==2&&x->kind==PY3_SOBJ_LIST){
        SORef snapshot=so_primitive("list_from",args+1,1);SOValue *v=so_get(snapshot);if(!v||v->kind==PY3_SOBJ_ERROR)return snapshot;
        for(size_t i=0;i<v->count;i++)if(!so_add(x,0,v->items[i].v))return so_err("OverflowError","list exceeds native bound");return so_new(PY3_SOBJ_NONE);}
    if(CMD("set_intersection")&&n==2&&x->kind==PY3_SOBJ_SET){
        SORef rhs=so_primitive("set_from",args+1,1);SOValue *v=so_get(rhs);if(!v||v->kind==PY3_SOBJ_ERROR)return rhs;
        SORef r=so_new(PY3_SOBJ_SET);SOValue *out=so_get(r);if(!out)return 0;
        for(size_t i=0;i<x->count;i++){SORef k=x->items[i].v;if(so_lookup(v,k)&&!so_add(out,k,k))return 0;}return r;}
    if(CMD("dict_construct_packed")&&n==2&&x->kind==PY3_SOBJ_LIST&&y->kind==PY3_SOBJ_DICT){
        if(x->count>1)return so_err("TypeError","dict expected at most one positional argument");SORef src=x->count?x->items[0].v:0;
        SORef r=src?so_primitive("dictcopy",&src,1):so_new(PY3_SOBJ_DICT);SOValue *out=so_get(r);if(!out||out->kind==PY3_SOBJ_ERROR)return r;
        for(size_t i=0;i<y->count;i++)if(!so_set(out,y->items[i].k,y->items[i].v))return 0;return r;}
    if(CMD("set_issubset")&&n==2&&x->kind==PY3_SOBJ_SET){
        SORef rhs=so_primitive("set_from",args+1,1);SOValue *r=so_get(rhs);if(!r||r->kind==PY3_SOBJ_ERROR)return rhs;
        for(size_t i=0;i<x->count;i++)if(!so_lookup(r,x->items[i].v))return BOOL(0);return BOOL(1);
    }
    /* Ordinary dynamic field reflection. The compiler admits only concrete
     * descriptor-free source classes here. Keep dynamic names in the same
     * ordinary identifier domain as static attr/attrset operations. */
    if((CMD("object_field_has")&&n==2)||(CMD("object_field_get")&&n==2)||
       (CMD("object_field_get_default")&&n==3)||(CMD("object_field_set")&&n==3)){
        if(x->kind!=PY3_SOBJ_OBJECT||y->kind!=PY3_SOBJ_STR)return so_err("TypeError","dynamic reflection requires source object and text name");
        const unsigned char *key=(const unsigned char *)y->text;
        size_t klen=strlen(y->text);
        if(!klen||klen>200||(key[0]=='_'&&key[1]=='_')||!((key[0]>='A'&&key[0]<='Z')||(key[0]>='a'&&key[0]<='z')||key[0]=='_'))return so_err("TypeError","dynamic name outside ordinary field domain");
        for(size_t i=1;i<klen;i++)if(!((key[i]>='A'&&key[i]<='Z')||(key[i]>='a'&&key[i]<='z')||(key[i]>='0'&&key[i]<='9')||key[i]=='_'))return so_err("TypeError","dynamic name outside ordinary field domain");
        SORef prior=so_named(x,y->text);
        if(CMD("object_field_has"))return BOOL(prior!=0);
        if(CMD("object_field_get"))return prior?prior:so_attr_error(x,y->text);
        if(CMD("object_field_get_default"))return prior?prior:c;
        char command[220];snprintf(command,sizeof(command),"attrset:%s",y->text);
        SORef values[]={a,c};return so_primitive(command,values,2);
    }
    if(CMD("record_getattr_dynamic_context")&&n==3){
        if(y->kind!=PY3_SOBJ_OBJECT||!y->frozen_record||so_get(c)->kind!=PY3_SOBJ_STR)return so_err("TypeError","dynamic reflection requires a native record and text field");
        SORef r=so_lookup(y,c);if(r)return r;const char *dot=strrchr(y->tag,'.');SOValue *root=so_global_frame(x);char key[1024];
        if(!dot||!root||snprintf(key,sizeof key,"%.*s.__so_class_constant_%s.%s",(int)(dot-y->tag),y->tag,dot+1,so_get(c)->text)>=(int)sizeof key)return so_err("AttributeError","record field not found");
        r=so_named(root,key);return r?r:so_err("AttributeError","record field not found");
    }
    if(CMD("record_getattr_dynamic")&&n==2){
        if(!x->frozen_record||y->kind!=PY3_SOBJ_STR)return so_err("TypeError","dynamic reflection requires a native record and text field");
        SORef r=so_lookup(x,b);return r?r:so_err("AttributeError","record field not found");}
    if(CMD("dict_setdefault")&&n==3&&x->kind==PY3_SOBJ_DICT){
        if(!so_hashable(y,0))return so_err("TypeError","unhashable key");SORef r=so_lookup(x,b);return r?r:so_set(x,b,c)?c:0;}
    if(CMD("dict_update")&&n==2&&x->kind==PY3_SOBJ_DICT){
        if(y->mapping_slots)y=so_mapping_dict(y);else if(y->kind==PY3_SOBJ_MAPPING_PROXY)y=so_get((SORef)y->num);
        if(!y)return so_err("TypeError","uninitialized mapping");
        if(y->kind==PY3_SOBJ_DICT){for(size_t i=0;i<y->count;i++)if(!so_set(x,y->items[i].k,y->items[i].v))return 0;return so_new(PY3_SOBJ_NONE);}
        if(y->kind==PY3_SOBJ_LIST||y->kind==PY3_SOBJ_TUPLE){for(size_t i=0;i<y->count;i++){
            SOValue *p=so_get(y->items[i].v);if(!p||(p->kind!=PY3_SOBJ_LIST&&p->kind!=PY3_SOBJ_TUPLE)||p->count!=2)return so_err("ValueError","dictionary update requires two-element pairs");
            if(!so_hashable(so_get(p->items[0].v),0))return so_err("TypeError","unhashable key");if(!so_set(x,p->items[0].v,p->items[1].v))return 0;}
            return so_new(PY3_SOBJ_NONE);}
        return so_err("TypeError","update requires native mapping or materialized pairs");}
    if(CMD("dict_fromkeys")&&n==2){
        SORef keys=so_primitive("list_from",args,1);SOValue *items=so_get(keys);if(!items||items->kind==PY3_SOBJ_ERROR)return keys;
        SORef r=so_new(PY3_SOBJ_DICT);SOValue *d=so_get(r);if(!d)return 0;for(size_t i=0;i<items->count;i++){SORef key=items->items[i].v;if(!so_hashable(so_get(key),0))return so_err("TypeError","unhashable key");if(!so_set(d,key,b))return 0;}return r;}
    if(CMD("splitlines")&&n==2&&x->kind==PY3_SOBJ_STR){
        SORef r=so_new(PY3_SOBJ_LIST);SOValue *out=so_get(r);if(!out)return 0;size_t size=strlen(x->text),start=0,i=0;
        while(i<size){unsigned char ch=x->text[i];if(ch=='\n'||ch=='\r'||ch=='\v'||ch=='\f'||(ch>=28&&ch<=30)){
            size_t end=i++;if(ch=='\r'&&i<size&&x->text[i]=='\n')i++;if(so_truth(y))end=i;
            char *piece=strndup(x->text+start,end-start);if(!piece)return 0;SORef line=so_text(PY3_SOBJ_STR,piece);free(piece);if(!line||!so_add(out,0,line))return 0;start=i;
        }else i++;}
        if(start<size){SORef line=so_text(PY3_SOBJ_STR,x->text+start);if(!line||!so_add(out,0,line))return 0;}return r;}
    if(CMD("bytes_fromhex")&&n==1){
        if(x->kind!=PY3_SOBJ_STR)return so_err("TypeError","fromhex requires text");size_t size=strlen(x->text);unsigned char *out=malloc(size/2+1);if(!out)return 0;
        size_t i=0,j=0;while(i<size){unsigned char ch=x->text[i];if(ch==' '||ch=='\t'||ch=='\n'||ch=='\r'||ch=='\v'||ch=='\f'){i++;continue;}
            int hi=so_hex(ch),lo=i+1<size?so_hex((unsigned char)x->text[i+1]):-1;if(hi<0||lo<0){free(out);return so_err("ValueError","non-hexadecimal number found in fromhex");}out[j++]=(unsigned char)(hi*16+lo);i+=2;}
        SORef r=so_bytes_new(out,j);free(out);return r;}
    if(CMD("bytes_hex")&&n==1&&x->kind==PY3_SOBJ_BYTES){
        size_t size=(size_t)x->num;if(size>SO_MAX_TEXT/2)return so_err("OverflowError","hex text exceeds native bound");char *out=malloc(size*2+1);if(!out)return 0;
        static const char hex[]="0123456789abcdef";for(size_t i=0;i<size;i++){unsigned char ch=x->text[i];out[i*2]=hex[ch>>4];out[i*2+1]=hex[ch&15];}out[size*2]=0;SORef r=so_text(PY3_SOBJ_STR,out);free(out);return r;}
    if(CMD("call_pos_extend")&&n==2&&x->kind==PY3_SOBJ_LIST){
        if(y->kind!=PY3_SOBJ_LIST&&y->kind!=PY3_SOBJ_TUPLE)return so_err("TypeError","star arguments require native list or tuple");
        size_t count=y->count;for(size_t i=0;i<count;i++)if(!so_add(x,0,y->items[i].v))return 0;return so_new(PY3_SOBJ_NONE);}
    if(CMD("call_kw_add")&&n==3&&x->kind==PY3_SOBJ_DICT){
        if(y->kind!=PY3_SOBJ_STR)return so_err("TypeError","keywords must be strings");
        if(so_lookup(x,b))return so_err("TypeError","multiple values for keyword argument");
        return so_set(x,b,c)?so_new(PY3_SOBJ_NONE):0;}
    if(CMD("call_kw_merge")&&n==2&&x->kind==PY3_SOBJ_DICT){
        if(y->kind!=PY3_SOBJ_DICT)return so_err("TypeError","double star requires native dictionary");
        for(size_t i=0;i<y->count;i++){if(so_get(y->items[i].k)->kind!=PY3_SOBJ_STR)return so_err("TypeError","keywords must be strings");if(so_lookup(x,y->items[i].k))return so_err("TypeError","multiple values for keyword argument");if(!so_set(x,y->items[i].k,y->items[i].v))return 0;}return so_new(PY3_SOBJ_NONE);}
    if(CMD("call_bind")&&n==3&&x->kind==PY3_SOBJ_LIST&&y->kind==PY3_SOBJ_DICT&&z->kind==PY3_SOBJ_TUPLE){
        SORef r=so_new(PY3_SOBJ_TUPLE),extra=so_new(PY3_SOBJ_DICT);SOValue *out=so_get(r),*rest=so_get(extra);if(!out||!rest)return 0;
        for(size_t i=0;i<y->count;i++)if(!so_set(rest,y->items[i].k,y->items[i].v))return 0;
        size_t pi=0;int has_extra=0;
        for(size_t i=0;i<z->count;i++){
            SOValue *row=so_get(z->items[i].v);if(!row||row->kind!=PY3_SOBJ_TUPLE||row->count!=4)return 0;
            SORef key=row->items[0].v;SOValue *name=so_get(key),*mode=so_get(row->items[1].v),*has=so_get(row->items[2].v);
            if(!name||name->kind!=PY3_SOBJ_STR||!mode||mode->kind!=PY3_SOBJ_STR||strlen(mode->text)!=1||!has||has->kind!=PY3_SOBJ_BOOL)return 0;
            char kind=mode->text[0];SORef val=0;
            if(kind=='V'){val=so_new(PY3_SOBJ_TUPLE);SOValue *tail=so_get(val);if(!tail)return 0;while(pi<x->count)if(!so_add(tail,0,x->items[pi++].v))return 0;}
            else if(kind=='D'){if(i+1!=z->count)return 0;val=extra;has_extra=1;}
            else if(kind=='A'||kind=='P'||kind=='K'){
                SORef named=kind=='P'?0:so_lookup(rest,key);
                if(kind!='K'&&pi<x->count){if(named)return so_err("TypeError","multiple values for argument");val=x->items[pi++].v;}
                else if(named){val=named;for(size_t j=0;j<rest->count;j++)if(so_eq(rest->items[j].k,key)){memmove(rest->items+j,rest->items+j+1,(rest->count-j-1)*sizeof(SOPair));rest->count--;break;}}
                else if(has->num)val=row->items[3].v;
                else return so_err("TypeError","missing required argument");}
            else return 0;
            if(!val||!so_add(out,0,val))return 0;
        }
        if(pi!=x->count)return so_err("TypeError","too many positional arguments");
        if(!has_extra&&rest->count)return so_err("TypeError","unexpected keyword argument");return r;}
    if((CMD("dict_pop")&&(n==2||n==3)&&x->kind==PY3_SOBJ_DICT)||(CMD("discard")&&n==2&&x->kind==PY3_SOBJ_SET)){
        if(!so_hashable(y,0))return so_err("TypeError","unhashable key");
        for(size_t i=0;i<x->count;i++)if(so_eq(x->items[i].k,b)){SORef r=x->items[i].v;memmove(x->items+i,x->items+i+1,(x->count-i-1)*sizeof(SOPair));x->count--;x->version++;return CMD("discard")?so_new(PY3_SOBJ_NONE):r;}
        return CMD("discard")?so_new(PY3_SOBJ_NONE):n==3?c:so_err("KeyError","missing key");}
    if(CMD("split")&&n==3&&so_text_value(x)&&y->kind==PY3_SOBJ_NONE){
        if(!so_integer(z)||z->kind==PY3_SOBJ_BIGINT)return so_err("TypeError","maxsplit outside native integer domain");
        SORef r=so_new(PY3_SOBJ_LIST);SOValue *v=so_get(r);if(!v)return 0;
        size_t n=so_text_size(x),i=0;long long left=z->num;
        while(i<n){
            uint32_t cp;int valid;size_t k=so_utf8_one((const unsigned char*)x->text+i,n-i,&cp,&valid);if(!valid)return so_err("UnicodeError","invalid text");
            if(so_unicode_space(cp)){i+=k;continue;}
            size_t start=i;
            if(!left){i=n;}
            else{while(i<n){k=so_utf8_one((const unsigned char*)x->text+i,n-i,&cp,&valid);if(!valid)return so_err("UnicodeError","invalid text");if(so_unicode_space(cp))break;i+=k;}if(left>0)left--;}
            SORef item=so_text_span(x->text+start,i-start);if(!item||!so_add(v,0,item))return 0;
        }
        return r;
    }
    if(CMD("split")&&n==3&&x->kind==PY3_SOBJ_STR&&y->kind==PY3_SOBJ_STR&&so_is_number(z)){
        if(!*y->text)return so_err("ValueError","empty separator");SORef r=so_new(PY3_SOBJ_LIST);SOValue *v=so_get(r);if(!v)return 0;
        const char *p=x->text,*hit;long long remaining=z->num;size_t sep=strlen(y->text);
        while(remaining&&(hit=strstr(p,y->text))){char *part=strndup(p,(size_t)(hit-p));if(!part)return 0;SORef item=so_text(PY3_SOBJ_STR,part);free(part);if(!item||!so_add(v,0,item))return 0;p=hit+sep;if(remaining>0)remaining--;}
        SORef tail=so_text(PY3_SOBJ_STR,p);return tail&&so_add(v,0,tail)?r:0;}
    if((CMD("items")||CMD("keys")||CMD("values"))&&n==1&&x->kind==PY3_SOBJ_DICT){SORef r=so_num(PY3_SOBJ_VIEW,a);if(r)so_get(r)->held=CMD("keys")?1:CMD("values")?2:0;return r;}
    /* Native sequence iterators are lazy and hold the original containers.
     * Arbitrary generators and custom iterator protocols remain unsupported. */
    if(CMD("sequence_reversed")&&n==1){
        if(x->kind!=PY3_SOBJ_LIST&&x->kind!=PY3_SOBJ_TUPLE)return so_err("TypeError","reversed outside native list/tuple domain");
        SORef r=so_num(PY3_SOBJ_ITER,a);SOValue *it=so_get(r);if(it){it->held=-1;it->cursor=x->count;}return r;
    }
    if(CMD("sequence_zip")){
        for(size_t j=0;j<n;j++){SOValue *v=so_get(args[j]);if(!v||(v->kind!=PY3_SOBJ_LIST&&v->kind!=PY3_SOBJ_TUPLE))return so_err("TypeError","zip outside native list/tuple domain");}
        SORef r=so_num(PY3_SOBJ_ITER,0);SOValue *it=so_get(r);if(!it)return 0;it->held=-2;
        for(size_t j=0;j<n;j++)if(!so_add(it,0,args[j]))return 0;return r;
    }
    if(CMD("iter")&&n==1){if(x->kind==PY3_SOBJ_QUEUE&&x->queue&&x->queue->deque){SORef r=so_num(PY3_SOBJ_ITER,a);SOValue *v=so_get(r);if(v)v->version=x->version;return r;}if(x->kind==PY3_SOBJ_ENUMERATE||x->kind==PY3_SOBJ_WS_CONNECTION||x->kind==PY3_SOBJ_ITER||x->kind==PY3_SOBJ_GENERATOR)return a;if(x->kind!=PY3_SOBJ_VIEW&&x->kind!=PY3_SOBJ_LIST&&x->kind!=PY3_SOBJ_TUPLE&&x->kind!=PY3_SOBJ_DICT&&!so_set_kind(x)&&x->kind!=PY3_SOBJ_STR&&!so_binary(x))return so_err("TypeError","object is not iterable");SORef r=so_num(PY3_SOBJ_ITER,a);SOValue *v=so_get(r);if(v)v->version=x->kind==PY3_SOBJ_VIEW?so_get((SORef)x->num)->version:x->version;return r;}
    if(CMD("unpack_star")&&n==3&&so_is_number(y)&&so_is_number(z)&&y->num>=0&&z->num>=0){
        if(x->kind!=PY3_SOBJ_TUPLE&&x->kind!=PY3_SOBJ_LIST)return so_err("TypeError","cannot unpack object");
        size_t left=(size_t)y->num,right=(size_t)z->num;if(left>x->count||right>x->count-left){char msg[128];snprintf(msg,sizeof(msg),"not enough values to unpack (expected at least %zu, got %zu)",left+right,x->count);return so_err("ValueError",msg);}
        SORef r=so_new(PY3_SOBJ_TUPLE),middle=so_new(PY3_SOBJ_LIST);SOValue *v=so_get(r),*m=so_get(middle);if(!v||!m)return 0;
        for(size_t i=0;i<left;i++)if(!so_add(v,0,x->items[i].v))return 0;
        for(size_t i=left;i<x->count-right;i++)if(!so_add(m,0,x->items[i].v))return 0;
        if(!so_add(v,0,middle))return 0;
        for(size_t i=x->count-right;i<x->count;i++)if(!so_add(v,0,x->items[i].v))return 0;
        return r;}
    /* Fixed-arity binary destructuring: bytes already expose unsigned integer
     * elements through so_index. Validate cardinality before any assignment. */
    if(CMD("unpack")&&n==2&&so_is_number(y)){
        if(x->kind!=PY3_SOBJ_TUPLE&&x->kind!=PY3_SOBJ_LIST&&!so_binary(x))return so_err("TypeError","cannot unpack object");
        size_t count=so_binary(x)?(size_t)x->num:x->count;
        return y->num>=0&&count==(size_t)y->num?a:so_err("ValueError","wrong number of values to unpack");}
    if(CMD("container_copy")&&n==1){
        if(x->kind==PY3_SOBJ_FROZENSET)return a;
        if(x->kind!=PY3_SOBJ_LIST&&x->kind!=PY3_SOBJ_DICT&&x->kind!=PY3_SOBJ_SET)return so_err("AttributeError","object has no supported copy method");
        SORef r=so_new(x->kind);SOValue *v=so_get(r);if(!v)return 0;v->defaultdict_factory=x->defaultdict_factory;
        for(size_t i=0;i<x->count;i++)if(!so_add(v,x->items[i].k,x->items[i].v))return 0;
        return r;
    }
    if(CMD("dictcopy")&&n==1){SORef r=so_new(PY3_SOBJ_DICT);SOValue *v=so_get(r);if(!v)return 0;if(x->kind==PY3_SOBJ_DICT){for(size_t i=0;i<x->count;i++)if(!so_set(v,x->items[i].k,x->items[i].v))return 0;return r;}if(x->kind==PY3_SOBJ_VIEW){if(x->held)return so_err("TypeError","dict conversion requires pair view");SOValue *d=so_get((SORef)x->num);for(size_t i=0;i<d->count;i++)if(!so_set(v,d->items[i].k,d->items[i].v))return 0;return r;}if(x->kind==PY3_SOBJ_LIST||x->kind==PY3_SOBJ_TUPLE){for(size_t i=0;i<x->count;i++){SOValue *p=so_get(x->items[i].v);if(!p||(p->kind!=PY3_SOBJ_LIST&&p->kind!=PY3_SOBJ_TUPLE)||p->count!=2)return so_err("ValueError","invalid dict pair");if(!so_is_text(so_get(p->items[0].v))||!so_set(v,p->items[0].v,p->items[1].v))return 0;}return r;}return so_err("TypeError","dict input not iterable");}
    if(CMD("merge")&&n==2&&x->kind==PY3_SOBJ_DICT&&y->kind==PY3_SOBJ_DICT){for(size_t i=0;i<y->count;i++)if(!so_set(x,y->items[i].k,y->items[i].v))return 0;return a;}
    if(CMD("sort_begin")&&n==3){
        if(!so_integer(y)||y->kind==PY3_SOBJ_BIGINT||z->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","sort reverse requires bounded integer");
        if(!z->num)return so_primitive("list_from",args,1);
        if(x->kind!=PY3_SOBJ_LIST)return so_err("TypeError","sort receiver must be list");
        if(x->held)return so_err("ValueError","reentrant list sort outside native domain");
        SORef r=so_new(PY3_SOBJ_LIST);SOValue *v=so_get(r);if(!v)return 0;
        so_sort_swap(x,v);x->held=1;x->cursor=x->version;return r;
    }
    if(CMD("sort_finish")&&n==5){
        SOValue *reverse=so_get(args[3]),*inplace=so_get(args[4]);if(!y||y->kind!=PY3_SOBJ_LIST||!z||!reverse||!inplace||inplace->kind!=PY3_SOBJ_BOOL)return 0;
        if(inplace->num&&(!x||x->kind!=PY3_SOBJ_LIST||!x->held))return 0;
        SORef result=z->kind==PY3_SOBJ_ERROR?c:so_sort_order(y,z,so_truth(reverse));
        if(!result)result=so_err("MemoryError","sort storage exhausted");
        SOValue *r=so_get(result);if(!inplace->num)return result;
        int modified=x->version!=x->cursor||x->count!=0;
        int failed=!r||r->kind==PY3_SOBJ_ERROR;so_sort_swap(x,failed?y:r);x->held=0;x->cursor=0;
        if(failed)return result;if(modified)return so_err("ValueError","list modified during sort");return so_new(PY3_SOBJ_NONE);
    }
    if((CMD("extrema_lt")||CMD("extrema_gt"))&&n==2){int cmp;if(!so_order_key(a,b,0,&cmp))return so_err("TypeError","extremum keys outside native ordering domain");return BOOL(CMD("extrema_lt")?cmp<0:cmp>0);}
    if(CMD("sorted")&&n==1){SORef r=so_primitive("list_from",args,1);SOValue *v=so_get(r);if(!v||v->kind==PY3_SOBJ_ERROR)return r;return so_sort_order(v,v,0);}

    if(CMD("path_as_posix")&&n==1)return so_lexical_path(x)?so_text(PY3_SOBJ_STR,x->text):so_err("TypeError","as_posix requires native Path");
    if(CMD("path")&&n==1)return so_path_from_kind(a,PY3_SOBJ_PATH);
    if(CMD("pure_posix_path")&&n==1)return so_path_from_kind(a,PY3_SOBJ_PURE_POSIX_PATH);
    if(CMD("join")&&n==2)return so_path_op(26,a,b);
    if(CMD("with_name")&&n==2)return so_path_op(28,a,b);
    if(CMD("read_text")&&n==2&&x->kind==PY3_SOBJ_PATH){
        /* Default/None uses the existing deterministic ASCII subset of UTF-8.
         * Explicit ASCII has the identical accepted text domain. Never strip
         * a BOM unless utf-8-sig was requested, or fall back to another codec. */
        if(!y||(y->kind!=PY3_SOBJ_NONE&&!so_is_text(y)))return so_err("TypeError","encoding must be text or None");
        if(so_is_text(y)&&memchr(y->text,0,so_text_size(y)))return so_err("ValueError","embedded NUL in encoding");
        const char *enc=y->kind==PY3_SOBJ_NONE?"utf-8":y->text;
        if(!strcmp(enc,"ascii"))enc="utf-8";
        char *s=NULL;size_t k=0;int missing=0;
        if(!py3_path_read_impl(x->text,enc,strlen(enc),&s,&k,&missing))return missing?so_os_path_error(ENOENT,x->text):0;
        SORef r=so_text(PY3_SOBJ_STR,s);free(s);return r;
    }
    if(CMD("write_text")&&n==3&&x->kind==PY3_SOBJ_PATH&&so_is_text(y)&&so_is_text(z)&&!strcmp(z->text,"utf-8")){char *s=NULL;size_t k=0;if(!py3_path_write(x->text,y->text,strlen(y->text),&s,&k))return 0;free(s);return so_num(PY3_SOBJ_INT,(long long)strlen(y->text));}
    if(CMD("is_file")&&n==1&&x->kind==PY3_SOBJ_PATH){struct stat st;if(!stat(x->text,&st))return BOOL(S_ISREG(st.st_mode));if(errno==ENOENT||errno==ENOTDIR||errno==ELOOP||errno==EBADF)return BOOL(0);return 0;}
    if(CMD("mkdir")&&n==3&&x->kind==PY3_SOBJ_PATH&&y->kind==PY3_SOBJ_BOOL&&z->kind==PY3_SOBJ_BOOL)return so_mkdir(x->text,(int)y->num,(int)z->num,0777);
    if(CMD("replace")&&n==2&&x->kind==PY3_SOBJ_PATH&&y->kind==PY3_SOBJ_PATH){if(rename(x->text,y->text))return so_os_path_error(errno,x->text);return b;}
    if(CMD("unicode_nfc")&&n==1)return so_unicode_nfc(x);
    if(CMD("yaml_safe_load")&&n==1)return so_yaml_safe_load(x);
    if(CMD("jsonloads")&&n==1&&so_text_value(x)){if(memchr(x->text,0,so_text_size(x)))return so_err("JSONDecodeError","unescaped NUL in JSON document");return so_json_load(x->text);}
    if(PREFIX("jsondump_file:")&&strlen(cmd)==16&&n==5){
        SOValue *indent=so_get(args[2]),*sort=so_get(args[3]),*compact=so_get(args[4]);
        if(!x||x->kind!=PY3_SOBJ_FILE||!indent||!so_integer(indent)||indent->kind==PY3_SOBJ_BIGINT||indent->num<0||indent->num>8||!sort||sort->kind!=PY3_SOBJ_BOOL||!compact||compact->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","json.dump requires native file and supported options");
        SOBuf buf={0};SORef str=so_json_emit_opts(&buf,b,0,(unsigned)indent->num,(int)sort->num,(int)compact->num,cmd[14]=='a',cmd[15]=='s')?so_text_span(buf.p?buf.p:"",buf.n):so_err("TypeError","unsupported JSON value");free(buf.p);
        SOValue *value=so_get(str);if(!value||value->kind==PY3_SOBJ_ERROR)return str;
        SORef written=so_file_write(x,value);SOValue *w=so_get(written);return !w||w->kind==PY3_SOBJ_ERROR?written:so_new(PY3_SOBJ_NONE);
    }
    if(PREFIX("jsondumps_opts:")&&strlen(cmd)==17&&(cmd[15]=='a'||cmd[15]=='u')&&(cmd[16]=='s'||cmd[16]=='n')&&n==4&&so_is_number(y)&&y->num>=0&&y->num<=8&&z->kind==PY3_SOBJ_BOOL&&so_get(args[3])->kind==PY3_SOBJ_BOOL){SOBuf buf={0};SORef r=so_json_emit_opts(&buf,a,0,(unsigned)y->num,(int)z->num,(int)so_get(args[3])->num,cmd[15]=='a',cmd[16]=='s')?so_text(PY3_SOBJ_STR,buf.p):so_err("TypeError","unsupported JSON value");free(buf.p);return r;}
    if(CMD("jsondumps")&&n==4&&so_is_number(y)&&y->num>=0&&y->num<=8&&z->kind==PY3_SOBJ_BOOL&&so_get(args[3])->kind==PY3_SOBJ_BOOL){SOBuf buf={0};SORef r=so_json_emit(&buf,a,0,(unsigned)y->num,(int)z->num,(int)so_get(args[3])->num)?so_text(PY3_SOBJ_STR,buf.p):0;free(buf.p);return r;}
    if(CMD("findall")&&n==2&&so_is_text(x)&&so_is_text(y)){regex_t re;if(regcomp(&re,x->text,REG_EXTENDED))return 0;SORef r=so_new(PY3_SOBJ_LIST);SOValue *v=so_get(r);const char *p=y->text;int good=v!=NULL;while(good&&*p){regmatch_t m;int rc=regexec(&re,p,1,&m,0);if(rc==REG_NOMATCH)break;if(rc||m.rm_so<0||m.rm_eo<=m.rm_so){good=0;break;}char *t=strndup(p+m.rm_so,(size_t)(m.rm_eo-m.rm_so));SORef item=t?so_text(PY3_SOBJ_STR,t):0;free(t);if(!item||!so_add(v,0,item)){good=0;break;}p+=m.rm_eo;}regfree(&re);return good?r:0;}
    if(CMD("fullmatch")&&n==2&&so_is_text(x)&&so_is_text(y)){regex_t re;int code=regcomp(&re,x->text,REG_EXTENDED);if(code)return 0;regmatch_t m;code=regexec(&re,y->text,1,&m,0);int ok=code==0&&m.rm_so==0&&(size_t)m.rm_eo==strlen(y->text);regfree(&re);if(code&&code!=REG_NOMATCH)return 0;return ok?BOOL(1):so_new(PY3_SOBJ_NONE);}
    if(CMD("bounded_semaphore")&&n==1){
        if(!x||(x->kind!=PY3_SOBJ_INT&&x->kind!=PY3_SOBJ_BOOL)||x->num<0||x->num>INT_MAX)return so_err("ValueError","bounded semaphore initial value outside native range");
        SORef r=so_new(PY3_SOBJ_BOUNDED_SEMAPHORE);SOValue *v=so_get(r);if(v){v->num=x->num;v->held=(int)x->num;}return r;
    }
    if((CMD("lock")||CMD("rlock"))&&!n){SORef r=so_lock_new();SOValue *v=so_get(r);if(v)v->recursive_lock=CMD("rlock");return r;}
    #undef CMD
    #undef PREFIX
    #undef BOOL
    return 0;
}
/* Bend schedules logical tasks, not one native OS thread per Python thread.
 * Context-local storage belongs to the task frame, so independent worker
 * callbacks never share the active FDB transaction. All values are traced
 * through that frame. This scoped adapter has ordinary attribute semantics;
 * threading.local subclasses, __dict__ and arbitrary descriptor hooks are
 * not admitted by the compiler. */
static inline SORef so_task_local_attr(const char *cmd,SORef *args,size_t count){
    if(count<2)return 0;
    SOValue *frame=so_get(args[0]),*local=so_get(args[1]);
    SOValue *context=so_get(so_module_context(frame));
    if(!context||!local||local->kind!=PY3_SOBJ_TASK_LOCAL)return 0;
    char slot[64];snprintf(slot,sizeof slot,"__so_tls_%u",local->identity);
    SOValue *bag=so_get(so_named(context,slot));
    int write=!strncmp(cmd,"attrset:",8),fallback=!strcmp(cmd,"getattr_default");
    const char *name=write?cmd+8:!strncmp(cmd,"attr:",5)?cmd+5:NULL;
    if(fallback&&count==4){SOValue *key=so_get(args[2]);if(!so_is_text(key))return so_err("TypeError","attribute name must be text");name=key->text;}
    if(!name||!*name||!strncmp(name,"__",2))return so_err("AttributeError","unsupported task-local attribute");
    if(write&&count==3){
        if(!bag){SORef r=so_new(PY3_SOBJ_OBJECT);bag=so_get(r);if(!bag||!so_put_name(context,slot,r))return 0;}
        return so_put_name(bag,name,args[2])?so_new(PY3_SOBJ_NONE):0;
    }
    if(!write&&((fallback&&count==4)||(!fallback&&count==2))){SORef r=so_named(bag,name);return r?r:fallback?args[3]:so_err("AttributeError","missing task-local attribute");}
    return 0;
}
/* Context variables use the logical execution owner, not pthread identity.
 * All context bindings and token edges are ordinary arena references. The
 * native dispatch guard serializes changes; no ambient C TLS or Python VM. */
static inline SOValue *so_context_owner(SORef frame){return so_get(so_module_context(so_get(frame)));}
static inline SORef so_context_current(SOValue *owner){
    if(!owner||owner->kind!=PY3_SOBJ_FRAME)return 0;
    SORef ref=so_named(owner,"__so_active_context");if(ref)return ref;
    ref=so_new(PY3_SOBJ_CONTEXT);SOValue *ctx=so_get(ref);if(!ctx)return 0;
    ctx->held=1;return so_put_name(owner,"__so_active_context",ref)?ref:0;
}
static inline size_t so_context_index(SOValue *ctx,SORef var){
    size_t i=0;while(i<ctx->count&&ctx->items[i].k!=var)i++;return i;
}
static inline SORef so_context_dispatch(const char *cmd,SORef *a,size_t n,int *handled){
    *handled=1;
    if(!strcmp(cmd,"ctxvar_is")&&n==1){SOValue *v=so_get(a[0]);return so_num(PY3_SOBJ_BOOL,v&&v->kind==PY3_SOBJ_CONTEXT_VAR);}
    if(!strcmp(cmd,"ctxvar_new")&&(n==1||n==2)){
        if(!so_text_value(so_get(a[0])))return so_err("TypeError","ContextVar name must be a string");
        SORef r=so_new(PY3_SOBJ_CONTEXT_VAR);SOValue *v=so_get(r);
        return v&&so_add(v,0,a[0])&&(n==1||so_add(v,0,a[1]))?r:0;
    }
    if(!strcmp(cmd,"context_new")&&!n)return so_new(PY3_SOBJ_CONTEXT);
    if(!strcmp(cmd,"context_copy")&&n==1){
        SOValue *src=so_get(so_context_current(so_context_owner(a[0])));
        SORef r=so_new(PY3_SOBJ_CONTEXT);SOValue *dst=so_get(r);if(!src||!dst)return 0;
        for(size_t i=0;i<src->count;i++)if(!so_add(dst,src->items[i].k,src->items[i].v))return 0;return r;
    }
    if(!strcmp(cmd,"context_enter")&&n==2){
        SOValue *owner=so_context_owner(a[0]),*dst=so_get(a[1]);
        if(!owner||!dst||dst->kind!=PY3_SOBJ_CONTEXT)return so_err("TypeError","expected Context");
        if(dst->held)return so_err("RuntimeError","context is already entered");
        SORef prior=so_context_current(owner);if(!prior)return 0;
        SORef r=so_new(PY3_SOBJ_CONTEXT_ENTRY);SOValue *entry=so_get(r);
        if(!entry||!so_add(entry,0,owner->identity)||!so_add(entry,0,a[1])||!so_add(entry,0,prior))return 0;
        if(!so_put_name(owner,"__so_active_context",a[1]))return 0;dst->held=1;return r;
    }
    if(!strcmp(cmd,"context_exit")&&n==2){
        SOValue *owner=so_context_owner(a[0]),*entry=so_get(a[1]);
        if(!owner||!entry||entry->kind!=PY3_SOBJ_CONTEXT_ENTRY||entry->count!=3||entry->held||entry->items[0].v!=owner->identity||so_named(owner,"__so_active_context")!=entry->items[1].v)return so_err("RuntimeError","invalid context restoration");
        SOValue *active=so_get(entry->items[1].v);SORef nil=so_new(PY3_SOBJ_NONE);if(!active||!nil)return 0;
        if(!so_put_name(owner,"__so_active_context",entry->items[2].v))return 0;active->held=0;entry->held=1;entry->count=0;return nil;
    }
    if(strcmp(cmd,"ctxvar_get")&&strcmp(cmd,"ctxvar_set")&&strcmp(cmd,"ctxvar_reset")){*handled=0;return 0;}
    if(n<2)return so_err("TypeError","invalid context variable arguments");
    SOValue *var=so_get(a[1]);if(!var||var->kind!=PY3_SOBJ_CONTEXT_VAR)return so_err("TypeError","expected ContextVar");
    SORef cr=so_context_current(so_context_owner(a[0]));SOValue *ctx=so_get(cr);if(!ctx)return 0;
    size_t i=so_context_index(ctx,a[1]);SORef old=i<ctx->count?ctx->items[i].v:0;
    if(!strcmp(cmd,"ctxvar_get")){
        if(n>3)return so_err("TypeError","ContextVar.get accepts at most one default");
        if(old)return old;if(n==3)return a[2];if(var->count==2)return var->items[1].v;
        return so_err("LookupError","ContextVar has no value");
    }
    if(n!=3)return so_err("TypeError","ContextVar method requires one argument");
    if(!strcmp(cmd,"ctxvar_set")){
        SORef r=so_new(PY3_SOBJ_CONTEXT_TOKEN);SOValue *t=so_get(r);
        if(!t||!so_add(t,0,cr)||!so_add(t,0,a[1])||(old&&!so_add(t,0,old)))return 0;
        if(old)ctx->items[i].v=a[2];else if(!so_add(ctx,a[1],a[2]))return 0;return r;
    }
    SOValue *t=so_get(a[2]);if(!t||t->kind!=PY3_SOBJ_CONTEXT_TOKEN)return so_err("TypeError","expected ContextVar token");
    if(t->held)return so_err("RuntimeError","token already used");
    if(t->count<2||t->items[0].v!=cr||t->items[1].v!=a[1])return so_err("ValueError","token belongs to a different context or variable");
    SORef nil=so_new(PY3_SOBJ_NONE);if(!nil)return 0;
    if(t->count==3){SORef prior=t->items[2].v;if(old)ctx->items[i].v=prior;else if(!so_add(ctx,a[1],prior))return 0;}
    else if(old){memmove(ctx->items+i,ctx->items+i+1,(ctx->count-i-1)*sizeof(SOPair));ctx->count--;ctx->version++;}
    t->held=1;return nil;
}
/* Opt-in diagnostic only. Bounded per-thread history of primitive names and
 * opaque reference metadata. Never retains object references or payloads.
 * The store/GC/primitive semantics and the shared worker ABI are unchanged. */
#define SO_TRACE_HISTORY 32u
#define SO_TRACE_OPERANDS 3u
typedef struct { SORef ref; int kind; size_t slots; } SOTraceRef;
typedef struct { char command[97]; size_t argc; SOTraceRef args[SO_TRACE_OPERANDS], result; } SOTraceRow;
static _Thread_local SOTraceRow so_trace_history[SO_TRACE_HISTORY];
static _Thread_local size_t so_trace_next=0,so_trace_count=0;
static inline const char *so_trace_kind(int kind){
    static const char *const names[]={"NONE", "BOOL", "INT", "STR", "PATH", "LIST", "TUPLE", "DICT", "SET", "FRAME", "OBJECT", "LOCK", "VIEW", "ITER", "EXC", "ERROR", "PARSER", "QUEUE", "BIGINT", "ENUMERATE", "BYTES", "KEY", "EVENT", "THREAD", "FILE", "FLOAT", "COMPLEX", "CALLBACK", "DATETIME", "TIMEZONE", "DURATION", "WS_SERVER", "WS_CONNECTION", "WS_RESPONSE", "FDB_DATABASE", "FDB_TRANSACTION", "FDB_FUTURE", "WS_SEND", "LAB_ID_PATTERN", "FDB_MODULE", "FDB_TUPLE_MODULE", "TASK_LOCAL", "FDB_METHOD", "ENV", "RANDOM", "DECIMAL", "GENERATOR", "MODULE", "CONDITION", "SYNC_WAIT", "REGEX", "MATCH", "BYTEARRAY", "WTEXT", "SQL_CONNECTION", "SQL_CURSOR", "SQL_ROW", "SQL_ROW_FACTORY", "UUID", "STAT", "TLS_CONTEXT", "AESGCM", "X509_NAME_ATTR", "X509_NAME", "X509_BASIC", "X509_BUILDER", "X509_CERT", "CONTEXT_VAR", "CONTEXT", "CONTEXT_TOKEN", "CONTEXT_ENTRY"};
    return kind>=0&&(size_t)kind<sizeof(names)/sizeof(names[0])?names[kind]:"INVALID";
}
static inline SOTraceRef so_trace_ref(SORef ref){
    SOValue *v=so_get(ref);return (SOTraceRef){ref,v?(int)v->kind:-1,v?v->count:0};
}
static inline void so_trace_command(SOTraceRow *row,const char *cmd){
    size_t i=0;for(;cmd[i]&&i<sizeof(row->command)-1;i++){
        unsigned char c=(unsigned char)cmd[i];row->command[i]=((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||strchr("_:.@-",c))?(char)c:'?';
    }row->command[i]=0;
}
static inline void so_trace_args(SOTraceRow *row,const SORef *args,size_t n){
    row->argc=n;for(size_t i=0;i<n&&i<SO_TRACE_OPERANDS;i++)row->args[i]=so_trace_ref(args[i]);
}
static inline void so_trace_print_ref(SOTraceRef r){fprintf(stderr,"%u:%s:%zu",r.ref,so_trace_kind(r.kind),r.slots);}
static inline void so_trace_record(SOTraceRow *row,SORef r){
    row->result=so_trace_ref(r);so_trace_history[so_trace_next]=*row;
    so_trace_next=(so_trace_next+1)%SO_TRACE_HISTORY;if(so_trace_count<SO_TRACE_HISTORY)so_trace_count++;
}
static inline void so_trace_failure(const SOTraceRow *row,const char *stage){
    fprintf(stderr,"PY3_SERVICE_PRIMITIVE_FAILURE command=%s objects=%zu/%u bytes=%zu/%u stage=%s argc=%zu",row->command,so_live_objects,SO_MAX_OBJECTS,so_bytes,SO_MAX_HEAP_BYTES,stage,row->argc);
    for(size_t i=0;i<row->argc&&i<SO_TRACE_OPERANDS;i++){fprintf(stderr," arg%zu=",i);so_trace_print_ref(row->args[i]);}fputc('\n',stderr);
    for(size_t i=0;i<so_trace_count;i++){
        const SOTraceRow *prior=&so_trace_history[(so_trace_next+SO_TRACE_HISTORY-so_trace_count+i)%SO_TRACE_HISTORY];
        fprintf(stderr,"PY3_SERVICE_PRIMITIVE_CONTEXT back=%zu command=%s argc=%zu",so_trace_count-i,prior->command,prior->argc);
        for(size_t j=0;j<prior->argc&&j<SO_TRACE_OPERANDS;j++){fprintf(stderr," arg%zu=",j);so_trace_print_ref(prior->args[j]);}
        fputs(" result=",stderr);so_trace_print_ref(prior->result);fputc('\n',stderr);
    }
}
/* Optional exception tracing. A Python exception is a successfully encoded
 * ERROR reference, not a failed C dispatch. Record the first observation of
 * each error identity under the existing arena lock. No message, operand
 * content, signature, request body, or bearer credential is emitted. */
#define SO_ERROR_TRACE_LIMIT 256u
static SORef so_error_trace_seen[SO_ERROR_TRACE_LIMIT];
static unsigned so_error_trace_count=0;
static inline void so_trace_exception(const SOTraceRow *row,SORef ref){
    SOValue *v=so_get(ref);
    if(!v||v->kind!=PY3_SOBJ_ERROR)return;
    if(so_error_trace_count>=SO_ERROR_TRACE_LIMIT){
        if(so_error_trace_count==SO_ERROR_TRACE_LIMIT){
            fputs("PY3_SERVICE_EXCEPTION_TRACE_LIMIT reached=256\n",stderr);
            so_error_trace_count++;
        }
        return;
    }
    for(unsigned i=0;i<so_error_trace_count;i++)if(so_error_trace_seen[i]==ref)return;
    so_error_trace_seen[so_error_trace_count++]=ref;
    SOTraceRow type={0};so_trace_command(&type,v->tag?v->tag:"unknown");
    fprintf(stderr,"PY3_SERVICE_EXCEPTION command=%s error_ref=%u class=%s argc=%zu",row->command,ref,type.command,row->argc);
    for(size_t i=0;i<row->argc&&i<SO_TRACE_OPERANDS;i++){fprintf(stderr," arg%zu=",i);so_trace_print_ref(row->args[i]);}fputc('\n',stderr);
    size_t context=so_trace_count<8?so_trace_count:8;
    for(size_t i=0;i<context;i++){
        const SOTraceRow *prior=&so_trace_history[(so_trace_next+SO_TRACE_HISTORY-context+i)%SO_TRACE_HISTORY];
        fprintf(stderr,"PY3_SERVICE_EXCEPTION_CONTEXT error_ref=%u back=%zu command=%s argc=%zu",ref,context-i,prior->command,prior->argc);
        for(size_t j=0;j<prior->argc&&j<SO_TRACE_OPERANDS;j++){fprintf(stderr," arg%zu=",j);so_trace_print_ref(prior->args[j]);}
        fputs(" result=",stderr);so_trace_print_ref(prior->result);fputc('\n',stderr);
    }
}
static inline int py3_service_objects(const char *cmd,size_t n,const char *payload,size_t m,char **out,size_t *len){
    *out=NULL;*len=0;if(!py3_ascii(cmd,n)||!so_ascii(payload,m)||n>1024)return 0;
    if(pthread_mutex_lock(&so_guard))return 0;int ok=0;SORef r=0;char *copy=NULL;
    const char *trace_env=getenv("PY3_SERVICE_FAILURE_TRACE");int failure_tracing=trace_env&&!strcmp(trace_env,"1");
    const char *exception_env=getenv("PY3_SERVICE_EXCEPTION_TRACE");int exception_tracing=exception_env&&!strcmp(exception_env,"1");
    int tracing=failure_tracing||exception_tracing;
    SOTraceRow trace_row={0};const char *trace_stage="raw";
    if(tracing)so_trace_command(&trace_row,cmd);else so_trace_next=so_trace_count=0;
    if(!strncmp(cmd,"gc_",3)){ok=so_gc_command(cmd,payload,out,len);goto done;}
    if(!strcmp(cmd,"text")){r=so_text(PY3_SOBJ_STR,payload);goto result;}
    if(!strcmp(cmd,"integer")){r=so_exact_int(payload);goto result;}
    if(!strcmp(cmd,"float_bits")||!strcmp(cmd,"complex_bits")){
        int is_complex=!strcmp(cmd,"complex_bits");if(m!=(size_t)(is_complex?32:16)||sizeof(double)!=8)goto done;
        uint64_t bits[2]={0,0};for(size_t i=0;i<m;i++){int h=so_hex(payload[i]);if(h<0)goto done;bits[i/16]=(bits[i/16]<<4)|(unsigned)h;}
        double real,imag;memcpy(&real,bits,sizeof(real));memcpy(&imag,bits+1,sizeof(imag));r=so_real_new(is_complex?PY3_SOBJ_COMPLEX:PY3_SOBJ_FLOAT,real,imag);goto result;}

    if(!strcmp(cmd,"bytes")||!strcmp(cmd,"text_hex")){if(m%2)goto done;unsigned char *p=malloc(m/2+1);if(!p)goto done;int valid=1;for(size_t i=0;i<m/2;i++){int a=so_hex(payload[i*2]),b=so_hex(payload[i*2+1]);if(a<0||b<0){valid=0;break;}p[i]=(unsigned char)(a*16+b);}if(valid)r=!strcmp(cmd,"bytes")?so_bytes_new(p,m/2):so_utf8_decode((char*)p,m/2,0);free(p);goto result;}
    /* Module metadata is resolved in the deployed runtime, not from a
     * Windows build-host or temporary staging path. */
    if(!strcmp(cmd,"module_file")){if(!*payload||*payload=='/'||strstr(payload,".."))goto done;const char *root=getenv("PY3_SERVICE_SOURCE_ROOT");char *cwd=NULL;if(!root){cwd=getcwd(NULL,0);root=cwd;}char *joined=NULL;size_t k=0;if(root&&*root=='/'&&py3_ascii(root,strlen(root))&&py3_path_join(root,strlen(root),payload,m,&joined,&k)){r=so_text(PY3_SOBJ_STR,joined);free(joined);}free(cwd);goto result;}
    trace_stage="parse_refs";copy=strdup(payload);if(!copy)goto done;SORef args[SO_MAX_SLOTS];size_t count;
    if(!so_parse_refs(copy,args,&count)){if(tracing)so_trace_args(&trace_row,args,count);goto done;}
    trace_stage="dispatch";if(tracing)so_trace_args(&trace_row,args,count);
    {int handled=0;r=so_context_dispatch(cmd,args,count,&handled);if(handled)goto result;}
    if(!strcmp(cmd,"task_local")&&!count){r=so_new(PY3_SOBJ_TASK_LOCAL);goto result;}
    if(!strncmp(cmd,"ctx_",4)&&count>=2){
        SOValue *local=so_get(args[1]);
        if(local&&local->kind==PY3_SOBJ_TASK_LOCAL){r=so_task_local_attr(cmd+4,args,count);goto result;}
        /* Ordinary attributes still go through existing dispatch, including
         * WebSocket and FDB resource adapters. */
        cmd+=4;count--;memmove(args,args+1,count*sizeof(*args));
    }

    if(!strcmp(cmd,"scalar_kind")&&count==1){SOValue *v=so_get(args[0]);const char *kind=v->kind==PY3_SOBJ_DECIMAL?"d":v->kind==PY3_SOBJ_NONE?"n":v->kind==PY3_SOBJ_BOOL?"b":so_integer(v)?"i":so_is_text(v)?"s":NULL;if(kind)ok=py3_copy(kind,1,out,len);goto done;}
    if(!strcmp(cmd,"scalar_text")&&count==1){SOValue *v=so_get(args[0]);if(so_is_text(v))ok=py3_copy(v->text,strlen(v->text),out,len);goto done;}
    if(!strcmp(cmd,"inttext")&&count==1){SOValue *v=so_get(args[0]);if(so_integer(v)){char buf[32];const char *t=v->kind==PY3_SOBJ_BIGINT?v->text:buf;if(v->kind!=PY3_SOBJ_BIGINT)snprintf(buf,sizeof(buf),"%lld",v->num);ok=py3_copy(t,strlen(t),out,len);}goto done;}
    if(!strcmp(cmd,"gen_end")&&count==1){SOValue *g=so_get(args[0]);if(!g||g->kind!=PY3_SOBJ_GENERATOR||!g->held)goto done;g->held=0;g->exhausted=1;g->count=0;ok=py3_copy("n",1,out,len);goto done;}
    if(!strcmp(cmd,"next")&&count==1){SOValue *it=so_get(args[0]);if(it->kind==PY3_SOBJ_SQL_CURSOR){r=so_sql_fetch(it);SOValue *v=so_get(r);if(v&&v->kind==PY3_SOBJ_NONE){ok=py3_copy("n",1,out,len);goto done;}goto result;}if(it->kind==PY3_SOBJ_ENUMERATE){SOValue *v=so_get(it->items[0].v);size_t size=so_binary(v)?(size_t)v->num:so_is_text(v)?strlen(v->text):v->count;size_t index=it->cursor;if(it->exhausted||index>=size){it->exhausted=1;ok=py3_copy("n",1,out,len);goto done;}
        long long counter;if(index>LLONG_MAX||__builtin_add_overflow(it->num,(long long)index,&counter))goto done;SORef item;if(so_is_text(v)){char t[2]={v->text[index],0};item=so_text(PY3_SOBJ_STR,t);}else if(so_binary(v))item=so_num(PY3_SOBJ_INT,(unsigned char)v->text[index]);else item=v->items[index].v;
        r=so_new(PY3_SOBJ_TUPLE);SOValue *t=so_get(r);SORef number=so_num(PY3_SOBJ_INT,counter);if(!t||!number||!item||!so_add(t,0,number)||!so_add(t,0,item))r=0;else it->cursor++;goto result;}
        if(it->kind!=PY3_SOBJ_ITER){r=so_err("TypeError","object is not an iterator");goto result;}
        if(it->held==-2){
            if(it->exhausted||!it->count){it->exhausted=1;ok=py3_copy("n",1,out,len);goto done;}
            for(size_t j=0;j<it->count;j++){SOValue *seq=so_get(it->items[j].v);if(!seq)goto done;if(it->cursor>=seq->count){it->exhausted=1;ok=py3_copy("n",1,out,len);goto done;}}
            r=so_new(PY3_SOBJ_TUPLE);SOValue *tuple=so_get(r);if(!tuple)goto done;
            for(size_t j=0;j<it->count;j++)if(!so_add(tuple,0,so_get(it->items[j].v)->items[it->cursor].v)){r=0;goto result;}
            it->cursor++;goto result;
        }
        if(it->held==-1){
            SOValue *seq=so_get((SORef)it->num);if(!seq)goto done;
            if(it->exhausted||!it->cursor||it->cursor>seq->count){it->exhausted=1;ok=py3_copy("n",1,out,len);goto done;}
            r=seq->items[--it->cursor].v;goto result;
        }
        SOValue *v=so_get((SORef)it->num);int view=v->kind==PY3_SOBJ_VIEW?1+v->held:0;if(view)v=so_get((SORef)v->num);
        if(v->kind==PY3_SOBJ_QUEUE&&v->queue&&v->queue->deque){Py3Queue *q=v->queue;if(it->version!=v->version){r=so_err("RuntimeError","deque mutated during iteration");goto result;}pthread_mutex_lock(&q->lock);if(it->exhausted||it->cursor>=q->count){it->exhausted=1;pthread_mutex_unlock(&q->lock);ok=py3_copy("n",1,out,len);goto done;}PQItem *item=&q->items[(q->head+it->cursor++)%q->cap];int good=so_ref(item->data,&r);pthread_mutex_unlock(&q->lock);if(!good)r=0;goto result;}
        if(!it->exhausted&&(v->kind==PY3_SOBJ_DICT||v->kind==PY3_SOBJ_SET)&&it->version!=v->version){r=so_err("RuntimeError","dictionary changed during iteration");goto result;}
        size_t size=so_binary(v)?(size_t)v->num:v->kind==PY3_SOBJ_STR?strlen(v->text):v->count;if(it->exhausted||it->cursor>=size){it->exhausted=1;ok=py3_copy("n",1,out,len);goto done;}size_t i=it->cursor++;
        if(view==2)r=v->items[i].k;else if(view==3)r=v->items[i].v;else if(view){r=so_new(PY3_SOBJ_TUPLE);SOValue *t=so_get(r);if(!t||!so_add(t,0,v->items[i].k)||!so_add(t,0,v->items[i].v))r=0;}
        else if(v->kind==PY3_SOBJ_DICT)r=v->items[i].k;else if(v->kind==PY3_SOBJ_STR){char b[2]={v->text[i],0};r=so_text(PY3_SOBJ_STR,b);}else if(so_binary(v))r=so_num(PY3_SOBJ_INT,(unsigned char)v->text[i]);else r=v->items[i].v;goto result;}
    if(!strcmp(cmd,"probe")&&count==1){SOBuf buf={0};SOValue *v=so_get(args[0]);int good=v->kind==PY3_SOBJ_ERROR?so_bs(&buf,"ERR:")&&so_bs(&buf,v->tag)&&so_bc(&buf,':')&&so_buf(&buf,v->text,so_message_size(v)):so_bs(&buf,"OK:")&&so_probe(&buf,args[0],0);if(good)ok=so_copy(buf.p,buf.n,out,len);free(buf.p);goto done;}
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
    if((!strcmp(cmd,"file_flock_ex_poll")||!strcmp(cmd,"file_flock_unlock"))&&count==1){
        int pending=0;r=so_file_flock(so_get(args[0]),!strcmp(cmd,"file_flock_ex_poll"),&pending);
        if(pending){ok=py3_copy("n",1,out,len);goto done;}goto result;
    }
    if(!strcmp(cmd,"duration_deadline")&&count==1){SOValue *v=so_get(args[0]);double sec,im;if(!so_real_parts(v,&sec,&im)||im||!isfinite(sec)||sec<0||sec>86400){r=so_err("ValueError","invalid duration");goto result;}r=so_num(PY3_SOBJ_INT,so_ws_clock()+(long long)ceil(sec*1000));goto result;}
    if(!strcmp(cmd,"sleep_poll")&&count==1){SOValue *d=so_get(args[0]);if(!so_is_number(d))goto done;if(so_ws_clock()<d->num){ok=py3_copy("n",1,out,len);goto done;}r=so_new(PY3_SOBJ_NONE);goto result;}
    if(!strcmp(cmd,"timer_poll")&&count==1){SOValue *t=so_get(args[0]);if(t->kind!=PY3_SOBJ_THREAD||t->held!=1)goto done;if(t->timer&&!t->timer_cancelled&&so_ws_clock()<t->timer_due){ok=py3_copy("n",1,out,len);goto done;}int fire=!t->timer||!t->timer_cancelled;t->timer_fired=fire;r=so_num(PY3_SOBJ_BOOL,fire);goto result;}
    if(!strcmp(cmd,"thread_join_deadline")&&count==1){SOValue *v=so_get(args[0]);if(v->kind==PY3_SOBJ_NONE){r=args[0];goto result;}double sec,im;if(!so_real_parts(v,&sec,&im)||im||!isfinite(sec)||sec>86400){r=so_err("ValueError","invalid join timeout");goto result;}long long now=so_ws_clock();if(now<0)goto done;r=so_num(PY3_SOBJ_INT,now+(long long)ceil(fmax(0,sec)*1000));goto result;}
    if(!strcmp(cmd,"thread_join_until")&&count==2){SOValue *t=so_get(args[0]),*d=so_get(args[1]);if(t->kind!=PY3_SOBJ_THREAD||(d->kind!=PY3_SOBJ_NONE&&d->kind!=PY3_SOBJ_INT)){r=so_err("TypeError","expected thread and deadline");goto result;}if(!t->tag){r=so_err("RuntimeError","cannot join runtime-owned thread");goto result;}if(!t->held){r=so_err("RuntimeError","cannot join thread before it is started");goto result;}if(t->held==1&&(d->kind==PY3_SOBJ_NONE||so_ws_clock()<d->num)){ok=py3_copy("n",1,out,len);goto done;}if(t->held==2&&t->num)goto done;r=so_new(PY3_SOBJ_NONE);goto result;}
    if(!strcmp(cmd,"sync_wait_begin")&&count==3){r=so_sync_wait_begin(so_get(args[0]),so_module_context(so_get(args[1])),so_get(args[2]));goto result;}
    if(!strcmp(cmd,"sync_wait_poll")&&count==1){int pending=0;r=so_sync_wait_poll(so_get(args[0]),&pending);if(pending){ok=py3_copy("n",1,out,len);goto done;}goto result;}
    if(!strcmp(cmd,"condition_notify_all")&&count==2){SOValue *v=so_get(args[0]),*lock=so_condition_lock(v);SORef owner=so_module_context(so_get(args[1]));
        if(!v||v->kind!=PY3_SOBJ_CONDITION||!lock||!owner){r=so_err("TypeError","expected condition and task frame");goto result;}
        if(!lock->held||lock->task_owner!=owner){r=so_err("RuntimeError","cannot notify on un-acquired lock");goto result;}
        long long now=so_ws_clock();if(now<0)goto done;so_sync_notify(v,now);r=so_new(PY3_SOBJ_NONE);goto result;}
    if((!strcmp(cmd,"lock_poll")||!strcmp(cmd,"task_lock_try")||!strcmp(cmd,"task_lock_release"))&&count==2){SOValue *v=so_condition_lock(so_get(args[0]));SORef owner=so_module_context(so_get(args[1]));
        if(v&&v->kind==PY3_SOBJ_BOUNDED_SEMAPHORE&&owner){
            if(!strcmp(cmd,"task_lock_release")){if(v->num>=v->held){r=so_err("ValueError","Semaphore released too many times");goto result;}v->num++;r=so_new(PY3_SOBJ_NONE);goto result;}
            int attempt=!strcmp(cmd,"task_lock_try");if(!v->num){if(attempt){r=so_num(PY3_SOBJ_BOOL,0);goto result;}ok=py3_copy("n",1,out,len);goto done;}
            v->num--;r=attempt?so_num(PY3_SOBJ_BOOL,1):so_new(PY3_SOBJ_NONE);goto result;
        }
        if(!v||v->kind!=PY3_SOBJ_LOCK||!owner){r=so_err("TypeError","expected lock and task frame");goto result;}
        int attempt=!strcmp(cmd,"task_lock_try"),acquire=attempt||!strcmp(cmd,"lock_poll");pthread_mutex_lock(&v->lock);
        if(acquire){if(v->held&&(!v->recursive_lock||v->task_owner!=owner)){pthread_mutex_unlock(&v->lock);if(attempt){r=so_num(PY3_SOBJ_BOOL,0);goto result;}ok=py3_copy("n",1,out,len);goto done;}if(v->held==INT_MAX){pthread_mutex_unlock(&v->lock);goto done;}v->held++;v->task_owner=owner;}
        else{if(!v->held||(v->recursive_lock&&v->task_owner!=owner)){pthread_mutex_unlock(&v->lock);r=so_err("RuntimeError","release unowned lock");goto result;}if(!--v->held){v->task_owner=0;pthread_cond_signal(&v->cond);}}
        pthread_mutex_unlock(&v->lock);r=attempt?so_num(PY3_SOBJ_BOOL,1):so_new(PY3_SOBJ_NONE);goto result;}
    if(!strcmp(cmd,"join_poll")&&count==1){SOValue *v=so_get(args[0]);int pending=0;
        if(v->kind==PY3_SOBJ_THREAD){if(!v->tag){r=so_err("RuntimeError","cannot join runtime-owned thread");goto result;}pthread_mutex_lock(&v->lock);int state=v->held,failed=v->num;pthread_mutex_unlock(&v->lock);
            if(!state){r=so_err("RuntimeError","cannot join thread before it is started");goto result;}
            if(state==1)pending=1;else if(failed)goto done;
        }else if(v->kind==PY3_SOBJ_QUEUE&&v->queue&&!v->queue->deque){Py3Queue *q=v->queue;pthread_mutex_lock(&q->lock);pending=q->unfinished!=0;pthread_mutex_unlock(&q->lock);}
        else {r=so_err("TypeError","expected thread or queue");goto result;}
        if(pending){ok=py3_copy("n",1,out,len);goto done;}
        r=so_new(PY3_SOBJ_NONE);goto result;}
    if(!strcmp(cmd,"join_any")&&count==1&&so_get(args[0])->kind==PY3_SOBJ_THREAD){SOValue *v=so_get(args[0]);if(!v->tag){r=so_err("RuntimeError","cannot join runtime-owned thread");goto result;}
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
        r=so_url_dispatch(attr,args,1,&handled,&pending);if(!handled)r=so_ws_dispatch(attr,args,1,&handled,&pending);if(pending)goto done;if(!handled)r=so_fdb_dispatch(attr,args,1,&handled,&pending);if(pending)goto done;if(!handled)r=so_primitive(attr,args,1);
        SOValue *v=so_get(r);if(v&&v->kind==PY3_SOBJ_ERROR&&!strcmp(v->tag,"AttributeError"))r=args[2];goto result;}
    /* Entry-listener safepoint: no active callback, pump, timer, or native
     * wait is allowed. Collection happens before accept creates a handle,
     * never between handing a connection to Bend and registering its task.
     * The emitter admits this command only at a proven entry-frame boundary. */
    if(!strcmp(cmd,"ws_accept_rooted_poll")&&count==2){
        SOValue *server=so_get(args[0]),*frame=so_get(args[1]);
        if(!server||server->kind!=PY3_SOBJ_WS_SERVER||!frame||frame->kind!=PY3_SOBJ_FRAME)goto done;
        if(!so_gc_global&&!so_pending_waits&&!so_active_tasks&&!so_active_pumps&&(so_live_objects>=8192||so_bytes>=12u*1024u*1024u)){
            size_t before_objects=so_live_objects,before_bytes=so_bytes;
            if(!so_collect_roots_quiescent(args,2))goto done;
            const char *trace=getenv("PY3_SERVICE_GC_TRACE");
            if(trace&&!strcmp(trace,"1"))fprintf(stderr,"SEH_IDLE_GC %zu %zu %zu %zu\n",before_objects,so_live_objects,before_bytes,so_bytes);
        }
        int handled=0,pending=0;r=so_ws_dispatch("ws_accept_poll",args,1,&handled,&pending);
        if(pending){ok=py3_copy("n",1,out,len);goto done;}goto result;
    }
    {int handled=0;r=so_sql_dispatch(cmd,args,count,&handled);if(handled)goto result;}
    /* Inbound header aliases precede the outbound URL adapter, which
     * reserves url_get_all. Other receiver types keep existing dispatch. */
    {int handled=0;r=so_http_header_object_dispatch(cmd,args,count,&handled);if(handled)goto result;}
    {int handled=0,pending=0;r=so_process_dispatch(cmd,args,count,&handled,&pending);if(pending){ok=py3_copy("n",1,out,len);goto done;}if(handled)goto result;}
    {int handled=0,pending=0;r=so_url_dispatch(cmd,args,count,&handled,&pending);if(pending){ok=py3_copy("n",1,out,len);goto done;}if(handled)goto result;}
    {int handled=0,pending=0;r=so_ws_open_dispatch(cmd,args,count,&handled,&pending);if(pending){ok=py3_copy("n",1,out,len);goto done;}if(handled)goto result;}
    {int handled=0,pending=0;r=so_tcp_dispatch(cmd,args,count,&handled,&pending);if(pending){ok=py3_copy("n",1,out,len);goto done;}if(handled)goto result;}
    {int handled=0,pending=0;r=so_http_dispatch(cmd,args,count,&handled,&pending);if(pending){ok=py3_copy("n",1,out,len);goto done;}if(handled)goto result;}
    {int handled=0,pending=0;r=so_ws_dispatch(cmd,args,count,&handled,&pending);if(pending){ok=py3_copy("n",1,out,len);goto done;}if(handled)goto result;}
    {int handled=0,pending=0;r=so_fdb_dispatch(cmd,args,count,&handled,&pending);if(pending){ok=py3_copy("n",1,out,len);goto done;}if(handled)goto result;}
    r=so_primitive(cmd,args,count);
result:if(r){trace_stage="encode_result";ok=so_out(r,out,len);}
done:if(tracing){if(ok){if(exception_tracing)so_trace_exception(&trace_row,r);so_trace_record(&trace_row,r);}else if(failure_tracing)so_trace_failure(&trace_row,trace_stage);}
    free(copy);pthread_mutex_unlock(&so_guard);return ok;
}
#endif
