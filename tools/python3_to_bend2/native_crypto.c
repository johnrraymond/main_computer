/* Shared P-256 adapter for both the standalone SEH helper and the
 * generated object runtime. Dynamically resolve OpenSSL 3 to preserve the
 * pinned Bend C compiler ABI (no new link flags or development headers).
 * No network, protocol policy or application logic here. */
#ifndef PY3_NATIVE_CRYPTO_CORE
#define PY3_NATIVE_CRYPTO_CORE
#include <dlfcn.h>
#include <pthread.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <limits.h>
static void *py3_p256_library;
static pthread_once_t py3_p256_once=PTHREAD_ONCE_INIT;
static void py3_p256_init(void){py3_p256_library=dlopen("libcrypto.so.3",RTLD_NOW|RTLD_LOCAL);}
static inline void *py3_p256_symbol(const char *name){pthread_once(&py3_p256_once,py3_p256_init);return py3_p256_library?dlsym(py3_p256_library,name):NULL;}
#define P256_FN(var,name,result,...) result (*var)(__VA_ARGS__)=(result (*)(__VA_ARGS__))py3_p256_symbol(name)
static inline void py3_p256_free(void *key){P256_FN(f,"EVP_PKEY_free",void,void *);if(f&&key)f(key);}
/* Return 1 for a checked P-256 key, 0 for a different/invalid key, -1 for unavailable native binding. */
static inline int py3_p256_is_ec(void *key){P256_FN(f,"EVP_PKEY_is_a",int,const void *,const char *);return f&&key&&f(key,"EC");}
static inline int py3_p256_kind(void *key){
    P256_FN(is_a,"EVP_PKEY_is_a",int,const void *,const char *);
    P256_FN(group,"EVP_PKEY_get_utf8_string_param",int,const void *,const char *,char *,size_t,size_t *);
    P256_FN(new_ctx,"EVP_PKEY_CTX_new_from_pkey",void *,void *,void *,const char *);
    P256_FN(check,"EVP_PKEY_public_check",int,void *);
    P256_FN(free_ctx,"EVP_PKEY_CTX_free",void,void *);
    char g[80];size_t n=0;if(!is_a||!group||!new_ctx||!check||!free_ctx)return -1;
    if(!key||!is_a(key,"EC")||!group(key,"group",g,sizeof(g),&n)||(strcmp(g,"prime256v1")&&strcmp(g,"P-256")))return 0;
    void *ctx=new_ctx(NULL,key,NULL);if(!ctx)return -1;int ok=check(ctx)==1;free_ctx(ctx);return ok;
}
/* Preserve the parsed key even for non-P256 algorithms so the Python source
 * can perform its own type/curve check. NULL with error=0 is invalid input. */
static inline void *py3_p256_load(const unsigned char *pem,size_t n,int *error){
    P256_FN(bio_new,"BIO_new_mem_buf",void *,const void *,int);
    P256_FN(read,"PEM_read_bio_PUBKEY",void *,void *,void **,void *,void *);
    P256_FN(bio_free,"BIO_free",int,void *);
    *error=0;if(!bio_new||!read||!bio_free){*error=1;return NULL;}
    if(!n||n>1048576||n>INT_MAX)return NULL;
    void *bio=bio_new(pem,(int)n);if(!bio){*error=1;return NULL;}
    void *key=read(bio,NULL,NULL,NULL);bio_free(bio);return key;
}
static inline void *py3_p256_generate(void){
    void *(*gen)(void *,const char *,const char *,...)=(void *(*)(void *,const char *,const char *,...))py3_p256_symbol("EVP_PKEY_Q_keygen");
    return gen?gen(NULL,NULL,"EC","prime256v1"):NULL;
}
static inline int py3_p256_export(void *key,int pem,unsigned char **out,size_t *n){
    *out=NULL;*n=0;if(!key)return 0;
    if(!pem){P256_FN(der,"i2d_PUBKEY",int,const void *,unsigned char **);if(!der)return 0;
        int k=der(key,NULL);if(k<=0||k>1048576)return 0;unsigned char *p=malloc((size_t)k);if(!p)return 0;unsigned char *q=p;
        if(der(key,&q)!=k){free(p);return 0;}*out=p;*n=(size_t)k;return 1;}
    P256_FN(method,"BIO_s_mem",const void *,void);
    P256_FN(new_bio,"BIO_new",void *,const void *);
    P256_FN(write,"PEM_write_bio_PUBKEY",int,void *,const void *);
    P256_FN(ctrl,"BIO_ctrl",long,void *,int,long,void *);
    P256_FN(read,"BIO_read",int,void *,void *,int);
    P256_FN(free_bio,"BIO_free",int,void *);
    if(!method||!new_bio||!write||!ctrl||!read||!free_bio)return 0;
    void *bio=new_bio(method());if(!bio)return 0;int ok=0;
    if(write(bio,key)==1){long k=ctrl(bio,10,0,NULL);if(k>0&&k<=1048576){unsigned char *p=malloc((size_t)k);if(p){if(read(bio,p,(int)k)==k){*out=p;*n=(size_t)k;ok=1;}else free(p);}}}
    free_bio(bio);return ok;
}
static inline int py3_p256_verify(void *key,const unsigned char *sig,size_t sig_n,const unsigned char *message,size_t n){
    P256_FN(new_ctx,"EVP_MD_CTX_new",void *,void);
    P256_FN(free_ctx,"EVP_MD_CTX_free",void,void *);
    P256_FN(sha,"EVP_sha256",const void *,void);
    P256_FN(init,"EVP_DigestVerifyInit",int,void *,void **,const void *,void *,void *);
    P256_FN(verify,"EVP_DigestVerify",int,void *,const unsigned char *,size_t,const unsigned char *,size_t);
    if(!new_ctx||!free_ctx||!sha||!init||!verify)return -1;
    void *ctx=new_ctx();if(!ctx)return -1;int status=-1;
    if(init(ctx,NULL,sha(),NULL,key)==1)status=verify(ctx,sig,sig_n,message,n)==1;
    free_ctx(ctx);return status;
}
static inline int py3_p256_sign(void *key,const unsigned char *message,size_t n,unsigned char **sig,size_t *sig_n){
    P256_FN(new_ctx,"EVP_MD_CTX_new",void *,void);
    P256_FN(free_ctx,"EVP_MD_CTX_free",void,void *);
    P256_FN(sha,"EVP_sha256",const void *,void);
    P256_FN(init,"EVP_DigestSignInit",int,void *,void **,const void *,void *,void *);
    P256_FN(sign,"EVP_DigestSign",int,void *,unsigned char *,size_t *,const unsigned char *,size_t);
    *sig=NULL;*sig_n=0;if(!new_ctx||!free_ctx||!sha||!init||!sign)return 0;
    void *ctx=new_ctx();if(!ctx)return 0;int ok=0;size_t k=0;
    if(init(ctx,NULL,sha(),NULL,key)==1&&sign(ctx,NULL,&k,message,n)==1&&k>0&&k<=128){unsigned char *p=malloc(k);if(p){if(sign(ctx,p,&k,message,n)==1){*sig=p;*sig_n=k;ok=1;}else free(p);}}
    free_ctx(ctx);return ok;
}
#undef P256_FN
#endif

