/* Bounded process-wide admission ledger. Called only on the Bend IO loop.
 * IDs are unpredictable, ASCII and unique across every active session.
 * The ledger owns no Bend terms, socket descriptors or payload memory. */
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#ifndef PARITY_MAX_CLIENTS
#error limits must be supplied by the Python source lowering
#endif
struct parity_slot { char id[81]; size_t len; unsigned admin, pending; uint64_t bytes; };
static struct parity_slot parity_slots[PARITY_MAX_CLIENTS];
static uint64_t parity_total_bytes;
static int parity_find(const char *id,size_t n){
    if(!n||n>80)return -1;
    for(int i=0;i<PARITY_MAX_CLIENTS;i++)if(parity_slots[i].len==n&&!memcmp(parity_slots[i].id,id,n))return i;
    return -1;
}
static unsigned parity_reserve(const char *id,size_t n,unsigned admin){
    if(!n||n>80||parity_find(id,n)>=0)return 0;
    unsigned pending=0,admins=0;int free_slot=-1;
    for(int i=0;i<PARITY_MAX_CLIENTS;i++){
        if(parity_slots[i].len){pending+=parity_slots[i].pending;admins+=parity_slots[i].admin;}
        else if(free_slot<0)free_slot=i;
    }
    if(free_slot<0||pending>=PARITY_MAX_PENDING||(admin&&admins>=PARITY_MAX_ADMIN))return 0;
    struct parity_slot *s=&parity_slots[free_slot];memcpy(s->id,id,n);s->len=n;s->admin=!!admin;s->pending=1;return 1;
}
static void parity_auth(const char *id,size_t n){int i=parity_find(id,n);if(i>=0)parity_slots[i].pending=0;}
static unsigned parity_charge(const char *id,size_t n,uint64_t bytes){
    int i=parity_find(id,n);if(i<0)return 0;
    struct parity_slot *s=&parity_slots[i];
    if(bytes>PARITY_MAX_STREAM_BYTES-s->bytes||bytes>PARITY_MAX_AGGREGATE_BYTES-parity_total_bytes)return 0;
    s->bytes+=bytes;parity_total_bytes+=bytes;return 1;
}
static void parity_uncharge(const char *id,size_t n,uint64_t bytes){
    int i=parity_find(id,n);if(i<0)return; /* already retired */
    struct parity_slot *s=&parity_slots[i];
    if(bytes>s->bytes)return; /* fail closed: never return unowned credit */
    s->bytes-=bytes;parity_total_bytes-=bytes;
}
static void parity_release(const char *id,size_t n){int i=parity_find(id,n);if(i>=0){parity_total_bytes-=parity_slots[i].bytes;memset(&parity_slots[i],0,sizeof(parity_slots[i]));}}
