/* Native SQLite C ABI, shared by all compiled service objects. Scoped
 * DB-API support; no Python interpreter or SQL string interpolation.
 * Synchronous effects under the object arena guard: concurrent scheduling
 * and contention endurance are separate qualification requirements. */
#ifndef PY3_SERVICE_SQLITE_H
#define PY3_SERVICE_SQLITE_H
#include <dlfcn.h>
typedef struct sqlite3 SOSqlDb;
typedef struct sqlite3_stmt SOSqlStmt;
enum { SS_OK=0, SS_ERROR=1, SS_BUSY=5, SS_LOCKED=6, SS_NOMEM=7, SS_READONLY=8, SS_IOERR=10, SS_CORRUPT=11, SS_FULL=13, SS_CANTOPEN=14, SS_CONSTRAINT=19, SS_MISMATCH=20, SS_MISUSE=21, SS_RANGE=25, SS_NOTADB=26, SS_ROW=100, SS_DONE=101 };
typedef struct {
    void *lib;
    int (*open)(const char*,SOSqlDb**,int,const char*),(*close)(SOSqlDb*),(*busy_timeout)(SOSqlDb*,int);
    int (*exec)(SOSqlDb*,const char*,int(*)(void*,int,char**,char**),void*,char**),(*prepare)(SOSqlDb*,const char*,int,SOSqlStmt**,const char**);
    int (*step)(SOSqlStmt*),(*finalize)(SOSqlStmt*),(*autocommit)(SOSqlDb*),(*changes)(SOSqlDb*);
    long long (*lastid)(SOSqlDb*);
    const char *(*errmsg)(SOSqlDb*),*(*column_name)(SOSqlStmt*,int);
    int (*param_count)(SOSqlStmt*),(*bind_null)(SOSqlStmt*,int),(*bind_int)(SOSqlStmt*,int,long long),(*bind_double)(SOSqlStmt*,int,double);
    int (*bind_text)(SOSqlStmt*,int,const char*,int,void(*)(void*)),(*bind_blob)(SOSqlStmt*,int,const void*,int,void(*)(void*));
    int (*column_count)(SOSqlStmt*),(*column_type)(SOSqlStmt*,int),(*column_bytes)(SOSqlStmt*,int);
    long long (*column_int)(SOSqlStmt*,int);double (*column_double)(SOSqlStmt*,int);
    const unsigned char *(*column_text)(SOSqlStmt*,int);const void *(*column_blob)(SOSqlStmt*,int);
} SOSqlAPI;
static SOSqlAPI so_sql={0};
static int so_sql_attempted;
static inline int so_sql_init(void){
    if(so_sql_attempted)return so_sql.lib!=NULL;
    so_sql_attempted=1;so_sql.lib=dlopen("libsqlite3.so.0",RTLD_NOW|RTLD_LOCAL);if(!so_sql.lib)return 0;
#define SS_SYM(field,name) do{*(void**)(&so_sql.field)=dlsym(so_sql.lib,"sqlite3_" name);if(!so_sql.field)goto bad;}while(0)
    SS_SYM(open,"open_v2");SS_SYM(close,"close_v2");SS_SYM(busy_timeout,"busy_timeout");SS_SYM(exec,"exec");SS_SYM(prepare,"prepare_v2");SS_SYM(step,"step");SS_SYM(finalize,"finalize");SS_SYM(autocommit,"get_autocommit");SS_SYM(changes,"changes");SS_SYM(lastid,"last_insert_rowid");SS_SYM(errmsg,"errmsg");SS_SYM(param_count,"bind_parameter_count");SS_SYM(bind_null,"bind_null");SS_SYM(bind_int,"bind_int64");SS_SYM(bind_double,"bind_double");SS_SYM(bind_text,"bind_text");SS_SYM(bind_blob,"bind_blob");SS_SYM(column_count,"column_count");SS_SYM(column_type,"column_type");SS_SYM(column_bytes,"column_bytes");SS_SYM(column_name,"column_name");SS_SYM(column_int,"column_int64");SS_SYM(column_double,"column_double");SS_SYM(column_text,"column_text");SS_SYM(column_blob,"column_blob");
#undef SS_SYM
    return 1;
bad:dlclose(so_sql.lib);so_sql.lib=NULL;return 0;
}
static inline SORef so_sql_error(SOSqlDb *db,int rc){
    const char *kind="SQLiteOperationalError";
    switch(rc&255){case SS_CONSTRAINT:kind="SQLiteIntegrityError";break;case SS_MISUSE:case SS_RANGE:kind="SQLiteProgrammingError";break;case SS_CORRUPT:case SS_NOTADB:case SS_MISMATCH:kind="SQLiteDatabaseError";break;case SS_NOMEM:return so_err("MemoryError","SQLite allocation failed");}
    return so_err(kind,db?so_sql.errmsg(db):"SQLite native error");
}
static inline const char *so_sql_error_name(const char *tag){
    if(!strcmp(tag,"SQLiteOperationalError")||!strcmp(tag,"SQLiteIntegrityError")||!strcmp(tag,"SQLiteProgrammingError")||!strcmp(tag,"SQLiteDatabaseError")||!strcmp(tag,"SQLiteError"))return tag+6;
    return tag;
}
static inline int so_sql_kind(SOValue *v){return v&&(v->kind==PY3_SOBJ_SQL_CONNECTION||v->kind==PY3_SOBJ_SQL_CURSOR);}
static inline void so_sql_destroy(SOValue *v){
    if(!so_sql_kind(v)||!v->fdb_handle)return;
    if(v->kind==PY3_SOBJ_SQL_CURSOR)so_sql.finalize(v->fdb_handle);
    else so_sql.close(v->fdb_handle);
    v->fdb_handle=NULL;
}
static inline SORef so_sql_connect(SOValue *path,SOValue *timeout,SOValue *isolation){
    double sec,im;
    if(!path||!(so_text_value(path)||path->kind==PY3_SOBJ_PATH)||!path->text||
       (path->kind==PY3_SOBJ_WTEXT&&memchr(path->text,0,so_text_size(path)))||!so_real_parts(timeout,&sec,&im)||im||!isfinite(sec)||sec<0||sec>120)return so_err("TypeError","SQLite path or timeout outside reviewed domain");
    int mode=0; /* 0: legacy deferred; 1: no implicit transaction */
    if(!isolation)return so_err("TypeError","missing SQLite isolation level");
    if(isolation->kind==PY3_SOBJ_NONE)mode=1;
    else if(so_text_value(isolation)&&!strcmp(isolation->text,""))mode=0;
    else if(so_text_value(isolation)&&!strcasecmp(isolation->text,"DEFERRED"))mode=0;
    else if(so_text_value(isolation)&&!strcasecmp(isolation->text,"IMMEDIATE"))mode=2;
    else if(so_text_value(isolation)&&!strcasecmp(isolation->text,"EXCLUSIVE"))mode=3;
    else return so_err("ValueError","unsupported SQLite isolation level");
    if(!so_sql_init())return so_err("ImportError","SQLite native library libsqlite3.so.0 unavailable");
    SOSqlDb *db=NULL;int rc=so_sql.open(path->text,&db,2|4|65536,NULL); /* READWRITE|CREATE|FULLMUTEX */
    if(!rc)rc=so_sql.busy_timeout(db,(int)(sec*1000));
    if(rc){SORef r=so_sql_error(db,rc);if(db)so_sql.close(db);return r;}
    SORef r=so_new(PY3_SOBJ_SQL_CONNECTION);SOValue *v=so_get(r);if(!v){so_sql.close(db);return 0;}v->fdb_handle=db;v->fdb_options=mode;return r;
}
static inline SOSqlDb *so_sql_db(SOValue *v){
    if(v&&v->kind==PY3_SOBJ_SQL_CURSOR)v=so_get((SORef)v->num);
    return v&&v->kind==PY3_SOBJ_SQL_CONNECTION?v->fdb_handle:NULL;
}
static inline SORef so_sql_closed(void){return so_err("SQLiteProgrammingError","Cannot operate on a closed database.");}
static inline const char *so_sql_skip(const char *p){
    for(;;){while(isspace((unsigned char)*p))p++;if(!strncmp(p,"--",2)){p+=strcspn(p,"\n");continue;}if(!strncmp(p,"/*",2)){const char *q=strstr(p+2,"*/");if(q){p=q+2;continue;}}return p;}
}
static inline int so_sql_dml(const char *sql){
    const char *p=so_sql_skip(sql);const char *words[]={"INSERT","UPDATE","DELETE","REPLACE"};
    for(size_t i=0;i<4;i++){size_t n=strlen(words[i]);if(!strncasecmp(p,words[i],n)&&!isalnum((unsigned char)p[n])&&p[n]!='_')return 1;}return 0;
}
static inline int so_sql_string(SOValue *v){return so_text_value(v)&&v->text&&!memchr(v->text,0,so_text_size(v));}
static inline int so_sql_bind(SOSqlStmt *s,int index,SOValue *v){
    if(!v)return SS_MISUSE;
    switch(v->kind){case PY3_SOBJ_NONE:return so_sql.bind_null(s,index);case PY3_SOBJ_BOOL:case PY3_SOBJ_INT:return so_sql.bind_int(s,index,v->num);case PY3_SOBJ_FLOAT:return so_sql.bind_double(s,index,v->real);
    case PY3_SOBJ_STR:case PY3_SOBJ_WTEXT:return so_sql.bind_text(s,index,v->text,(int)so_text_size(v),(void(*)(void*))-1);
    case PY3_SOBJ_BYTES:case PY3_SOBJ_BYTEARRAY:return so_sql.bind_blob(s,index,v->text,(int)v->num,(void(*)(void*))-1);default:return SS_MISMATCH;}
}
static inline SORef so_sql_transaction(SOValue *v,int commit){
    SOSqlDb *db=so_sql_db(v);if(!db)return so_sql_closed();
    if(so_sql.autocommit(db))return so_new(PY3_SOBJ_NONE);
    int rc=so_sql.exec(db,commit?"COMMIT":"ROLLBACK",NULL,NULL,NULL);return rc?so_sql_error(db,rc):so_new(PY3_SOBJ_NONE);
}
static inline SORef so_sql_execute(SOValue *conn,SOValue *sql,SOValue *params){
    SOSqlDb *db=so_sql_db(conn);if(!db)return so_sql_closed();
    if(!so_sql_string(sql)||!params||(params->kind!=PY3_SOBJ_TUPLE&&params->kind!=PY3_SOBJ_LIST))return so_err("SQLiteProgrammingError","execute requires SQL text and positional parameters");
    SOSqlStmt *stmt=NULL;const char *tail=NULL;int rc=so_sql.prepare(db,sql->text,-1,&stmt,&tail);
    if(rc){if(stmt)so_sql.finalize(stmt);return so_sql_error(db,rc);}
    if(!stmt||*so_sql_skip(tail)){if(stmt)so_sql.finalize(stmt);return so_err("SQLiteProgrammingError","execute requires exactly one SQL statement");}
    int dml=so_sql_dml(sql->text);
    if(dml&&conn->fdb_options!=1&&so_sql.autocommit(db)){const char *begin=conn->fdb_options==2?"BEGIN IMMEDIATE":conn->fdb_options==3?"BEGIN EXCLUSIVE":"BEGIN";rc=so_sql.exec(db,begin,NULL,NULL,NULL);if(rc){SORef e=so_sql_error(db,rc);so_sql.finalize(stmt);return e;}}
    if((size_t)so_sql.param_count(stmt)!=params->count){so_sql.finalize(stmt);return so_err("SQLiteProgrammingError","incorrect number of SQL bindings");}
    for(size_t i=0;i<params->count;i++){SOValue *v=so_get(params->items[i].v);if(v&&v->kind==PY3_SOBJ_BIGINT){so_sql.finalize(stmt);return so_err("OverflowError","Python int too large to convert to SQLite INTEGER");}rc=so_sql_bind(stmt,(int)i+1,v);if(rc){SORef e=rc==SS_MISMATCH?so_err("SQLiteProgrammingError","unsupported SQL parameter type"):so_sql_error(db,rc);so_sql.finalize(stmt);return e;}}
    SORef r=so_new(PY3_SOBJ_SQL_CURSOR);SOValue *v=so_get(r);if(!v){so_sql.finalize(stmt);return 0;}
    v->num=conn->identity;v->fdb_handle=stmt;v->held=conn->held;v->real=-1;v->fdb_options=dml; /* row factory snapshot, rowcount, DML flag */
    rc=so_sql.step(stmt);v->fdb_iteration=rc;
    if(rc!=SS_ROW&&rc!=SS_DONE){SORef e=so_sql_error(db,rc);so_sql_destroy(v);return e;}
    if(rc==SS_DONE){if(dml)v->real=so_sql.changes(db);so_sql_destroy(v);}
    return r;
}
static inline SORef so_sql_value(SOSqlStmt *s,int i){
    switch(so_sql.column_type(s,i)){
        case 1:return so_num(PY3_SOBJ_INT,so_sql.column_int(s,i));
        case 2:{double d=so_sql.column_double(s,i);return isfinite(d)?so_real_new(PY3_SOBJ_FLOAT,d,0):so_err("OverflowError","nonfinite SQLite value outside native domain");}
        case 3:{const unsigned char *p=so_sql.column_text(s,i);int n=so_sql.column_bytes(s,i);return p?so_utf8_decode((const char*)p,(size_t)n,0):so_err("MemoryError","SQLite text unavailable");}
        case 4:{const void *p=so_sql.column_blob(s,i);int n=so_sql.column_bytes(s,i);return so_bytes_new(p?p:"",(size_t)n);}
        case 5:return so_new(PY3_SOBJ_NONE);default:return so_err("SQLiteDatabaseError","unknown SQLite column type");}
}
/* Return None on exhausted cursor. next() uses the scheduler's distinct
 * end marker; no eager materialization of a SELECT is necessary. */
