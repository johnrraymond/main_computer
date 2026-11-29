/* Reusable native scalar effect implementation. Linux/POSIX, ASCII domain.
 * No application policy, no Python process. Caller owns successful output.
 * Unsupported inputs / operating system errors are returned as failure. */
#ifndef PY3_NATIVE_SCALAR_RUNTIME_H
#define PY3_NATIVE_SCALAR_RUNTIME_H
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <errno.h>
#include <time.h>
#include <sys/random.h>
#include <dlfcn.h>
#define PY3_SCALAR_LIMIT 1048576u
static inline int py3_ascii(const char *p,size_t n){
    if(n>PY3_SCALAR_LIMIT)return 0;
    for(size_t i=0;i<n;i++)if((unsigned char)p[i]>127 || !p[i])return 0;
    return 1;
}
static inline int py3_copy(const char *p,size_t n,char **out,size_t *len){
    if(n>PY3_SCALAR_LIMIT)return 0;
    char *r=malloc(n+1);if(!r)return 0;
    memcpy(r,p,n);r[n]=0;*out=r;*len=n;return 1;
}
static inline int py3_nonce(size_t n,char **out,size_t *len){
    unsigned char b[4096];char text[5464];size_t off=0;
    if(n>sizeof(b))return 0;
    while(off<n){ssize_t got=getrandom(b+off,n-off,0);if(got<0&&errno==EINTR)continue;if(got<=0)return 0;off+=(size_t)got;}
    size_t k=bk_encode(b,n,text);
    for(size_t i=0;i<k;i++){if(text[i]=='+')text[i]='-';else if(text[i]=='/')text[i]='_';}
    while(k&&text[k-1]=='=')k--;
    return py3_copy(text,k,out,len);
}
static inline int py3_clock(clockid_t clock,char **out,size_t *len){
    struct timespec ts;char b[64];
    if(clock_gettime(clock,&ts)||ts.tv_sec<0||ts.tv_nsec<0||ts.tv_nsec>=1000000000)return 0;
    int n=snprintf(b,sizeof(b),"%lld%09ld",(long long)ts.tv_sec,ts.tv_nsec);
    return n>0&&(size_t)n<sizeof(b)&&py3_copy(b,(size_t)n,out,len);
}
static inline int py3_sha(const char *p,size_t n,char **out,size_t *len){
    /* Avoid injecting link flags into Bend's pinned compiler. Missing OpenSSL
     * is a runtime refusal, not a replacement digest or unchecked result. */
    void *lib=dlopen("libcrypto.so.3",RTLD_NOW|RTLD_LOCAL);if(!lib)return 0;
    typedef unsigned char *(*sha_fn)(const unsigned char *,size_t,unsigned char *);
    sha_fn sha=(sha_fn)dlsym(lib,"SHA256");unsigned char digest[32];char hex[64];
    int ok=sha&&sha((const unsigned char*)p,n,digest)!=NULL;
    dlclose(lib);if(!ok)return 0;
    const char digits[]="0123456789abcdef";
    for(size_t i=0;i<32;i++){hex[2*i]=digits[digest[i]>>4];hex[2*i+1]=digits[digest[i]&15];}
    return py3_copy(hex,64,out,len);
}
/* A closed, literal long-option schema, no positionals, help or abbreviation.
 * schema: target\n--option\tS\n--option\tI\n. The source compiler checks
 * unique flags and evaluates defaults before parsing. */
