/* FoundationDB 7.4 native C ABI. No CPython, fallback database or automatic
 * application retry. Pending futures are polled outside the Bend continuation;
 * transaction completion remains an explicit application decision.
 * Direct ABI and closed lexical callback driver; dynamic SDK/module
 * attributes and complete Stable Hub store parity are separate gates. */
#ifndef PY3_SERVICE_FOUNDATIONDB_H
#define PY3_SERVICE_FOUNDATIONDB_H
#include <dlfcn.h>
#include <stdatomic.h>
#define SO_FDB_KEY_MAX 10000
#define SO_FDB_VALUE_MAX 100000
#define SO_FDB_VERSION 740
#define SO_FDB_OPTION_TIMEOUT 500
#define SO_FDB_OPTION_RETRY_LIMIT 501
#pragma pack(push,4)
typedef struct { const uint8_t *key; int key_length; const uint8_t *value; int value_length; } SOFdbKV;
#pragma pack(pop)
typedef struct {
    void *library;
    int (*select_version)(int,int),(*setup)(void),(*run)(void),(*stop)(void);
    const char *(*error)(int);
    int (*open)(const char *,void **),(*transaction)(void *,void **);
    void (*db_destroy)(void *),(*tx_destroy)(void *),(*future_destroy)(void *);
    int (*option)(void *,int,const uint8_t *,int);
    void *(*get)(void *,const uint8_t *,int,int),*(*commit)(void *),*(*on_error)(void *,int);
    void (*set)(void *,const uint8_t *,int,const uint8_t *,int),(*clear)(void *,const uint8_t *,int);
    void *(*range)(void *,const uint8_t *,int,int,int,const uint8_t *,int,int,int,int,int,int,int,int,int);
    int (*ready)(void *),(*future_error)(void *),(*value)(void *,int *,const uint8_t **,int *),(*kv)(void *,const SOFdbKV **,int *,int *);
    pthread_t thread;
    int started,attempted;
    atomic_int exited;
} SOFdbAPI;
static SOFdbAPI so_fdb={0};
static inline SORef so_fdb_error(int code){
    const char *message=so_fdb.error?so_fdb.error(code):"FoundationDB native client error";
    SORef r=so_err("FDBError",message?message:"FoundationDB native client error");
    SOValue *v=so_get(r);if(v)v->num=code;return r;
}
static void *so_fdb_network(void *unused){(void)unused;so_fdb.run();atomic_store(&so_fdb.exited,1);return NULL;}
static void so_fdb_shutdown(void){if(so_fdb.started){so_fdb.stop();pthread_join(so_fdb.thread,NULL);so_fdb.started=0;}}
static inline SORef so_fdb_start(SOValue *version){
    if(!version||version->kind!=PY3_SOBJ_INT||version->num!=SO_FDB_VERSION)return so_err("ValueError","only FoundationDB API 740 is reviewed");
    if(so_fdb.started&&!atomic_load(&so_fdb.exited))return so_new(PY3_SOBJ_NONE);
    if(so_fdb.attempted)return so_err("RuntimeError","FoundationDB client initialization failed or network stopped");
    so_fdb.attempted=1;so_fdb.library=dlopen("libfdb_c.so",RTLD_NOW|RTLD_LOCAL);
    if(!so_fdb.library)return so_err("ImportError","FoundationDB native client libfdb_c.so unavailable");
    #define FDB_SYM(field,name) do { *(void **)(&so_fdb.field)=dlsym(so_fdb.library,name);if(!so_fdb.field)goto unavailable; } while(0)
    FDB_SYM(select_version,"fdb_select_api_version_impl");FDB_SYM(setup,"fdb_setup_network");FDB_SYM(run,"fdb_run_network");FDB_SYM(stop,"fdb_stop_network");FDB_SYM(error,"fdb_get_error");
    FDB_SYM(open,"fdb_create_database");FDB_SYM(transaction,"fdb_database_create_transaction");FDB_SYM(db_destroy,"fdb_database_destroy");FDB_SYM(tx_destroy,"fdb_transaction_destroy");FDB_SYM(future_destroy,"fdb_future_destroy");
    FDB_SYM(option,"fdb_transaction_set_option");FDB_SYM(get,"fdb_transaction_get");FDB_SYM(set,"fdb_transaction_set");FDB_SYM(clear,"fdb_transaction_clear");FDB_SYM(commit,"fdb_transaction_commit");FDB_SYM(on_error,"fdb_transaction_on_error");FDB_SYM(range,"fdb_transaction_get_range");
    FDB_SYM(ready,"fdb_future_is_ready");FDB_SYM(future_error,"fdb_future_get_error");FDB_SYM(value,"fdb_future_get_value");FDB_SYM(kv,"fdb_future_get_keyvalue_array");
    #undef FDB_SYM
    {int err=so_fdb.select_version(SO_FDB_VERSION,SO_FDB_VERSION);if(err)return so_fdb_error(err);err=so_fdb.setup();if(err)return so_fdb_error(err);}
    if(pthread_create(&so_fdb.thread,NULL,so_fdb_network,NULL)){so_fdb.stop();return so_err("RuntimeError","FoundationDB network thread creation failed");}
    so_fdb.started=1;if(atexit(so_fdb_shutdown)){so_fdb_shutdown();return so_err("RuntimeError","FoundationDB shutdown registration failed");}return so_new(PY3_SOBJ_NONE);
unavailable:
    /* No API was activated. Do not retain half-resolved symbols. */
    dlclose(so_fdb.library);so_fdb.library=NULL;so_fdb.error=NULL;return so_err("ImportError","FoundationDB API 740 symbols unavailable");
}
static inline void so_fdb_destroy(SOValue *v){
    if(!v||!v->fdb_handle)return;
    if(v->kind==PY3_SOBJ_FDB_FUTURE)so_fdb.future_destroy(v->fdb_handle);
    else if(v->kind==PY3_SOBJ_FDB_TRANSACTION)so_fdb.tx_destroy(v->fdb_handle);
    else if(v->kind==PY3_SOBJ_FDB_DATABASE)so_fdb.db_destroy(v->fdb_handle);
    v->fdb_handle=NULL;
}
static inline SORef so_fdb_resource(enum SOKind kind,void *handle,SORef owner,long long mode){
    if(!handle)return so_err("RuntimeError","FoundationDB returned a null handle");
    SORef r=so_num(kind,mode);SOValue *v=so_get(r);
    if(!v){if(kind==PY3_SOBJ_FDB_FUTURE)so_fdb.future_destroy(handle);else if(kind==PY3_SOBJ_FDB_TRANSACTION)so_fdb.tx_destroy(handle);else so_fdb.db_destroy(handle);return 0;}
    v->fdb_handle=handle;if(owner&&!so_add(v,0,owner)){so_fdb_destroy(v);return 0;}return r;
}
/* Ordered tuple layer: flat ASCII str/bytes, None, bool and signed i64.
 * Keys must preserve the existing FDB byte namespace; reject all other types
 * instead of substituting JSON or changing their sort order. */
