/* Bounded exact integer bit operations and Python Random v2 seeding.
 * Service object admission remains 256 decimal digits; no native narrowing.
 * Random state belongs to an ordinary arena object and is collected with it.
 * SystemRandom uses the same OS entropy source as the scalar nonce adapter. */
#ifndef PY3_SERVICE_INTEGER_BITS_RANDOM_H
#define PY3_SERVICE_INTEGER_BITS_RANDOM_H
#define SO_BIT_WORDS 28u /* 896 signed bits: exceeds 256 decimal digits plus sign. */
#define SO_BIT_WIDTH (SO_BIT_WORDS*32u)
static inline void so_bits_negate(uint32_t *a){uint64_t carry=1;for(size_t i=0;i<SO_BIT_WORDS;i++){uint64_t t=(uint64_t)(~a[i])+carry;a[i]=(uint32_t)t;carry=t>>32;}}
static inline int so_bits_load(SOValue *x,uint32_t *a,int absolute){
    if(!so_integer(x))return 0;
    memset(a,0,SO_BIT_WORDS*sizeof(*a));char buf[32];const char *p=x->kind==PY3_SOBJ_BIGINT?x->text:buf;
    if(x->kind!=PY3_SOBJ_BIGINT)snprintf(buf,sizeof buf,"%lld",x->num);
    int negative=*p=='-';if(negative)p++;
    for(;*p;p++){uint64_t c=(unsigned)(*p-'0');for(size_t j=0;j<SO_BIT_WORDS;j++){uint64_t t=(uint64_t)a[j]*10+c;a[j]=(uint32_t)t;c=t>>32;}if(c)return 0;}
    if(negative&&!absolute)so_bits_negate(a);return 1;
}
static inline SORef so_bits_result(uint32_t *a){
    unsigned neg=a[SO_BIT_WORDS-1]>>31;if(neg)so_bits_negate(a);
    char rev[SO_MAX_INT_DIGITS+1],out[SO_MAX_INT_DIGITS+2];size_t n=0;int more;
    do{uint64_t rem=0;more=0;for(size_t j=SO_BIT_WORDS;j--;){uint64_t t=(rem<<32)|a[j];a[j]=(uint32_t)(t/10);rem=t%10;more|=a[j]!=0;}rev[n++]=(char)('0'+rem);}while(more&&n<sizeof rev);
    if(more||n>SO_MAX_INT_DIGITS)return so_err("OverflowError","integer exceeds 256-digit native domain");
    size_t k=0;if(neg)out[k++]='-';while(n)out[k++]=rev[--n];out[k]=0;return so_exact_int(out);
}
static inline unsigned so_bits_get(const uint32_t *a,unsigned i){return (a[i/32]>>(i%32))&1u;}
static inline void so_bits_shift(const uint32_t *a,uint32_t *b,unsigned amount,int right){
    memset(b,0,SO_BIT_WORDS*sizeof(*b));unsigned sign=a[SO_BIT_WORDS-1]>>31;
    for(unsigned i=0;i<SO_BIT_WIDTH;i++){
        unsigned bit=right?(amount>=SO_BIT_WIDTH-i?sign:so_bits_get(a,i+amount)):(i>=amount?so_bits_get(a,i-amount):0);
        b[i/32]|=bit<<(i%32);
    }
}
static inline SORef so_integer_bits(const char *op,SOValue *x,SOValue *y){
    uint32_t a[SO_BIT_WORDS],b[SO_BIT_WORDS],r[SO_BIT_WORDS];
    if(!so_bits_load(x,a,0)|| (y&&!so_bits_load(y,b,0)))return so_err("TypeError","integer bit operation requires integers");
    if(!strcmp(op,"bit_invert")){for(size_t i=0;i<SO_BIT_WORDS;i++)r[i]=~a[i];}
    else if(!strcmp(op,"bit_left")||!strcmp(op,"bit_right")){
        if((y->kind==PY3_SOBJ_BIGINT&&y->text[0]=='-')||(y->kind!=PY3_SOBJ_BIGINT&&y->num<0))return so_err("ValueError","negative shift count");
        unsigned shift=y->kind==PY3_SOBJ_BIGINT||(unsigned long long)y->num>=SO_BIT_WIDTH?SO_BIT_WIDTH:(unsigned)y->num;
        int right=!strcmp(op,"bit_right");so_bits_shift(a,r,shift,right);
        if(!right){uint32_t check[SO_BIT_WORDS];so_bits_shift(r,check,shift,1);if(memcmp(check,a,sizeof a))return so_err("OverflowError","integer exceeds native shift domain");}
    }else{
        for(size_t i=0;i<SO_BIT_WORDS;i++)r[i]=!strcmp(op,"bit_and")?a[i]&b[i]:!strcmp(op,"bit_or")?a[i]|b[i]:a[i]^b[i];
        if(x->kind==PY3_SOBJ_BOOL&&y->kind==PY3_SOBJ_BOOL)return so_num(PY3_SOBJ_BOOL,r[0]!=0);
    }
    return so_bits_result(r);
}
#define SO_MT_N 624u
#define SO_MT_M 397u
typedef struct {uint32_t mt[SO_MT_N];unsigned index;int system;} SORandom;
static inline int so_entropy(void *out,size_t n){size_t pos=0;while(pos<n){ssize_t got=getrandom((unsigned char*)out+pos,n-pos,0);if(got<0&&errno==EINTR)continue;if(got<=0)return 0;pos+=(size_t)got;}return 1;}
/* UUIDv4 uses the same operating-system entropy as SystemRandom, never
 * the seeded MT generator. Store the immutable value as 32 lowercase hex
 * digits in a distinct object kind (not a Python string). */