#ifndef PY3_NATIVE_CRYPTO_EMBEDDED
#include <openssl/evp.h>
#include <openssl/rand.h>
static int decode(const char *s, int url, unsigned char *out, size_t cap) {
    size_t n = strlen(s), pad = 0, raw = n;
    char buf[4096];
    if (!n || n > sizeof(buf)-5) return -1;
    while (raw && s[raw-1] == '=') raw--;
    if (n-raw > 2 || (!url && n%4) || (n!=raw && n%4) || raw%4==1) return -1;
    for (size_t i=0;i<raw;i++) {
        unsigned char c=s[i];
        if ((c>='A'&&c<='Z')||(c>='a'&&c<='z')||(c>='0'&&c<='9')) buf[i]=c;
        else if (url && c=='-') buf[i]='+';
        else if (url && c=='_') buf[i]='/';
        else if (!url && (c=='+'||c=='/')) buf[i]=c;
        else return -1;
    }
    pad=(4-raw%4)%4;
    if (n!=raw && n-raw!=pad) return -1;
    for (size_t i=0;i<pad;i++) buf[raw+i]='=';
    size_t len=raw+pad;
    if (len/4*3>cap) return -1;
    int got=EVP_DecodeBlock(out,(unsigned char*)buf,(int)len);
    return got<0 ? -1 : got-(int)pad;
}
static void *load(const char *encoded) {
    unsigned char pem[3072];
    int n=decode(encoded,0,pem,sizeof(pem));
    if(n<=0 || n>2048 || memchr(pem,0,(size_t)n)) return NULL;
    for(int i=0;i<n;i++) if(pem[i]>127) return NULL;
    int error=0;void *key=py3_p256_load(pem,(size_t)n,&error);
    if(!key||py3_p256_kind(key)!=1){py3_p256_free(key);return NULL;}return key;
}
int main(int argc,char **argv) {
    if(argc==3 && !strcmp(argv[1],"nonce")) {
        char *end; long n=strtol(argv[2],&end,10);
        unsigned char bytes[64], text[90];
        if(*end || n<16 || n>64 || RAND_bytes(bytes,(int)n)!=1) return 1;
        int len=EVP_EncodeBlock(text,bytes,(int)n);
        for(int i=0;i<len;i++) {if(text[i]=='+') text[i]='-'; if(text[i]=='/') text[i]='_';}
        while(len && text[len-1]=='=') len--;
        return fwrite(text,1,(size_t)len,stdout)==(size_t)len ? 0:1;
    }
    if(argc==3 && !strcmp(argv[1],"validate")) {
        void *key=load(argv[2]); if(!key)return 1; py3_p256_free(key);return 0;
    }
    if(argc==4 && !strcmp(argv[1],"verify")) {
        unsigned char sig[192], message[8193];
        int len=decode(argv[3],1,sig,sizeof(sig));
        size_t n=fread(message,1,sizeof(message),stdin);
        if(len<=0 || len>128 || n>8192 || ferror(stdin)) return 1;
        void *key=load(argv[2]); if(!key)return 1;
        int ok=py3_p256_verify(key,sig,(size_t)len,message,n)==1;
        py3_p256_free(key);
        return ok?0:1;
    }
    return 2;
}

#endif
