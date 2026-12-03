/* Test-only SDK ABI witness. Never installed or linked into a deployment.
 * First commit conflicts, retry succeeds, a second transaction aborts in
 * the application, and a third receives an SDK-rejected retry. */
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <pthread.h>
typedef struct {int scenario, attempts, options, written;} Tx;
typedef struct {int error, polls;} Future;
static pthread_mutex_t lock=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t condition=PTHREAD_COND_INITIALIZER;
static int stopped,serial;
int fdb_select_api_version_impl(int v,int h){assert(v==740&&h==740);return 0;}
int fdb_setup_network(void){return 0;}
int fdb_run_network(void){pthread_mutex_lock(&lock);while(!stopped)pthread_cond_wait(&condition,&lock);pthread_mutex_unlock(&lock);return 0;}
int fdb_stop_network(void){pthread_mutex_lock(&lock);stopped=1;pthread_cond_signal(&condition);pthread_mutex_unlock(&lock);return 0;}
const char *fdb_get_error(int n){return n==1020?"injected conflict":"injected terminal SDK error";}
int fdb_create_database(const char *p,void **out){assert(!strcmp(p,"/disposable/sdk-fixture.cluster"));*out=malloc(1);return 0;}
void fdb_database_destroy(void *p){free(p);}
int fdb_database_create_transaction(void *db,void **out){assert(db);Tx *t=calloc(1,sizeof *t);t->scenario=++serial;*out=t;fprintf(stderr,"TX %d\n",serial);return 0;}
void fdb_transaction_destroy(void *p){free(p);}
int fdb_transaction_set_option(void *p,int option,const uint8_t *v,int n){Tx *t=p;assert(n==8);uint64_t i=0;for(int j=0;j<8;j++)i|=(uint64_t)v[j]<<(8*j);if(option==500){assert(i==20000);t->options|=1;}else{assert(option==501&&i==30);t->options|=2;}return 0;}
static void *future(int error){Future *f=calloc(1,sizeof *f);f->error=error;return f;}
void *fdb_transaction_commit(void *p){Tx *t=p;assert(t->options==3&&t->written);assert(t->scenario!=2);t->attempts++;fprintf(stderr,"COMMIT %d %d\n",t->scenario,t->attempts);return future(t->scenario==3?2000:t->attempts==1?1020:0);}
void *fdb_transaction_on_error(void *p,int code){Tx *t=p;fprintf(stderr,"ON_ERROR %d %d\n",t->scenario,code);if(code==1020){t->written=0;return future(0);}assert(code==2000);return future(code);}
void fdb_transaction_set(void *p,const uint8_t *k,int kn,const uint8_t *v,int vn){Tx *t=p;assert(t->options==3&&kn>0&&vn==5&&!memcmp(v,"value",5));t->written=1;}
void fdb_transaction_clear(void *p,const uint8_t *k,int n){abort();}
void *fdb_transaction_get(void *p,const uint8_t *k,int n,int snapshot){abort();}
void *fdb_transaction_get_range(void *p,const uint8_t *k,int n,int a,int b,const uint8_t *e,int en,int c,int d,int l,int bytes,int mode,int iteration,int snapshot,int reverse){abort();}
int fdb_future_is_ready(void *p){return ++((Future*)p)->polls>=2;}
int fdb_future_get_error(void *p){return ((Future*)p)->error;}
void fdb_future_destroy(void *p){free(p);}
int fdb_future_get_value(void *p,int *present,const uint8_t **v,int *n){abort();}
int fdb_future_get_keyvalue_array(void *p,const void **kv,int *n,int *more){abort();}
