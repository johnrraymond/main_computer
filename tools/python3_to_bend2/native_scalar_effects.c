/* Bend 2.0.40 native ABI. Headers are inlined by the artifact builder. */
/* PY3_PACKED_BYTES */
/* PY3_SCALAR_RUNTIME */
/* PY3_SERVICE_OBJECTS */
static Term py3_scalar_run(Env e,Term *f,IoWork *w){
    (void)w;
    u64 n=0,m=0;char *a=io_cstr(e,f[1],&n),*b=io_cstr(e,f[2],&m),*r=NULL;size_t len=0;
    int ok=a&&b&&((u32)f[0]==100?py3_service_objects(a,(size_t)n,b,(size_t)m,&r,&len):py3_scalar((u32)f[0],a,(size_t)n,b,(size_t)m,&r,&len));
    Term result=ok?io_box(e,CID(Some),io_str(e,r,len)):term_pak(CID(None),0);
    free(a);free(b);free(r);return result;
}
static void __attribute__((constructor)) py3_scalar_register(void){io_eff(CID(PyNative.scalar),py3_scalar_run);}