static inline int so_fdb_tuple_element(SOBuf *out,SOValue *v){
    if(!v)return 0;
    if(v->kind==PY3_SOBJ_NONE)return so_bc(out,0);
    if(v->kind==PY3_SOBJ_BOOL)return so_bc(out,v->num?0x27:0x26);
    if(v->kind==PY3_SOBJ_INT){uint64_t magnitude=v->num<0?0-(uint64_t)v->num:(uint64_t)v->num;unsigned n=0;for(uint64_t t=magnitude;t;t>>=8)n++;if(!so_bc(out,(char)(0x14+(v->num<0?-(int)n:(int)n))))return 0;for(unsigned i=n;i;i--){unsigned char b=(unsigned char)(magnitude>>((i-1)*8));if(!so_bc(out,(char)(v->num<0?(b^255):b)))return 0;}return 1;}
    if(v->kind!=PY3_SOBJ_STR&&v->kind!=PY3_SOBJ_BYTES)return 0;
    size_t n=v->kind==PY3_SOBJ_BYTES?(size_t)v->num:strlen(v->text);if(n>SO_FDB_KEY_MAX||!so_bc(out,v->kind==PY3_SOBJ_BYTES?1:2))return 0;
    for(size_t i=0;i<n;i++){if(!so_bc(out,v->text[i])||(!v->text[i]&&!so_bc(out,(char)255)))return 0;}return so_bc(out,0);
}
static inline SORef so_fdb_tuple(SOValue *v,int range){
    if(!v||(v->kind!=PY3_SOBJ_TUPLE&&v->kind!=PY3_SOBJ_LIST))return so_err("TypeError","FDB tuple requires a tuple or list");
    SOBuf b={0};SORef result=0;
    for(size_t i=0;i<v->count;i++)if(!so_fdb_tuple_element(&b,so_get(v->items[i].v))||b.n>SO_FDB_KEY_MAX-(range?1:0)){result=so_err("ValueError","FDB tuple outside reviewed key domain");goto done;}
    if(!range){result=so_bytes_new(b.p?b.p:"",b.n);goto done;}
    if(!so_bc(&b,0))goto done;SORef begin=so_bytes_new(b.p,b.n);b.p[b.n-1]=(char)255;SORef end=so_bytes_new(b.p,b.n);
    result=so_new(PY3_SOBJ_OBJECT);if(!begin||!end||!result||!so_put_name(so_get(result),"start",begin)||!so_put_name(so_get(result),"stop",end))result=0;
done:free(b.p);return result;
}
static inline int so_fdb_bytes(SOValue *v,int max){return v&&v->kind==PY3_SOBJ_BYTES&&v->num>=0&&v->num<=max;}
/* Range futures own the transaction, end key, and accumulated rows in
 * their traced object edges. A page boundary is not transaction completion.
 * Continue strictly after the last returned binary key (FDB first_greater_than).
 * An unbounded Python range is admitted only up to the arena's hard row cap;
 * exceeding it fails the entire materialization rather than returning a prefix. */
