/* Bounded OpenSSL 3 AEAD and X.509 leaf-certificate primitives. All handles
 * and immutable builder fields use the existing object arena. No certificate
 * trust decisions, application storage policy, or fallback algorithms here. */
#ifndef PY3_SERVICE_CRYPTO_EXTRA_H
#define PY3_SERVICE_CRYPTO_EXTRA_H
#define CX_FN(var,name,result,...) result (*var)(__VA_ARGS__)=(result (*)(__VA_ARGS__))py3_p256_symbol(name)
static inline SORef so_cx_error(void){return so_err("RuntimeError","native cryptographic operation failed");}
static inline SORef so_aes_new(SOValue *key){
    if(!key||key->kind!=PY3_SOBJ_BYTES)return so_err("TypeError","AESGCM key must be bytes");
    if(key->num!=16&&key->num!=24&&key->num!=32)return so_err("ValueError","AESGCM key must be 128, 192, or 256 bits");
    SORef r=so_new(PY3_SOBJ_AESGCM);return r&&so_add(so_get(r),0,key->identity)?r:0;
}
static inline SORef so_aes_effect(int decrypt,SOValue *obj,SOValue *nonce,SOValue *data,SOValue *aad){
    if(!obj||obj->kind!=PY3_SOBJ_AESGCM||obj->count!=1)return so_err("TypeError","AESGCM instance required");
    if(!nonce||nonce->kind!=PY3_SOBJ_BYTES||!data||data->kind!=PY3_SOBJ_BYTES||!aad||(aad->kind!=PY3_SOBJ_BYTES&&aad->kind!=PY3_SOBJ_NONE))return so_err("TypeError","AEAD requires bytes or None associated data");
    if(nonce->num<8||nonce->num>128)return so_err("ValueError","nonce must be between 8 and 128 bytes");
    if(decrypt&&data->num<16)return so_err("InvalidTag","");
    if(!decrypt&&data->num>SO_MAX_TEXT-16)return so_err("OverflowError","AEAD output exceeds native domain");
    SOValue *key=so_get(obj->items[0].v);if(!key||key->kind!=PY3_SOBJ_BYTES)return so_cx_error();
    CX_FN(cipher,key->num==16?"EVP_aes_128_gcm":key->num==24?"EVP_aes_192_gcm":"EVP_aes_256_gcm",const void *,void);
    CX_FN(make,"EVP_CIPHER_CTX_new",void *,void);CX_FN(drop,"EVP_CIPHER_CTX_free",void,void *);
    CX_FN(init,"EVP_CipherInit_ex",int,void *,const void *,void *,const unsigned char *,const unsigned char *,int);
    CX_FN(ctrl,"EVP_CIPHER_CTX_ctrl",int,void *,int,int,void *);
    CX_FN(update,"EVP_CipherUpdate",int,void *,unsigned char *,int *,const unsigned char *,int);
    CX_FN(final,"EVP_CipherFinal_ex",int,void *,unsigned char *,int *);
    CX_FN(clean,"OPENSSL_cleanse",void,void *,size_t);
    if(!cipher||!make||!drop||!init||!ctrl||!update||!final||!clean)return so_cx_error();
    int len=(int)data->num-(decrypt?16:0),got=0,tail=0,enc=!decrypt;
    size_t cap=(size_t)len+32;unsigned char *out=malloc(cap);if(!out)return 0;
    void *ctx=make();SORef r=0;
    /* EVP_CTRL_AEAD_SET_IVLEN=0x9; GET_TAG=0x10; SET_TAG=0x11. */
    if(!ctx||init(ctx,cipher(),NULL,NULL,NULL,enc)!=1||ctrl(ctx,0x9,(int)nonce->num,NULL)!=1||init(ctx,NULL,NULL,(unsigned char*)key->text,(unsigned char*)nonce->text,enc)!=1)goto done;
    if(aad->kind==PY3_SOBJ_BYTES&&aad->num&&update(ctx,NULL,&got,(unsigned char*)aad->text,(int)aad->num)!=1)goto done;
    got=0;if(update(ctx,out,&got,(unsigned char*)data->text,len)!=1||got!=len)goto done;
    if(decrypt&&ctrl(ctx,0x11,16,data->text+len)!=1)goto done;
    if(final(ctx,out+got,&tail)!=1){if(decrypt)r=so_err("InvalidTag","");goto done;}
    if(tail!=0)goto done;
    if(!decrypt&&ctrl(ctx,0x10,16,out+len)!=1)goto done;
    r=so_bytes_new(out,(size_t)len+(decrypt?0:16));
done:if(ctx)drop(ctx);clean(out,cap);free(out);return r?r:so_cx_error();
}
static inline SORef so_cx_random(SOValue *n){
    if(!n||n->kind!=PY3_SOBJ_INT||n->num<0||n->num>4096)return so_err("ValueError","token length outside native domain");
    unsigned char p[4096];if(!so_entropy(p,(size_t)n->num))return so_err("OSError","OS entropy unavailable");
    SORef r=so_bytes_new(p,(size_t)n->num);CX_FN(clean,"OPENSSL_cleanse",void,void *,size_t);if(clean)clean(p,sizeof p);return r;
}
static inline int so_cx_no_password(char *buf,int size,int rw,void *data){(void)buf;(void)size;(void)rw;(void)data;return -1;}
static inline SORef so_cx_load_private(SOValue *raw){
    if(!raw||raw->kind!=PY3_SOBJ_BYTES)return so_err("TypeError","PEM key must be bytes");
    if(raw->num<=0||raw->num>1048576)return so_err("ValueError","invalid PEM private key");
    CX_FN(make,"BIO_new_mem_buf",void *,const void *,int);CX_FN(drop,"BIO_free",int,void *);
    CX_FN(read,"PEM_read_bio_PrivateKey",void *,void *,void **,int (*)(char *,int,int,void *),void *);
    if(!make||!drop||!read)return so_cx_error();void *bio=make(raw->text,(int)raw->num);if(!bio)return so_cx_error();
    void *key=read(bio,NULL,so_cx_no_password,NULL);drop(bio);return key?so_key_new(key,1):so_err("ValueError","invalid or encrypted PEM private key");
}
static inline SORef so_cx_private_pem(SOValue *key){
    if(!key||key->kind!=PY3_SOBJ_KEY||!key->num)return so_err("TypeError","private key required");
    CX_FN(method,"BIO_s_mem",const void *,void);CX_FN(make,"BIO_new",void *,const void *);CX_FN(drop,"BIO_free",int,void *);
    CX_FN(write,"PEM_write_bio_PKCS8PrivateKey",int,void *,const void *,const void *,char *,int,int (*)(char *,int,int,void *),void *);
    CX_FN(ctrl,"BIO_ctrl",long,void *,int,long,void *);
    if(!method||!make||!drop||!write||!ctrl)return so_cx_error();void *bio=make(method());if(!bio)return so_cx_error();SORef r=0;
    if(write(bio,key->key,NULL,NULL,0,NULL,NULL)==1){char *p=NULL;long n=ctrl(bio,3,0,&p);if(n>0&&n<=1048576&&p){r=so_bytes_new(p,(size_t)n);CX_FN(clean,"OPENSSL_cleanse",void,void *,size_t);if(clean)clean(p,(size_t)n);}}
    drop(bio);return r?r:so_cx_error();
}
static inline SORef so_cx_serial(void){
    CX_FN(make,"BN_new",void *,void);CX_FN(drop,"BN_clear_free",void,void *);CX_FN(rand,"BN_rand",int,void *,int,int,int);CX_FN(dec,"BN_bn2dec",char *,const void *);CX_FN(free_dec,"CRYPTO_free",void,void *,const char *,int);
    if(!make||!drop||!rand||!dec||!free_dec)return so_cx_error();void *bn=make();if(!bn)return so_cx_error();SORef r=0;
    /* 159 random bits; reject zero, rather than use a predictable serial. */
    for(int i=0;i<8&&!r;i++){if(rand(bn,159,-1,0)!=1)break;char *s=dec(bn);if(s){if(strcmp(s,"0"))r=so_exact_int(s);free_dec(s,NULL,0);}}
    drop(bn);return r?r:so_cx_error();
}
static inline SORef so_cx_name_attr(SOValue *text){
    if(!so_text_value(text)||!so_text_size(text)||so_codepoints(text->text,so_text_size(text))>64||memchr(text->text,0,so_text_size(text)))return so_err("ValueError","invalid common name");
    SORef r=so_new(PY3_SOBJ_X509_NAME_ATTR);return r&&so_add(so_get(r),0,text->identity)?r:0;
}
static inline SORef so_cx_name(SOValue *seq){
    if(!seq||(seq->kind!=PY3_SOBJ_LIST&&seq->kind!=PY3_SOBJ_TUPLE)||seq->count!=1)return so_err("NotImplementedError","only a single common name is admitted");
    SOValue *a=so_get(seq->items[0].v);if(!a||a->kind!=PY3_SOBJ_X509_NAME_ATTR||a->count!=1)return so_err("TypeError","NameAttribute required");
    SORef r=so_new(PY3_SOBJ_X509_NAME);return r&&so_add(so_get(r),0,a->items[0].v)?r:0;
}
static inline int so_cx_valid_serial(SOValue *v){
    if(!v||(v->kind!=PY3_SOBJ_INT&&v->kind!=PY3_SOBJ_BIGINT))return 0;
    if(v->kind==PY3_SOBJ_INT)return v->num>0;
    /* 2^159, exclusive. */
    const char *max="730750818665451459101842416358141509827966271488";
    size_t n=strlen(v->text),m=strlen(max);return v->text[0]!='-'&&(n<m||(n==m&&strcmp(v->text,max)<0));
}
static inline SORef so_cx_builder_set(SOValue *v,const char *field,SOValue *value){
    if(!v||v->kind!=PY3_SOBJ_X509_BUILDER||!value)return so_err("TypeError","certificate builder required");
    if(so_named(v,field))return so_err("ValueError","certificate field already set");
    int valid=0;
    if(!strcmp(field,"subject")||!strcmp(field,"issuer"))valid=value->kind==PY3_SOBJ_X509_NAME;
    else if(!strcmp(field,"public"))valid=value->kind==PY3_SOBJ_KEY&&!value->num&&py3_p256_kind(value->key)==1;
    else if(!strcmp(field,"serial"))valid=so_cx_valid_serial(value);
    else if(!strcmp(field,"before")||!strcmp(field,"after"))valid=value->kind==PY3_SOBJ_DATETIME&&value->num>=-2208988800000000LL;
    else if(!strcmp(field,"basic"))valid=value->kind==PY3_SOBJ_X509_BASIC;
    if(!valid)return so_err("ValueError","invalid or unadmitted certificate field");
    SORef r=so_new(PY3_SOBJ_X509_BUILDER);SOValue *out=so_get(r);if(!out)return 0;
    for(size_t i=0;i<v->count;i++)if(!so_add(out,v->items[i].k,v->items[i].v))return 0;
    if(!so_put_name(out,field,value->identity))return 0;
    SOValue *before=so_get(so_named(out,"before")),*after=so_get(so_named(out,"after"));
    if(before&&after&&before->num>after->num)return so_err("ValueError","invalid certificate validity interval");return r;
}
static inline SORef so_cx_certificate(void *cert){
    CX_FN(der,"i2d_X509",int,const void *,unsigned char **);CX_FN(before,"X509_get0_notBefore",const void *,const void *);CX_FN(after,"X509_get0_notAfter",const void *,const void *);
    CX_FN(to_tm,"ASN1_TIME_to_tm",int,const void *,struct tm *);CX_FN(method,"BIO_s_mem",const void *,void);CX_FN(make,"BIO_new",void *,const void *);CX_FN(drop,"BIO_free",int,void *);CX_FN(write,"PEM_write_bio_X509",int,void *,const void *);CX_FN(ctrl,"BIO_ctrl",long,void *,int,long,void *);
    if(!cert||!der||!before||!after||!to_tm||!method||!make||!drop||!write||!ctrl)return so_cx_error();
    struct tm b={0},a={0};if(to_tm(before(cert),&b)!=1||to_tm(after(cert),&a)!=1)return so_err("ValueError","invalid certificate validity");
    SORef br=so_dt_new((long long)timegm(&b)*1000000LL,0),ar=so_dt_new((long long)timegm(&a)*1000000LL,0);
    int n=der(cert,NULL);if(n<=0||n>1048576||!br||!ar)return so_cx_error();unsigned char *p=malloc((size_t)n),*q=p;if(!p)return 0;
    SORef dr=der(cert,&q)==n?so_bytes_new(p,(size_t)n):0;free(p);if(!dr)return so_cx_error();
    void *bio=make(method());if(!bio)return so_cx_error();SORef pr=0;
    if(write(bio,cert)==1){char *s=NULL;long len=ctrl(bio,3,0,&s);if(s&&len>0&&len<=1048576)pr=so_bytes_new(s,(size_t)len);}drop(bio);if(!pr)return so_cx_error();
    SORef r=so_new(PY3_SOBJ_X509_CERT);SOValue *v=so_get(r);if(!v||!so_add(v,0,dr)||!so_add(v,0,pr)||!so_add(v,0,br)||!so_add(v,0,ar))return 0;return r;
}
static inline SORef so_cx_load_cert(SOValue *raw){
    if(!raw||raw->kind!=PY3_SOBJ_BYTES)return so_err("TypeError","PEM certificate must be bytes");
    if(raw->num<=0||raw->num>1048576)return so_err("ValueError","invalid PEM certificate");
    CX_FN(make,"BIO_new_mem_buf",void *,const void *,int);CX_FN(drop,"BIO_free",int,void *);CX_FN(read,"PEM_read_bio_X509",void *,void *,void **,void *,void *);CX_FN(free_cert,"X509_free",void,void *);
    if(!make||!drop||!read||!free_cert)return so_cx_error();void *bio=make(raw->text,(int)raw->num);if(!bio)return so_cx_error();
    void *cert=read(bio,NULL,NULL,NULL);drop(bio);if(!cert)return so_err("ValueError","invalid PEM certificate");SORef r=so_cx_certificate(cert);free_cert(cert);return r;
}
static inline long long so_cx_seconds(SOValue *v){long long n=v->num/1000000;return n-(v->num%1000000<0);}
static inline SORef so_cx_sign_cert(SOValue *v,SOValue *key){
    if(!v||v->kind!=PY3_SOBJ_X509_BUILDER||!key||key->kind!=PY3_SOBJ_KEY||!key->num||py3_p256_kind(key->key)!=1)return so_err("TypeError","P-256 certificate builder and signing key required");
    SOValue *subject=so_get(so_named(v,"subject")),*issuer=so_get(so_named(v,"issuer")),*pub=so_get(so_named(v,"public")),*serial=so_get(so_named(v,"serial")),*before=so_get(so_named(v,"before")),*after=so_get(so_named(v,"after")),*basic=so_get(so_named(v,"basic"));
    if(!subject||!issuer||!pub||!serial||!before||!after)return so_err("ValueError","certificate builder incomplete");
    SOValue *sn=so_get(subject->items[0].v),*in=so_get(issuer->items[0].v);
    /* Admit self-signed transport leaves only. No silent CA/SAN omission. */
    CX_FN(eq,"EVP_PKEY_eq",int,const void *,const void *);
    if(!sn||!in||!so_eq(sn->identity,in->identity)||!eq||eq(pub->key,key->key)!=1)return so_err("NotImplementedError","only self-signed P-256 leaves admitted");
    CX_FN(make,"X509_new",void *,void);CX_FN(drop,"X509_free",void,void *);CX_FN(version,"X509_set_version",int,void *,long);CX_FN(setpub,"X509_set_pubkey",int,void *,void *);
    CX_FN(name,"X509_get_subject_name",void *,const void *);CX_FN(addname,"X509_NAME_add_entry_by_txt",int,void *,const char *,int,const unsigned char *,int,int,int);CX_FN(setissuer,"X509_set_issuer_name",int,void *,const void *);
    CX_FN(dec,"BN_dec2bn",int,void **,const char *);CX_FN(freebn,"BN_clear_free",void,void *);CX_FN(to_asn,"BN_to_ASN1_INTEGER",void *,const void *,void *);CX_FN(free_asn,"ASN1_INTEGER_free",void,void *);CX_FN(setserial,"X509_set_serialNumber",int,void *,const void *);
    CX_FN(getb,"X509_getm_notBefore",void *,const void *);CX_FN(geta,"X509_getm_notAfter",void *,const void *);CX_FN(settime,"ASN1_TIME_set",void *,void *,time_t);
    CX_FN(extmake,"X509V3_EXT_conf_nid",void *,void *,void *,int,const char *);CX_FN(extadd,"X509_add_ext",int,void *,void *,int);CX_FN(extfree,"X509_EXTENSION_free",void,void *);
    CX_FN(sha,"EVP_sha256",const void *,void);CX_FN(sign,"X509_sign",int,void *,void *,const void *);
    if(!make||!drop||!version||!setpub||!name||!addname||!setissuer||!dec||!freebn||!to_asn||!free_asn||!setserial||!getb||!geta||!settime||!extmake||!extadd||!extfree||!sha||!sign)return so_cx_error();
    void *cert=make(),*bn=NULL,*asn=NULL,*ext=NULL;SORef r=0;if(!cert)goto done;
    char buf[32];const char *s=serial->text;if(serial->kind==PY3_SOBJ_INT){snprintf(buf,sizeof buf,"%lld",serial->num);s=buf;}
    if(!version(cert,2)||!setpub(cert,pub->key)||dec(&bn,s)<=0||!(asn=to_asn(bn,NULL))||!setserial(cert,asn))goto done;
    void *subjectname=name(cert);if(!subjectname||!addname(subjectname,"CN",0x1000,(unsigned char*)sn->text,(int)so_text_size(sn),-1,0)||!setissuer(cert,subjectname))goto done;
    if(!settime(getb(cert),(time_t)so_cx_seconds(before))||!settime(geta(cert),(time_t)so_cx_seconds(after)))goto done;
    /* NID_basic_constraints=87. Only the admitted leaf extension. */
    if(basic){ext=extmake(NULL,NULL,87,basic->num?"critical,CA:FALSE":"CA:FALSE");if(!ext||!extadd(cert,ext,-1))goto done;}
    if(sign(cert,key->key,sha())<=0)goto done;r=so_cx_certificate(cert);
done:if(ext)extfree(ext);if(asn)free_asn(asn);if(bn)freebn(bn);if(cert)drop(cert);return r?r:so_cx_error();
}
/* RFC 4648 Base32 for the existing OTP path. CPython permits nonzero
 * unused pad bits; callers that require canonical spelling re-encode. */
