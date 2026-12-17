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
#include <unistd.h>
#include <pwd.h>
#include <sys/stat.h>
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
/* OpenSSL's one-shot HMAC. The ASCII/length validation in py3_scalar
 * occurs before this call. Do not substitute a hash or retain key material. */
static inline int py3_hmac_sha256(const char *key,size_t n,const char *msg,size_t m,char **out,size_t *len){
    void *lib=dlopen("libcrypto.so.3",RTLD_NOW|RTLD_LOCAL);if(!lib)return 0;
    typedef const void *(*md_fn)(void);
    typedef unsigned char *(*hmac_fn)(const void *,const void *,int,const unsigned char *,size_t,unsigned char *,unsigned int *);
    typedef void (*clean_fn)(void *,size_t);
    md_fn md=(md_fn)dlsym(lib,"EVP_sha256");hmac_fn hmac=(hmac_fn)dlsym(lib,"HMAC");
    clean_fn cleanse=(clean_fn)dlsym(lib,"OPENSSL_cleanse");
    unsigned char digest[32];unsigned int size=0;char hex[64];int ok=0;
    if(md&&hmac&&cleanse&&hmac(md(),key,(int)n,(const unsigned char*)msg,m,digest,&size)&&size==32){
        const char digits[]="0123456789abcdef";
        for(size_t i=0;i<32;i++){hex[2*i]=digits[digest[i]>>4];hex[2*i+1]=digits[digest[i]&15];}
        ok=py3_copy(hex,64,out,len);
    }
    if(cleanse){cleanse(digest,sizeof(digest));cleanse(hex,sizeof(hex));}
    dlclose(lib);return ok;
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
/* Shared argv scanner. The caller owns the vector and supplies defaults.
 * S/I/F/P are value arguments; B is store_true. Non-option schema names
 * consume one positional token in declaration order. The scalar caller
 * still supplies only long options and retains its original strict domain. */
typedef int (*Py3ArgVisit)(void *,size_t,const char *);
static inline int py3_scan_args(const char *const *flags,const char *kinds,size_t count,
                                const char *const *argv,size_t argc,const char **values,
                                Py3ArgVisit visit,void *context){
    size_t positional=0;int has_positional=0,end_options=0;
    for(size_t i=0;i<count;i++){values[i]=NULL;if(strncmp(flags[i],"--",2))has_positional=1;}
    for(size_t pos=0;pos<argc;){
        const char *arg=argv[pos++];size_t k=strlen(arg);
        if(!py3_ascii(arg,k))return 0;
        if(!end_options&&!strcmp(arg,"--")){if(!has_positional)return 0;end_options=1;continue;}
        if(!end_options&&!strncmp(arg,"--",2)){
            const char *eq=strchr(arg,'=');size_t name_len=eq?(size_t)(eq-arg):k;
            size_t i=0;for(;i<count;i++)if(strlen(flags[i])==name_len&&!memcmp(flags[i],arg,name_len))break;
            if(i==count)return 0;
            if(kinds[i]=='B'){if(eq||(visit&&!visit(context,i,"1")))return 0;values[i]="1";continue;}
            const char *value;
            if(eq)value=eq+1;
            else{
                if(pos>=argc)return 0;
                value=argv[pos++];
                if(value[0]=='-'&&value[1]&&!py3_decimal(value)){
                    /* Permit negative float tokens only for float converters;
                     * the existing conversion routine validates the value. */
                    if(kinds[i]!='F'||(value[1]!='.'&&(value[1]<'0'||value[1]>'9')))return 0;
                }
            }
            if(!py3_ascii(value,strlen(value))||(kinds[i]=='I'&&!py3_decimal(value)))return 0;
            if(visit&&!visit(context,i,value))return 0;
            values[i]=value;
        }else{
            while(positional<count&&!strncmp(flags[positional],"--",2))positional++;
            if(positional==count)return 0;
            if(!end_options&&arg[0]=='-'&&arg[1]&&!py3_decimal(arg)&&
                !(kinds[positional]=='F'&&(arg[1]=='.'||(arg[1]>='0'&&arg[1]<='9'))))return 0;
            if(kinds[positional]=='I'&&!py3_decimal(arg))return 0;
            if(visit&&!visit(context,positional,arg))return 0;
            values[positional++]=arg;
        }
    }
    return 1;
}
static inline int py3_scan_flags(const char *const *flags,const char *kinds,size_t count,
                                const char *const *argv,size_t argc,const char **values){
    return py3_scan_args(flags,kinds,count,argv,argc,values,NULL,NULL);
}
/* Obtain exactly the process argument vector, excluding argv[0]. */
static inline int py3_process_argv(char **storage,const char ***args,size_t *argc){
    *storage=NULL;*args=NULL;*argc=0;
    FILE *fp=fopen("/proc/self/cmdline","rb");if(!fp)return 0;
    char *buf=malloc(PY3_SCALAR_LIMIT+1);if(!buf){fclose(fp);return 0;}
    size_t size=fread(buf,1,PY3_SCALAR_LIMIT+1,fp);int good=!ferror(fp)&&feof(fp);fclose(fp);
    if(!good||!size||size>PY3_SCALAR_LIMIT||buf[size-1]){free(buf);return 0;}
    size_t count=0,first=strlen(buf)+1;
    for(size_t pos=first;pos<size;pos+=strlen(buf+pos)+1)count++;
    const char **vec=malloc((count?count:1)*sizeof(*vec));if(!vec){free(buf);return 0;}
    size_t j=0;for(size_t pos=first;pos<size;pos+=strlen(buf+pos)+1)vec[j++]=buf+pos;
    *storage=buf;*args=vec;*argc=count;return 1;
}
static inline int py3_argparse(const char *a,size_t n,const char *fallback,size_t m,char **out,size_t *len){
    char *schema=NULL,*storage=NULL,*default_text=NULL;const char **argv=NULL;size_t unused,argc=0;
    int ok=0;if(n>8192||!py3_copy(a,n,&schema,&unused))return 0;
    if(!py3_copy(fallback,m,&default_text,&unused)){free(schema);return 0;}
    char *target=schema,*p=strchr(schema,'\n');if(!p)goto done;
    *p++=0;const char *flags[64],*values[64];char kinds[64];size_t count=0,which=64;
    while(*p){
        char *end=strchr(p,'\n');if(!end||count==64)goto done;
        *end=0;char *tab=strchr(p,'\t');if(!tab||!tab[1]||tab[2]||(tab[1]!='S'&&tab[1]!='I'))goto done;
        *tab=0;if(strncmp(p,"--",2)||!p[2])goto done;
        for(size_t i=0;i<count;i++)if(!strcmp(flags[i],p))goto done;
        if(!strcmp(target,p))which=count;
        flags[count]=p;kinds[count++]=tab[1];p=end+1;
    }
    if(which>=count||!py3_process_argv(&storage,&argv,&argc)||!py3_scan_flags(flags,kinds,count,argv,argc,values))goto done;
    const char *selected=values[which]?values[which]:default_text;
    if(kinds[which]=='I'&&!py3_decimal(selected))goto done;
    ok=py3_copy(selected,strlen(selected),out,len);
 done:free(schema);free(storage);free(argv);free(default_text);return ok;
}
/* Pure POSIX paths. No filesystem lookup, symlink resolution or Windows path
 * semantics. Both inputs are bounded non-NUL ASCII. */
static inline int py3_path(const char *a,size_t n,int collapse,char **out,size_t *len){
    char *r=malloc(n+2);size_t *starts=malloc((n+1)*sizeof(size_t));
    if(!r||!starts){free(r);free(starts);return 0;}
    size_t root=n&&a[0]=='/'?1:0;
    if(n>=2&&a[0]=='/'&&a[1]=='/'&&(n==2||a[2]!='/'))root=2;
    size_t k=root,count=0,i=0;for(size_t j=0;j<root;j++)r[j]='/';
    while(i<n){
        while(i<n&&a[i]=='/')i++;
        size_t start=i;while(i<n&&a[i]!='/')i++;size_t z=i-start;
        if(!z||(z==1&&a[start]=='.'))continue;
        if(collapse&&z==2&&a[start]=='.'&&a[start+1]=='.'){
            if(count){size_t t=starts[count-1];size_t end=k;size_t q=t; if(q<end&&r[q]=='/')q++;
                if(end-q!=2||r[q]!='.'||r[q+1]!='.'){k=t;count--;continue;}}
            else if(root)continue;
        }
        starts[count++]=k;if(k>root)r[k++]='/';memcpy(r+k,a+start,z);k+=z;
    }
    if(!k)r[k++]='.';
    r[k]=0;free(starts);*out=r;*len=k;return 1;
}
static inline int py3_path_join(const char *a,size_t n,const char *b,size_t m,char **out,size_t *len){
    if(m&&b[0]=='/')return py3_path(b,m,0,out,len);
    if(n+m+1>PY3_SCALAR_LIMIT)return 0;
    char *r=malloc(n+m+2);if(!r)return 0;
    memcpy(r,a,n);size_t k=n;if(k&&r[k-1]!='/')r[k++]='/';memcpy(r+k,b,m);k+=m;
    int ok=py3_path(r,k,0,out,len);free(r);return ok;
}
static inline size_t py3_path_parent_len(const char *a,size_t n){
    if((n==1&&a[0]=='/')||(n==2&&a[0]=='/'&&a[1]=='/'))return n;
    size_t k=n;while(k&&a[k-1]!='/')k--;
    if(k==1||(k==2&&a[0]=='/'&&a[1]=='/'))return k;
    return k?k-1:0;
}
/* Bounded POSIX path text operations. Read uses Python's universal-newline
 * behavior. Non-ASCII text (other than an optional UTF-8 BOM), NUL, and
 * oversized input fail closed; no Python callback or hidden fallback. */
static inline int py3_path_read_impl(const char *path,const char *encoding,size_t enc_n,char **out,size_t *len,int *missing){
    *missing=0;
    int sig=enc_n==9&&!memcmp(encoding,"utf-8-sig",9);
    if(!sig&&!(enc_n==5&&!memcmp(encoding,"utf-8",5)))return 0;
    FILE *f=fopen(path,"rb");if(!f){*missing=errno==ENOENT;return 0;}
    char *r=malloc(PY3_SCALAR_LIMIT+1);if(!r){fclose(f);return 0;}
    size_t n=fread(r,1,PY3_SCALAR_LIMIT+1,f);int ok=!ferror(f)&&n<=PY3_SCALAR_LIMIT;
    if(fclose(f))ok=0;
    size_t start=sig&&n>=3&&!memcmp(r,"\xef\xbb\xbf",3)?3:0;
    if(!ok||!py3_ascii(r+start,n-start)){free(r);return 0;}
    size_t k=0;
    for(size_t i=start;i<n;i++){
        if(r[i]=='\r'){r[k++]='\n';if(i+1<n&&r[i+1]=='\n')i++;}
        else r[k++]=r[i];
    }
    r[k]=0;*out=r;*len=k;return 1;
}
static inline int py3_path_read(const char *path,const char *encoding,size_t enc_n,char **out,size_t *len){
    int missing=0;return py3_path_read_impl(path,encoding,enc_n,out,len,&missing);
}
/* Distinct outcomes: 1 + text on success, 0 for actual ENOENT at open.
 * Other failures and out-of-domain inputs are never reported as missing. */
static inline int py3_path_read_outcome(const char *path,const char *encoding,size_t enc_n,char **out,size_t *len){
    int missing=0;
    if(!py3_path_read_impl(path,encoding,enc_n,out,len,&missing))return missing&&py3_copy("0",1,out,len);
    char *prefixed=realloc(*out,*len+2);
    if(!prefixed){free(*out);*out=NULL;*len=0;return 0;}
    memmove(prefixed+1,prefixed,*len+1);prefixed[0]='1';*out=prefixed;(*len)++;return 1;
}
static inline int py3_path_write(const char *path,const char *text,size_t n,char **out,size_t *len){
    FILE *f=fopen(path,"wb");if(!f)return 0;
    int ok=fwrite(text,1,n,f)==n;
    if(fclose(f))ok=0;
    if(!ok)return 0;
    char count[32];int k=snprintf(count,sizeof(count),"%zu",n);
    return k>0&&(size_t)k<sizeof(count)&&py3_copy(count,(size_t)k,out,len);
}
static inline int py3_path_cwd(char **out,size_t *len){
    char *p=getcwd(NULL,0);if(!p)return 0;
    size_t n=strlen(p);int ok=py3_ascii(p,n)&&py3_path(p,n,0,out,len);free(p);return ok;
}
static inline int py3_path_home(char **out,size_t *len){
    const char *p=getenv("HOME");
    if(!p){struct passwd *pw=getpwuid(getuid());if(!pw)return 0;p=pw->pw_dir;}
    if(!*p)p="/";
    size_t n=strlen(p);return py3_ascii(p,n)&&py3_path(p,n,0,out,len);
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
    case 25:return !m&&py3_path(a,n,0,out,len);
    case 26:return py3_path_join(a,n,b,m,out,len);
    case 27:{size_t k=py3_path_parent_len(a,n);return !m&&(k?py3_copy(a,k,out,len):py3_copy(".",1,out,len));}
    case 28:{size_t k=py3_path_parent_len(a,n);if(!m||memchr(b,'/',m)||(m==1&&b[0]=='.')||k==n||(n==1&&a[0]=='.'))return 0;return py3_path_join(a,k,b,m,out,len);}
    case 29:return !m&&py3_path(a,n,1,out,len);
    case 30:return !m&&py3_copy(a,n,out,len);
    case 31:return !n&&!m&&py3_path_cwd(out,len);
    case 32:return !n&&!m&&py3_path_home(out,len);
    case 33:{size_t k=n;while(k&&a[k-1]!='/')k--;if(n==1&&a[0]=='.')k=n;return !m&&py3_copy(a+k,n-k,out,len);}
    case 34:return py3_path_read(a,b,m,out,len);
    case 35:{struct stat st;if(m)return 0;if(!stat(a,&st))return py3_copy(S_ISREG(st.st_mode)?"1":"0",1,out,len);if(errno==ENOENT||errno==ENOTDIR||errno==EBADF||errno==ELOOP)return py3_copy("0",1,out,len);return 0;}
    case 36:return py3_path_write(a,b,m,out,len);
    case 37:return py3_hmac_sha256(a,n,b,m,out,len);
    case 38:return py3_path_read_outcome(a,b,m,out,len);
    default:return 0;
    }
}
#endif