static inline SORef so_fdb_range_page(SOValue *v,int *pending){
    if(v->count!=3)return 0;
    SOValue *tr=so_get(v->items[0].v),*end=so_get(v->items[1].v),*rows=so_get(v->items[2].v);
    if(!tr||!tr->fdb_handle||!end||!rows)return so_err("RuntimeError","FDB range owner unavailable");
    const SOFdbKV *kv=NULL;int count=0,more=0;
    int error=so_fdb.kv(v->fdb_handle,&kv,&count,&more);
    if(error)return so_fdb_error(error);
    if(count<0||(count&&!kv)||(size_t)count>v->cursor-rows->count)
        return so_err("RuntimeError","FDB range exceeds bounded materialization");
    if(more&&!count)return so_err("RuntimeError","FDB range continuation made no progress");
    SOValue *prior=rows->count?so_get(so_named(so_get(rows->items[rows->count-1].v),"key")):NULL;
    for(int i=0;i<count;i++){
        const SOFdbKV *x=&kv[i];
        if(x->key_length<0||x->key_length>SO_FDB_KEY_MAX||x->value_length<0||x->value_length>SO_FDB_VALUE_MAX||(!x->key&&x->key_length)||(!x->value&&x->value_length))
            return so_err("RuntimeError","FDB range item outside reviewed domain");
        if(prior){size_t n=(size_t)prior->num<(size_t)x->key_length?(size_t)prior->num:(size_t)x->key_length;int cmp=n?memcmp(prior->text,x->key,n):0;if(cmp>0||(!cmp&&prior->num>=x->key_length))return so_err("RuntimeError","FDB range keys not strictly increasing");}
        SORef item=so_new(PY3_SOBJ_OBJECT),key=so_bytes_new(x->key?x->key:(const uint8_t *)"",(size_t)x->key_length),value=so_bytes_new(x->value?x->value:(const uint8_t *)"",(size_t)x->value_length);
        if(!item||!key||!value||!so_put_name(so_get(item),"key",key)||!so_put_name(so_get(item),"value",value)||!so_add(rows,0,item))return 0;
        prior=so_get(key);
    }
    if(!more||(!(v->fdb_options&1u)&&rows->count==v->cursor))return v->items[2].v;
    if(rows->count==v->cursor)return so_err("RuntimeError","FDB unbounded range exceeds hard row cap");
    if(!prior||v->fdb_iteration>=INT_MAX)return so_err("RuntimeError","FDB range continuation exhausted");
    /* Copy page data before destroying its future; selectors use our owned key. */
    so_fdb_destroy(v);
    v->fdb_iteration++;
    v->fdb_handle=so_fdb.range(tr->fdb_handle,(const uint8_t *)prior->text,(int)prior->num,1,1,(const uint8_t *)end->text,(int)end->num,0,1,(v->fdb_options&1u)?0:(int)(v->cursor-rows->count),0,-1,(int)v->fdb_iteration,0,0);
    if(!v->fdb_handle)return so_err("RuntimeError","FoundationDB range continuation returned null");
    *pending=1;return 0;
}
static inline SORef so_fdb_future_result(SOValue *v,int *pending){
    size_t edges=v->num==2?3:1;
    if(v->count>edges)return v->items[edges].v;
    if(!v->fdb_handle)return so_err("RuntimeError","FoundationDB future released");
    if(!so_fdb.ready(v->fdb_handle)){if(atomic_load(&so_fdb.exited))return so_err("RuntimeError","FoundationDB network stopped");*pending=1;return 0;}
    int error=so_fdb.future_error(v->fdb_handle);SORef r=0;
    if(error)r=so_fdb_error(error);
    else if(v->num==1){int present=0,n=0;const uint8_t *p=NULL;error=so_fdb.value(v->fdb_handle,&present,&p,&n);r=error?so_fdb_error(error):!present?so_new(PY3_SOBJ_NONE):n<0||n>SO_FDB_VALUE_MAX?so_err("RuntimeError","FDB value length outside reviewed domain"):so_bytes_new(p?p:(const uint8_t *)"",(size_t)n);}
    else if(v->num==2){r=so_fdb_range_page(v,pending);if(*pending)return 0;}
    else r=so_new(PY3_SOBJ_NONE);
    so_fdb_destroy(v);if(r&&!so_add(v,0,r))return 0;return r;
}
static inline SORef so_fdb_dispatch(const char *cmd,SORef *args,size_t n,int *handled,int *pending){
    *handled=1;*pending=0;SOValue *x=n?so_get(args[0]):NULL,*y=n>1?so_get(args[1]):NULL,*z=n>2?so_get(args[2]):NULL;
    #define FC(s) (!strcmp(cmd,s))
    /* Module tokens are identity-bearing native objects, not interpreter
     * modules. Weak cached refs may be reclaimed when no source object owns
     * them. No Python code is executed by an import or a decorator. */
    if(FC("fdb_module")&&!n){static SORef module=0;if(!so_get(module))module=so_new(PY3_SOBJ_FDB_MODULE);return module;}
    if(FC("fdb_require_module")&&n==1)return x&&x->kind==PY3_SOBJ_FDB_MODULE?so_new(PY3_SOBJ_NONE):so_err("TypeError","expected native FDB module decorator receiver");
    if(FC("attr:tuple")&&n==1&&x->kind==PY3_SOBJ_FDB_MODULE){static SORef tuple=0;if(!so_get(tuple))tuple=so_new(PY3_SOBJ_FDB_TUPLE_MODULE);return tuple;}
    if(FC("fdb_module_api_version")&&n==2)return x->kind==PY3_SOBJ_FDB_MODULE?so_fdb_start(y):so_err("TypeError","expected native FDB module");
    if(FC("fdb_module_open")&&n==2){if(x->kind!=PY3_SOBJ_FDB_MODULE)return so_err("TypeError","expected native FDB module");return so_fdb_dispatch("fdb_open",args+1,1,handled,pending);}
    if((FC("fdb_module_pack")||FC("fdb_module_range"))&&n==2)return x->kind==PY3_SOBJ_FDB_TUPLE_MODULE?so_fdb_tuple(y,FC("fdb_module_range")):so_err("TypeError","expected native FDB tuple module");
    if(FC("fdb_tuple_pack")&&n==1)return so_fdb_tuple(x,0);
    if(FC("fdb_tuple_range")&&n==1)return so_fdb_tuple(x,1);
    if(FC("fdb_api_version")&&n==1)return so_fdb_start(x);
    if(FC("callable")&&n==1)return so_num(PY3_SOBJ_BOOL,x->kind==PY3_SOBJ_CALLBACK||x->kind==PY3_SOBJ_FDB_METHOD||(x->kind==PY3_SOBJ_TYPE_REF&&(x->num||x->enum_type)));
    if(FC("is_fdb_method")&&n==1)return so_num(PY3_SOBJ_BOOL,x->kind==PY3_SOBJ_FDB_METHOD);
    if(FC("fdb_bound_call")&&n==2){
        if(x->kind!=PY3_SOBJ_FDB_METHOD||x->count!=1||x->num<1||x->num>2)return so_err("TypeError","invalid FDB option method");
        SORef bound[]={x->items[0].v,args[1]};return so_fdb_dispatch(x->num==1?"fdb_timeout":"fdb_retry_limit",bound,2,handled,pending);
    }
    if(FC("is_fdb_error")&&n==1)return so_num(PY3_SOBJ_BOOL,x&&x->kind==PY3_SOBJ_ERROR&&x->tag&&!strcmp(x->tag,"FDBError")&&x->num>0&&x->num<=INT_MAX);
    if(FC("fdb_error_code")&&n==1){if(!x||x->kind!=PY3_SOBJ_ERROR||!x->tag||strcmp(x->tag,"FDBError")||x->num<=0||x->num>INT_MAX)return so_err("TypeError","native FDB error required");return so_num(PY3_SOBJ_INT,x->num);}
    if(FC("fdb_require_transaction")&&n==1){if(!x||x->kind!=PY3_SOBJ_FDB_TRANSACTION||!x->fdb_handle)return so_err("TypeError","expected active FDB database or transaction");return so_new(PY3_SOBJ_NONE);}
    if(FC("is_fdb_database")&&n==1)return so_num(PY3_SOBJ_BOOL,x->kind==PY3_SOBJ_FDB_DATABASE);
    if(FC("is_fdb_transaction")&&n==1)return so_num(PY3_SOBJ_BOOL,x->kind==PY3_SOBJ_FDB_TRANSACTION);
    if(FC("is_fdb_future")&&n==1)return so_num(PY3_SOBJ_BOOL,x->kind==PY3_SOBJ_FDB_FUTURE);
    if(FC("fdb_open")&&n==1){if(!so_fdb.started||atomic_load(&so_fdb.exited))return so_err("RuntimeError","FoundationDB API and network not active");if(!so_is_text(x)||!*x->text)return so_err("TypeError","explicit cluster file required");void *db=NULL;int e=so_fdb.open(x->text,&db);return e?so_fdb_error(e):so_fdb_resource(PY3_SOBJ_FDB_DATABASE,db,0,0);}
    if(FC("fdb_transaction")&&n==1&&x->kind==PY3_SOBJ_FDB_DATABASE&&x->fdb_handle){void *tr=NULL;int e=so_fdb.transaction(x->fdb_handle,&tr);return e?so_fdb_error(e):so_fdb_resource(PY3_SOBJ_FDB_TRANSACTION,tr,args[0],0);}
    if(FC("fdb_future_poll")&&n==1&&x->kind==PY3_SOBJ_FDB_FUTURE)return so_fdb_future_result(x,pending);
    if(x&&x->kind==PY3_SOBJ_FDB_TRANSACTION){
        if(FC("attr:options")&&n==1)return args[0];
        if((FC("attr:set_timeout")||FC("attr:set_retry_limit"))&&n==1){SORef r=so_num(PY3_SOBJ_FDB_METHOD,FC("attr:set_timeout")?1:2);SOValue *v=so_get(r);return v&&so_add(v,0,args[0])?r:0;}

        if((FC("fdb_timeout")||FC("fdb_retry_limit"))&&n==2&&x->fdb_handle){if(y->kind!=PY3_SOBJ_INT||y->num<(FC("fdb_timeout")?1:0)||y->num>86400000)return so_err("ValueError","FDB transaction requires bounded options");uint8_t le[8];uint64_t value=(uint64_t)y->num;for(unsigned i=0;i<8;i++)le[i]=(uint8_t)(value>>(i*8));int e=so_fdb.option(x->fdb_handle,FC("fdb_timeout")?SO_FDB_OPTION_TIMEOUT:SO_FDB_OPTION_RETRY_LIMIT,le,8);if(e)return so_fdb_error(e);x->fdb_options|=FC("fdb_timeout")?1u:2u;return so_new(PY3_SOBJ_NONE);}
        /* Native transaction methods share the actual C transaction. Neither
         * a failed commit nor an unknown result silently re-executes a body. */
        if((FC("index")&&n==2)||(FC("itemset")&&n==3)||(FC("itemdel")&&n==2)||(FC("fdb_commit")&&n==1)||(FC("fdb_on_error")&&n==2)||(FC("fdb_range")&&n==4)){
            if(!x->fdb_handle||(x->fdb_options&3u)!=3u||atomic_load(&so_fdb.exited))return so_err("RuntimeError","FoundationDB requires active network, timeout and retry limit");
            if(FC("fdb_commit"))return so_fdb_resource(PY3_SOBJ_FDB_FUTURE,so_fdb.commit(x->fdb_handle),args[0],0);
            if(FC("fdb_on_error")){if(y->kind!=PY3_SOBJ_INT||y->num<=0||y->num>INT_MAX)return so_err("TypeError","FoundationDB error code required");return so_fdb_resource(PY3_SOBJ_FDB_FUTURE,so_fdb.on_error(x->fdb_handle,(int)y->num),args[0],0);}
            if(!so_fdb_bytes(y,SO_FDB_KEY_MAX))return so_err("TypeError","bounded FoundationDB byte key required");
            if(FC("index"))return so_fdb_resource(PY3_SOBJ_FDB_FUTURE,so_fdb.get(x->fdb_handle,(const uint8_t *)y->text,(int)y->num,0),args[0],1);
            if(FC("itemset")){if(!so_fdb_bytes(z,SO_FDB_VALUE_MAX))return so_err("TypeError","bounded FoundationDB byte value required");so_fdb.set(x->fdb_handle,(const uint8_t *)y->text,(int)y->num,(const uint8_t *)z->text,(int)z->num);return so_new(PY3_SOBJ_NONE);}
            if(FC("itemdel")){so_fdb.clear(x->fdb_handle,(const uint8_t *)y->text,(int)y->num);return so_new(PY3_SOBJ_NONE);}
            SOValue *limit=so_get(args[3]);if(!so_fdb_bytes(z,SO_FDB_KEY_MAX)||limit->kind!=PY3_SOBJ_INT||limit->num<0||limit->num>SO_MAX_SLOTS)return so_err("ValueError","FDB range limit outside bounded row domain");
            SORef rows=so_new(PY3_SOBJ_LIST);if(!rows)return 0;
            SORef r=so_fdb_resource(PY3_SOBJ_FDB_FUTURE,so_fdb.range(x->fdb_handle,(const uint8_t *)y->text,(int)y->num,0,1,(const uint8_t *)z->text,(int)z->num,0,1,(int)limit->num,0,-1,1,0,0),args[0],2);
            SOValue *rv=so_get(r);if(!rv||rv->kind!=PY3_SOBJ_FDB_FUTURE)return r;
            rv->cursor=limit->num?(size_t)limit->num:SO_MAX_SLOTS;rv->fdb_options=limit->num?0:1;rv->fdb_iteration=1;
            if(!so_add(rv,0,args[2])||!so_add(rv,0,rows)){so_fdb_destroy(rv);return 0;}return r;
        }
    }
    if(FC("attr:code")&&n==1&&x->kind==PY3_SOBJ_EXC&&x->count){SOValue *error=so_get(x->items[0].v);if(error&&error->tag&&!strcmp(error->tag,"FDBError"))return so_num(PY3_SOBJ_INT,error->num);}
    *handled=0;return 0;
    #undef FC
}
#endif