static inline SORef so_cx_base32(SOValue *v,int decode){
    static const char alphabet[]="ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
    CX_FN(clean,"OPENSSL_cleanse",void,void *,size_t);if(!clean)return so_cx_error();
    if(!v||(!decode&&v->kind!=PY3_SOBJ_BYTES)||(decode&&v->kind!=PY3_SOBJ_BYTES&&!so_text_value(v)))return so_err("TypeError","base32 operand must be binary or ASCII decoding text");
    size_t n=v->kind==PY3_SOBJ_BYTES?(size_t)v->num:so_text_size(v),cap;
    if(!decode){cap=((n+4)/5)*8;if(cap>SO_MAX_TEXT)return so_err("OverflowError","base32 output exceeds native domain");}
    else {if(n%8)return so_err("BinasciiError","Incorrect padding");cap=n/8*5;}
    unsigned char *out=malloc(cap+1);if(!out)return 0;
    unsigned accum=0,bits=0;size_t used=0;SORef r=0;
    if(!decode){for(size_t i=0;i<n;i++){accum=(accum<<8)|(unsigned char)v->text[i];bits+=8;while(bits>=5){bits-=5;out[used++]=alphabet[(accum>>bits)&31];}accum&=(1u<<bits)-1;}
        if(bits)out[used++]=alphabet[(accum<<(5-bits))&31];while(used<cap)out[used++]='=';r=so_bytes_new(out,used);
    }else{
        size_t raw=n;while(raw&&v->text[raw-1]=='=')raw--;size_t pad=n-raw;
        if(pad!=0&&pad!=1&&pad!=3&&pad!=4&&pad!=6){r=so_err("BinasciiError","Incorrect padding");goto done;}
        for(size_t i=0;i<raw;i++){unsigned char ch=(unsigned char)v->text[i];unsigned q;
            if(ch>='A'&&ch<='Z')q=ch-'A';else if(ch>='2'&&ch<='7')q=ch-'2'+26;else {r=so_err("BinasciiError","Non-base32 digit found");goto done;}
            accum=(accum<<5)|q;bits+=5;if(bits>=8){bits-=8;out[used++]=(unsigned char)(accum>>bits);accum&=(1u<<bits)-1;}}
        r=so_bytes_new(out,used);
    }
done:clean(out,cap+1);free(out);return r;
}
static inline SORef so_cx_hmac_bytes(SOValue *key,SOValue *msg){
    if(!key||!msg||key->kind!=PY3_SOBJ_BYTES||msg->kind!=PY3_SOBJ_BYTES)return so_err("TypeError","HMAC key and message must be bytes");
    CX_FN(clean,"OPENSSL_cleanse",void,void *,size_t);if(!clean)return so_cx_error();
    char *hex=NULL;size_t len=0;unsigned char digest[32];SORef r=0;
    if(!py3_hmac_sha256(key->text,(size_t)key->num,msg->text,(size_t)msg->num,&hex,&len)||len!=64)goto done;
    for(size_t i=0;i<32;i++){int hi=so_hex((unsigned char)hex[2*i]),lo=so_hex((unsigned char)hex[2*i+1]);if(hi<0||lo<0)goto done;digest[i]=(unsigned char)(hi*16+lo);}
    r=so_bytes_new(digest,sizeof digest);
done:clean(digest,sizeof digest);if(hex){clean(hex,len);free(hex);}return r?r:so_cx_error();
}
static inline SORef so_cx_dispatch(const char *cmd,SORef *args,size_t n,int *handled){
    SOValue *x=n?so_get(args[0]):NULL,*y=n>1?so_get(args[1]):NULL,*z=n>2?so_get(args[2]):NULL;*handled=1;
    #define CX(s) (!strcmp(cmd,s))
    if(CX("aead_new")&&n==1)return so_aes_new(x);
    if((CX("aead_encrypt")||CX("aead_decrypt"))&&n==4)return so_aes_effect(CX("aead_decrypt"),x,y,z,so_get(args[3]));
    if(CX("secret_token_bytes")&&n==1)return so_cx_random(x);
    if((CX("b32encode")||CX("b32decode"))&&n==1)return so_cx_base32(x,CX("b32decode"));
    if(CX("crypto:hmac_sha256_bytes")&&n==2)return so_cx_hmac_bytes(x,y);
    if(CX("crypto:load_private")&&n==1)return so_cx_load_private(x);
    if(CX("crypto:private_pem")&&n==1)return so_cx_private_pem(x);
    if(CX("crypto:isprivate")&&n==1)return so_num(PY3_SOBJ_BOOL,x&&x->kind==PY3_SOBJ_KEY&&x->num&&py3_p256_is_ec(x->key));
    if(CX("x509_serial")&&!n)return so_cx_serial();
    if(CX("x509_name_attr")&&n==1)return so_cx_name_attr(x);
    if(CX("x509_name")&&n==1)return so_cx_name(x);
    if(CX("x509_builder")&&!n)return so_new(PY3_SOBJ_X509_BUILDER);
    if(CX("x509_basic")&&n==2){if(!x||x->kind!=PY3_SOBJ_BOOL||x->num||!y||y->kind!=PY3_SOBJ_NONE)return so_err("NotImplementedError","only leaf basic constraints admitted");return so_num(PY3_SOBJ_X509_BASIC,0);}
    if(CX("x509_extension")&&n==3){if(!y||y->kind!=PY3_SOBJ_X509_BASIC||!z||z->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","leaf basic constraints and critical boolean required");SORef r=so_num(PY3_SOBJ_X509_BASIC,z->num);return r?so_cx_builder_set(x,"basic",so_get(r)):0;}
    if(!strncmp(cmd,"x509_set:",9)&&n==2)return so_cx_builder_set(x,cmd+9,y);
    if(CX("x509_sign")&&n==2)return so_cx_sign_cert(x,y);
    if(CX("x509_load")&&n==1)return so_cx_load_cert(x);
    if((CX("x509_pem")||CX("x509_der"))&&n==1)return x&&x->kind==PY3_SOBJ_X509_CERT&&x->count==4?x->items[CX("x509_pem")?1:0].v:so_err("TypeError","certificate required");
    if(x&&x->kind==PY3_SOBJ_X509_CERT&&x->count==4&&n==1){if(CX("attr:not_valid_before_utc"))return x->items[2].v;if(CX("attr:not_valid_after_utc"))return x->items[3].v;}
    #undef CX
    *handled=0;return 0;
}
#undef CX_FN
#endif
