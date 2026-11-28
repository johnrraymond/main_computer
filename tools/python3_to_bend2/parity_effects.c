/* Version-pinned Bend 2.0.40 effect ABI, generic admission and config. */
#include <stdlib.h>
/* PARITY_ADMISSION */
static Term parity_port_run(Env e,Term *f,IoWork *w){
    const char *p=getenv("SEH_PORT");if(!p)return (Term)8080;
    unsigned n=0;if(!*p)return 0;
    for(;*p;p++){if(*p<'0'||*p>'9'||n>6553)return 0;n=n*10+(unsigned)(*p-'0');}
    return (Term)(n>=1024&&n<=65535?n:0);
}
static Term parity_lab_run(Env e,Term *f,IoWork *w){
    u64 n=0;char *p=io_cstr(e,f[0],&n);size_t prefix=0;
    const char *slh="/v1/seh/lab/slh/id/",*client="/v1/seh/lab/client/id/";
    if(n==strlen(slh)+32&&!memcmp(p,slh,strlen(slh)))prefix=strlen(slh);
    if(n==strlen(client)+32&&!memcmp(p,client,strlen(client)))prefix=strlen(client);
    if(prefix)for(size_t i=prefix;i<n;i++)if(!((p[i]>='a'&&p[i]<='f')||(p[i]>='0'&&p[i]<='9'))){prefix=0;break;}
    Term out=prefix?io_str(e,p+prefix,32):io_str(e,"",0);free(p);return out;
}
static Term parity_reserve_run(Env e,Term *f,IoWork *w){u64 n=0;char *p=io_cstr(e,f[0],&n);unsigned ok=parity_reserve(p,n,(u32)f[1]);free(p);return (Term)ok;}
static Term parity_auth_run(Env e,Term *f,IoWork *w){u64 n=0;char *p=io_cstr(e,f[0],&n);parity_auth(p,n);free(p);return term_pak(CID(Unit),0);}
static Term parity_release_run(Env e,Term *f,IoWork *w){u64 n=0;char *p=io_cstr(e,f[0],&n);parity_release(p,n);free(p);return term_pak(CID(Unit),0);}
static Term parity_charge_run(Env e,Term *f,IoWork *w){u64 n=0;char *p=io_cstr(e,f[0],&n);unsigned ok=parity_charge(p,n,(u32)f[1]);free(p);return (Term)ok;}
static Term parity_uncharge_run(Env e,Term *f,IoWork *w){u64 n=0;char *p=io_cstr(e,f[0],&n);parity_uncharge(p,n,(u32)f[1]);free(p);return term_pak(CID(Unit),0);}
static void __attribute__((constructor)) parity_register(void){
    io_eff(CID(ParityNative.port),parity_port_run);
    io_eff(CID(ParityNative.lab_id),parity_lab_run);
    io_eff(CID(ParityNative.reserve),parity_reserve_run);
    io_eff(CID(ParityNative.auth),parity_auth_run);
    io_eff(CID(ParityNative.release),parity_release_run);
    io_eff(CID(ParityNative.charge),parity_charge_run);
    io_eff(CID(ParityNative.uncharge),parity_uncharge_run);
}