static inline int py3_decimal(const char *p){
    if(*p=='-'||*p=='+')p++;
    if(!*p)return 0;
    size_t digits=0;
    for(;*p;p++){if(*p<'0'||*p>'9'||++digits>128)return 0;}
    return 1;
}
static inline int py3_argparse(const char *a,size_t n,const char *fallback,size_t m,char **out,size_t *len){
    char *schema=NULL,*argv=NULL,*default_text=NULL;size_t unused;
    int ok=0;const char *selected=NULL;size_t selected_len=m;
    if(n>8192||!py3_copy(a,n,&schema,&unused))return 0;
    if(!py3_copy(fallback,m,&default_text,&unused)){free(schema);return 0;}
    selected=default_text;
    char *target=schema,*p=strchr(schema,'\n');if(!p)goto done;
    *p++=0;char *flags[64];char kinds[64];size_t count=0,which=64;
    while(*p){
        char *end=strchr(p,'\n');if(!end||count==64)goto done;
        *end=0;char *tab=strchr(p,'\t');if(!tab||!tab[1]||tab[2]||(tab[1]!='S'&&tab[1]!='I'))goto done;
        *tab=0;if(strncmp(p,"--",2)||!p[2])goto done;
        for(size_t i=0;i<count;i++)if(!strcmp(flags[i],p))goto done;
        if(!strcmp(target,p))which=count;
        flags[count]=p;kinds[count++]=tab[1];p=end+1;
    }
    if(which>=count)goto done;
    FILE *fp=fopen("/proc/self/cmdline","rb");if(!fp)goto done;
    argv=malloc(PY3_SCALAR_LIMIT+1);if(!argv){fclose(fp);goto done;}
    size_t size=fread(argv,1,PY3_SCALAR_LIMIT+1,fp);int read_ok=!ferror(fp)&&feof(fp);fclose(fp);
    if(!read_ok||!size||size>PY3_SCALAR_LIMIT||argv[size-1])goto done;
    size_t pos=strlen(argv)+1;
    while(pos<size){
        const char *arg=argv+pos;size_t k=strlen(arg);pos+=k+1;
        if(!py3_ascii(arg,k))goto done;
        if(!strcmp(arg,"--"))goto done;
        const char *eq=strchr(arg,'=');size_t name_len=eq?(size_t)(eq-arg):k;
        size_t i=0;for(;i<count;i++)if(strlen(flags[i])==name_len&&!memcmp(flags[i],arg,name_len))break;
        if(i==count)goto done;
        const char *value;
        if(eq)value=eq+1;
        else{
            if(pos>=size)goto done;
            value=argv+pos;pos+=strlen(value)+1;
            if(value[0]=='-'&&value[1]&&!py3_decimal(value))goto done;
        }
        size_t v=strlen(value);
        if(!py3_ascii(value,v)||(kinds[i]=='I'&&!py3_decimal(value)))goto done;
        if(i==which){selected=value;selected_len=v;}
    }
    if(kinds[which]=='I'&&!py3_decimal(selected))goto done;
    ok=py3_copy(selected,selected_len,out,len);
 done:
    free(schema);free(argv);free(default_text);return ok;
}
#include "native_queue_bridge.h"
/* Operations have explicit domain restrictions. The text decoder uses the
 * existing canonical native base64 decoder; Python also accepts some non-
 * canonical encodings, so this is not a general b64decode implementation. */
static inline int py3_scalar(unsigned op,const char *a,size_t n,const char *b,size_t m,char **out,size_t *len){
    *out=NULL;*len=0;
    if(!py3_ascii(a,n)||!py3_ascii(b,m))return 0;
    switch(op){
    case 1: { /* getenv(name, default), ASCII only */
        if(!n||memchr(a,'=',n))return 0;
        char *key=NULL;size_t unused;if(!py3_copy(a,n,&key,&unused))return 0;
        const char *v=getenv(key);free(key);if(!v)return py3_copy(b,m,out,len);
        size_t k=strnlen(v,PY3_SCALAR_LIMIT+1);return py3_ascii(v,k)&&py3_copy(v,k,out,len);
    }
    case 2: return n==0&&m==0&&py3_clock(CLOCK_MONOTONIC,out,len);
    case 3: return n==0&&m==0&&py3_clock(CLOCK_REALTIME,out,len);
    case 4: { /* token_urlsafe */
        size_t k=0;if(!n||m)return 0;
        for(size_t i=0;i<n;i++){if(a[i]<'0'||a[i]>'9'||k>4096)return 0;k=k*10+(unsigned)(a[i]-'0');}
        return py3_nonce(k,out,len);
    }
    case 5: return !m&&py3_sha(a,n,out,len);
    case 6: case 7: { /* standard / URL-safe base64 text */
        if(m||n>3*(PY3_SCALAR_LIMIT/4))return 0;
        size_t k=4*((n+2)/3);char *r=malloc(k+1);if(!r)return 0;
        k=bk_encode((const unsigned char*)a,n,r);
        if(op==7)for(size_t i=0;i<k;i++){if(r[i]=='+')r[i]='-';else if(r[i]=='/')r[i]='_';}
        r[k]=0;*out=r;*len=k;return 1;
    }
    case 8: { /* strict canonical base64 -> ASCII */
        if(m)return 0;
        unsigned char *r=malloc(n/4*3+1);size_t k=0;if(!r)return 0;
        if(!bk_decode(a,n,r,&k)||!py3_ascii((const char*)r,k)){free(r);return 0;}
        r[k]=0;*out=(char*)r;*len=k;return 1;
    }
    case 9: case 10:return py3_argparse(a,n,b,m,out,len);
    case 11:case 12:case 13:case 14:case 15:case 16:case 17:case 18:case 19:case 20:case 21:case 22:case 23:case 24:return py3_queue_scalar(op,a,n,b,m,out,len);
    default:return 0;
    }
}
#endif