static inline SORef so_sql_fetch(SOValue *v){
    SOSqlDb *db=so_sql_db(v);if(!db)return so_sql_closed();
    if(v->exhausted)return so_err("SQLiteProgrammingError","Cannot operate on a closed cursor.");
    if(!v->fdb_handle)return so_new(PY3_SOBJ_NONE);
    SOSqlStmt *s=v->fdb_handle;int rc=v->fdb_iteration;
    if(rc!=SS_ROW){SORef e=so_sql_error(db,rc);so_sql_destroy(v);return e;}
    SORef r=so_new(v->held?PY3_SOBJ_SQL_ROW:PY3_SOBJ_TUPLE);SOValue *row=so_get(r);if(!row)return 0;
    int count=so_sql.column_count(s);for(int i=0;i<count;i++){
        SORef value=so_sql_value(s,i),name=0;SOValue *x=so_get(value);if(!x)return 0;if(x->kind==PY3_SOBJ_ERROR)return value;
        if(v->held){const char *key=so_sql.column_name(s,i);if(!key)return 0;name=so_utf8_decode(key,strlen(key),0);SOValue *k=so_get(name);if(!k||k->kind==PY3_SOBJ_ERROR)return name;}
        if(!so_add(row,name,value))return 0;
    }
    rc=so_sql.step(s);v->fdb_iteration=rc;
    if(rc==SS_DONE){if(v->fdb_options)v->real=so_sql.changes(db);so_sql_destroy(v);}
    else if(rc!=SS_ROW){SORef e=so_sql_error(db,rc);so_sql_destroy(v);return e;}
    return r;
}
static inline int so_sql_row_key(SOValue *a,SOValue *b){
    if(!so_text_value(a)||!so_text_value(b))return 0;
    size_t n=so_text_size(a);if(n!=so_text_size(b))return 0;
    if(!memcmp(a->text,b->text,n))return 1;
    if(a->kind!=PY3_SOBJ_STR||b->kind!=PY3_SOBJ_STR)return 0;
    return !strncasecmp(a->text,b->text,n);
}
static inline SORef so_sql_row_index(SOValue *row,SOValue *key){
    if(key&&(key->kind==PY3_SOBJ_INT||key->kind==PY3_SOBJ_BOOL)){long long i=key->num;if(i<0)i+=(long long)row->count;if(i>=0&&(size_t)i<row->count)return row->items[i].v;}
    else if(so_text_value(key)){for(size_t i=0;i<row->count;i++)if(so_sql_row_key(so_get(row->items[i].k),key))return row->items[i].v;}
    return so_err("IndexError","No item with that key");
}
static inline SORef so_sql_dispatch(const char *cmd,SORef *args,size_t n,int *handled){
    SOValue *x=n?so_get(args[0]):NULL,*y=n>1?so_get(args[1]):NULL,*z=n>2?so_get(args[2]):NULL;
#define SS_CMD(s) (!strcmp(cmd,s))
    *handled=1;
    if(SS_CMD("sqlite_connect")&&n==3)return so_sql_connect(x,y,z);
    if(SS_CMD("sqlite_is_connection")&&n==1)return so_num(PY3_SOBJ_BOOL,x&&x->kind==PY3_SOBJ_SQL_CONNECTION);
    if(SS_CMD("sqlite_is_resource")&&n==1)return so_num(PY3_SOBJ_BOOL,so_sql_kind(x));
    if(x&&x->kind==PY3_SOBJ_SQL_ROW){
        if(SS_CMD("index")&&n==2)return so_sql_row_index(x,y);
        if(SS_CMD("len")&&n==1)return so_num(PY3_SOBJ_INT,x->count);
        if((SS_CMD("keys")||SS_CMD("dictcopy"))&&n==1){int keys=SS_CMD("keys");SORef r=so_new(keys?PY3_SOBJ_LIST:PY3_SOBJ_DICT);SOValue *out=so_get(r);if(!out)return 0;for(size_t i=0;i<x->count;i++){SORef key=x->items[i].k,val=so_sql_row_index(x,so_get(key));if(!(keys?so_add(out,0,key):so_set(out,key,val)))return 0;}return r;}
        if((SS_CMD("list_from")||SS_CMD("tuple_from"))&&n==1){SORef r=so_new(SS_CMD("list_from")?PY3_SOBJ_LIST:PY3_SOBJ_TUPLE);SOValue *out=so_get(r);if(!out)return 0;for(size_t i=0;i<x->count;i++)if(!so_add(out,0,x->items[i].v))return 0;return r;}
        if(SS_CMD("iter")&&n==1)return so_num(PY3_SOBJ_ITER,x->identity);
    }
    if(so_sql_kind(x)){
        int conn=x->kind==PY3_SOBJ_SQL_CONNECTION;SOSqlDb *db=so_sql_db(x);
        if((SS_CMD("sqlite_close")||SS_CMD("file_close")||SS_CMD("url_close"))&&n==1){if(conn&&x->fdb_handle){for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOValue *c=so_values[i];if(c&&c->kind==PY3_SOBJ_SQL_CURSOR&&(SORef)c->num==x->identity)so_sql_destroy(c);}}so_sql_destroy(x);x->exhausted=1;return so_new(PY3_SOBJ_NONE);}
        if(strncmp(cmd,"sqlite_",7)&&strncmp(cmd,"attr:",5)&&strncmp(cmd,"attrset:",8)&&!SS_CMD("iter")&&!SS_CMD("list_from")&&!SS_CMD("tuple_from")){*handled=0;return 0;}
        if(!db)return so_sql_closed();
        if(conn&&SS_CMD("sqlite_enter")&&n==1)return args[0];
        if(conn&&SS_CMD("sqlite_commit")&&n==1)return so_sql_transaction(x,1);
        if(conn&&SS_CMD("sqlite_rollback")&&n==1)return so_sql_transaction(x,0);
        if(conn&&SS_CMD("sqlite_exit_ok")&&n==1){SORef r=so_sql_transaction(x,1);SOValue *e=so_get(r);if(e&&e->kind==PY3_SOBJ_ERROR){SORef rb=so_sql_transaction(x,0);SOValue *b=so_get(rb);if(!b||b->kind==PY3_SOBJ_ERROR)return rb;}return r;}
        if(conn&&SS_CMD("sqlite_execute")&&n==3)return so_sql_execute(x,y,z);
        if(conn&&SS_CMD("sqlite_executemany")&&n==3){
            if(!so_sql_string(y)||!so_sql_dml(y->text)||!z||(z->kind!=PY3_SOBJ_LIST&&z->kind!=PY3_SOBJ_TUPLE))return so_err("SQLiteProgrammingError","executemany requires DML and a bounded sequence of parameter sequences");
            SOSqlStmt *check=NULL;const char *tail=NULL;int rc=so_sql.prepare(db,y->text,-1,&check,&tail);if(rc){if(check)so_sql.finalize(check);return so_sql_error(db,rc);}
            int valid=check&&!*so_sql_skip(tail)&&so_sql.column_count(check)==0;if(check)so_sql.finalize(check);if(!valid)return so_err("SQLiteProgrammingError","executemany requires one non-returning DML statement");
            if(x->fdb_options!=1&&so_sql.autocommit(db)){const char *begin=x->fdb_options==2?"BEGIN IMMEDIATE":x->fdb_options==3?"BEGIN EXCLUSIVE":"BEGIN";rc=so_sql.exec(db,begin,NULL,NULL,NULL);if(rc)return so_sql_error(db,rc);}
            long long count=0;for(size_t i=0;i<z->count;i++){SORef r=so_sql_execute(x,y,so_get(z->items[i].v));SOValue *c=so_get(r);if(!c||c->kind==PY3_SOBJ_ERROR)return r;if(c->fdb_handle){so_sql_destroy(c);return so_err("SQLiteProgrammingError","executemany RETURNING not admitted");}count+=(long long)c->real;}
            SORef r=so_new(PY3_SOBJ_SQL_CURSOR);SOValue *c=so_get(r);if(!c)return 0;c->num=x->identity;c->real=(double)count;return r;
        }
        if(conn&&SS_CMD("sqlite_executescript")&&n==2){if(!so_sql_string(y))return so_err("TypeError","executescript requires SQL text");SORef r=so_sql_transaction(x,1);if(!so_get(r)||so_get(r)->kind==PY3_SOBJ_ERROR)return r;int rc=so_sql.exec(db,y->text,NULL,NULL,NULL);if(rc)return so_sql_error(db,rc);SORef c=so_new(PY3_SOBJ_SQL_CURSOR);SOValue *v=so_get(c);if(!v)return 0;v->num=x->identity;v->real=-1;return c;}
        if(conn&&SS_CMD("attrset:row_factory")&&n==2){if(y->kind==PY3_SOBJ_NONE)x->held=0;else if(y->kind==PY3_SOBJ_SQL_ROW_FACTORY)x->held=1;else return so_err("TypeError","only sqlite3.Row or None supported");return so_new(PY3_SOBJ_NONE);}
        if(conn&&SS_CMD("attr:in_transaction")&&n==1)return so_num(PY3_SOBJ_BOOL,!so_sql.autocommit(db));
        if(!conn&&SS_CMD("sqlite_fetchone")&&n==1)return so_sql_fetch(x);
        if(!conn&&(SS_CMD("sqlite_fetchall")||SS_CMD("list_from")||SS_CMD("tuple_from"))&&n==1){SORef r=so_new(SS_CMD("tuple_from")?PY3_SOBJ_TUPLE:PY3_SOBJ_LIST);SOValue *list=so_get(r);if(!list)return 0;for(;;){SORef row=so_sql_fetch(x);SOValue *v=so_get(row);if(!v||v->kind==PY3_SOBJ_ERROR)return row;if(v->kind==PY3_SOBJ_NONE)return r;if(!so_add(list,0,row))return so_err("MemoryError","SQLite result exceeds native collection bound");}}
        if(!conn&&SS_CMD("iter")&&n==1)return args[0];
        if(!conn&&SS_CMD("attr:rowcount")&&n==1)return so_num(PY3_SOBJ_INT,(long long)x->real);
        return so_err("AttributeError","SQLite operation outside reviewed domain");
    }
    if(SS_CMD("sqlite_row_factory")&&n==0)return so_new(PY3_SOBJ_SQL_ROW_FACTORY);
    if(!strncmp(cmd,"sqlite_",7))return so_err("TypeError","SQLite receiver required");
    *handled=0;return 0;
#undef SS_CMD
}
#endif