/* Uniform rejection sampling over the existing bounded exact-int domain. */
static inline SORef so_secure_randbelow(SOValue *n){
    if(!so_integer(n))return so_err("TypeError","randbelow requires integer bound");
    if(n->kind==PY3_SOBJ_BIGINT?n->text[0]=='-':n->num<=0)return so_err("ValueError","Upper bound must be positive");
    uint32_t bound[SO_BIT_WORDS],sample[SO_BIT_WORDS];if(!so_bits_load(n,bound,1))return 0;
    unsigned bits=SO_BIT_WIDTH;while(bits&&!so_bits_get(bound,bits-1))bits--;
    if(!bits)return so_err("ValueError","Upper bound must be positive");
    size_t words=(bits+31)/32;int less;
    do{memset(sample,0,sizeof sample);if(!so_entropy(sample,words*sizeof(*sample)))return so_err("OSError","OS entropy unavailable");
        if(bits%32)sample[words-1]&=(UINT32_C(1)<<(bits%32))-1;
        less=0;for(size_t i=words;i--;){if(sample[i]!=bound[i]){less=sample[i]<bound[i];break;}}
    }while(!less);
    return so_bits_result(sample);
}
static inline SORef so_secure_choice(SOValue *seq){
    if(!seq)return so_err("TypeError","choice requires sequence");size_t n;
    if(seq->kind==PY3_SOBJ_LIST||seq->kind==PY3_SOBJ_TUPLE)n=seq->count;
    else if(seq->kind==PY3_SOBJ_STR)n=strlen(seq->text);
    else if(seq->kind==PY3_SOBJ_BYTES)n=(size_t)seq->num;
    else return so_err("TypeError","choice requires native sequence");
    if(!n)return so_err("IndexError","Cannot choose from an empty sequence");
    SORef index=so_secure_randbelow(so_get(so_num(PY3_SOBJ_INT,(long long)n)));SOValue *v=so_get(index);
    if(!v||v->kind==PY3_SOBJ_ERROR)return index;
    return seq->kind==PY3_SOBJ_BYTES?so_num(PY3_SOBJ_INT,(unsigned char)seq->text[v->num]):so_index(seq,index);
}
static inline SORef so_uuid4(void){
    unsigned char bytes[16];char hex[33];static const char digits[]="0123456789abcdef";
    if(!so_entropy(bytes,sizeof bytes))return so_err("OSError","OS entropy unavailable");
    bytes[6]=(unsigned char)((bytes[6]&0x0f)|0x40);
    bytes[8]=(unsigned char)((bytes[8]&0x3f)|0x80);
    for(size_t i=0;i<sizeof bytes;i++){hex[2*i]=digits[bytes[i]>>4];hex[2*i+1]=digits[bytes[i]&15];}
    hex[32]=0;return so_text(PY3_SOBJ_UUID,hex);
}
static inline SORef so_uuid_attr(SOValue *v,const char *name){
    if(!strcmp(name,"hex"))return so_text(PY3_SOBJ_STR,v->text);
    if(!strcmp(name,"version"))return so_num(PY3_SOBJ_INT,4);
    if(!strcmp(name,"variant"))return so_text(PY3_SOBJ_STR,"specified in RFC 4122");
    if(!strcmp(name,"bytes")){
        unsigned char bytes[16];for(size_t i=0;i<sizeof bytes;i++)bytes[i]=(unsigned char)(so_hex(v->text[2*i])*16+so_hex(v->text[2*i+1]));
        return so_bytes_new(bytes,sizeof bytes);
    }
    return so_err("AttributeError","UUID attribute outside native domain");
}
static inline void so_mt_init(SORandom *r,const uint32_t *key,size_t n){
    uint32_t *mt=r->mt;mt[0]=19650218u;
    for(unsigned i=1;i<SO_MT_N;i++)mt[i]=1812433253u*(mt[i-1]^(mt[i-1]>>30))+i;
    unsigned i=1;size_t j=0,k=SO_MT_N>n?SO_MT_N:n;
    for(;k;k--){mt[i]=(mt[i]^((mt[i-1]^(mt[i-1]>>30))*1664525u))+key[j]+(uint32_t)j;i++;j++;if(i>=SO_MT_N){mt[0]=mt[SO_MT_N-1];i=1;}if(j>=n)j=0;}
    for(k=SO_MT_N-1;k;k--){mt[i]=(mt[i]^((mt[i-1]^(mt[i-1]>>30))*1566083941u))-i;i++;if(i>=SO_MT_N){mt[0]=mt[SO_MT_N-1];i=1;}}
    mt[0]=0x80000000u;r->index=SO_MT_N;
}
static inline uint32_t so_mt_word(SORandom *r){
    if(r->index>=SO_MT_N){for(unsigned i=0;i<SO_MT_N;i++){uint32_t x=(r->mt[i]&0x80000000u)|(r->mt[(i+1)%SO_MT_N]&0x7fffffffu);r->mt[i]=r->mt[(i+SO_MT_M)%SO_MT_N]^(x>>1)^((x&1)?0x9908b0dfu:0u);}r->index=0;}
    uint32_t y=r->mt[r->index++];y^=y>>11;y^=(y<<7)&0x9d2c5680u;y^=(y<<15)&0xefc60000u;y^=y>>18;return y;
}
static inline SORef so_random_new(SOValue *seed,int system){
    SORandom r={0};r.system=system;
    if(!system){
        if(!seed||seed->kind==PY3_SOBJ_NONE){uint32_t key[SO_MT_N];if(!so_entropy(key,sizeof key))return so_err("OSError","OS entropy unavailable");so_mt_init(&r,key,SO_MT_N);}
        else if(so_integer(seed)){uint32_t key[SO_BIT_WORDS];if(!so_bits_load(seed,key,1))return 0;size_t n=SO_BIT_WORDS;while(n>1&&!key[n-1])n--;so_mt_init(&r,key,n);}
        else if(seed->kind==PY3_SOBJ_STR||seed->kind==PY3_SOBJ_BYTES){
            size_t n=seed->kind==PY3_SOBJ_BYTES?(size_t)seed->num:strlen(seed->text);if(n>SO_MAX_TEXT-64)return so_err("OverflowError","seed outside native domain");
            unsigned char digest[64];typedef unsigned char *(*sha_fn)(const unsigned char*,size_t,unsigned char*);sha_fn sha=(sha_fn)py3_p256_symbol("SHA512");
            if(!sha||!sha((unsigned char*)seed->text,n,digest))return so_err("RuntimeError","SHA512 unavailable");
            size_t total=n+64,words=(total+3)/4;uint32_t *key=calloc(words,sizeof *key);if(!key)return 0;
            for(size_t i=0;i<total;i++){size_t j=total-1-i;unsigned char b=j<n?(unsigned char)seed->text[j]:digest[j-n];key[i/4]|=(uint32_t)b<<((i%4)*8);}
            while(words>1&&!key[words-1])words--;so_mt_init(&r,key,words);free(key);
        }else return so_err("TypeError","seed must be None, int, bytes or ASCII text in native domain");
    }
    SORef ref=so_bytes_new(&r,sizeof r);SOValue *v=so_get(ref);if(v)v->kind=PY3_SOBJ_RANDOM;return ref;
}
static inline SORef so_random_choice(SOValue *rng,SOValue *seq){
    if(!rng||rng->kind!=PY3_SOBJ_RANDOM)return so_err("TypeError","choice receiver is not Random");
    size_t n;if(seq->kind==PY3_SOBJ_TUPLE||seq->kind==PY3_SOBJ_LIST)n=seq->count;else if(seq->kind==PY3_SOBJ_STR)n=strlen(seq->text);else if(seq->kind==PY3_SOBJ_BYTES)n=(size_t)seq->num;else return so_err("TypeError","choice requires sequence");
    if(!n)return so_err("IndexError","Cannot choose from an empty sequence");
    unsigned bits=0;for(size_t k=n;k;k>>=1)bits++;if(bits>32)return 0;uint32_t ix;SORandom *r=(SORandom*)rng->text;
    do{uint32_t word;if(r->system){if(!so_entropy(&word,sizeof word))return so_err("OSError","OS entropy unavailable");}else word=so_mt_word(r);ix=word>>(32-bits);}while(ix>=n);
    return seq->kind==PY3_SOBJ_BYTES?so_num(PY3_SOBJ_INT,(unsigned char)seq->text[ix]):so_index(seq,so_num(PY3_SOBJ_INT,ix));
}
#endif
