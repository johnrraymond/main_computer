/* Scoped eth-account adapter for the Hub's legacy EIP-155 transaction.
 * OpenSSL owns secp256k1 operations. RFC6979 HMAC-SHA256 supplies the
 * deterministic nonce; low-S normalization preserves Ethereum recovery.
 * No RPC, key generation, typed transactions, or arbitrary Account API. */
static const unsigned char so_eth_order[32]={0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xfe,0xba,0xae,0xdc,0xe6,0xaf,0x48,0xa0,0x3b,0xbf,0xd2,0x5e,0x8c,0xd0,0x36,0x41,0x41};
static const unsigned char so_eth_half[32]={0x7f,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0x5d,0x57,0x6e,0x73,0x57,0xa4,0x50,0x1d,0xdf,0xe9,0x2f,0x46,0x68,0x1b,0x20,0xa0};
static inline void so_eth_clean(void *p,size_t n){volatile unsigned char *q=p;while(n--)*q++=0;}
static inline int so_eth_nonzero(const unsigned char *p,size_t n){unsigned x=0;while(n--)x|=*p++;return x!=0;}
static inline void so_eth_sub(unsigned char a[32],const unsigned char x[32],const unsigned char y[32]){unsigned b=0;for(int i=31;i>=0;i--){unsigned v=(unsigned)x[i]+256-y[i]-b;a[i]=(unsigned char)v;b=v<256;}}
static inline int so_eth_unhex(const char *s,size_t n,unsigned char *out){if(n%2)return 0;for(size_t i=0;i<n/2;i++){int a=so_hex((unsigned char)s[2*i]),b=so_hex((unsigned char)s[2*i+1]);if(a<0||b<0)return 0;out[i]=(unsigned char)(a*16+b);}return 1;}
static inline int so_eth_key(SOValue *v,unsigned char key[32]){if(!so_is_text(v))return 0;const char *p=v->text;if(!strncmp(p,"0x",2)||!strncmp(p,"0X",2))p+=2;return strlen(p)==64&&so_eth_unhex(p,64,key)&&so_eth_nonzero(key,32)&&memcmp(key,so_eth_order,32)<0;}
static inline void so_eth_checksum_bytes(const unsigned char addr[20],char out[43]){static const char hex[]="0123456789abcdef";out[0]='0';out[1]='x';for(size_t i=0;i<20;i++){out[2+2*i]=hex[addr[i]>>4];out[3+2*i]=hex[addr[i]&15];}out[42]=0;unsigned char hash[32];so_keccak256((unsigned char*)out+2,40,hash);for(size_t i=0;i<40;i++){unsigned h=i%2?hash[i/2]&15:hash[i/2]>>4;if(h>=8&&out[i+2]>='a')out[i+2]-=32;}}
static inline int so_eth_hmac(const unsigned char key[32],const unsigned char *msg,size_t n,unsigned char out[32]){
    SO_CRYPTO_FN(hmac,"HMAC",unsigned char *,const void *,const void *,int,const unsigned char *,size_t,unsigned char *,unsigned int *);SO_CRYPTO_FN(sha,"EVP_sha256",const void *,void);
    unsigned char buf[32];unsigned int k=0;int ok=hmac&&sha&&hmac(sha(),key,32,msg,n,buf,&k)&&k==32;if(ok)memcpy(out,buf,32);so_eth_clean(buf,sizeof buf);return ok;
}
/* Return public address, and optionally a deterministic signature of digest.
 * No secret arithmetic in the object-store implementation. BIGNUMs holding
 * secret scalars are flagged constant-time and clear-freed. */
static inline int so_eth_curve(const unsigned char key[32],const unsigned char *digest,unsigned char addr[20],unsigned char rs[64],unsigned *parity){
    SO_CRYPTO_FN(nid,"OBJ_txt2nid",int,const char *);SO_CRYPTO_FN(kn,"EC_KEY_new_by_curve_name",void *,int);SO_CRYPTO_FN(kf,"EC_KEY_free",void,void *);SO_CRYPTO_FN(kg,"EC_KEY_get0_group",const void *,const void *);SO_CRYPTO_FN(kpriv,"EC_KEY_set_private_key",int,void *,const void *);SO_CRYPTO_FN(kpub,"EC_KEY_set_public_key",int,void *,const void *);
    SO_CRYPTO_FN(pn,"EC_POINT_new",void *,const void *);SO_CRYPTO_FN(pf,"EC_POINT_clear_free",void,void *);SO_CRYPTO_FN(mul,"EC_POINT_mul",int,const void *,void *,const void *,const void *,const void *,void *);SO_CRYPTO_FN(xy,"EC_POINT_get_affine_coordinates",int,const void *,const void *,void *,void *,void *);
    SO_CRYPTO_FN(cn,"BN_CTX_secure_new",void *,void);SO_CRYPTO_FN(cf,"BN_CTX_free",void,void *);SO_CRYPTO_FN(bn,"BN_secure_new",void *,void);SO_CRYPTO_FN(bf,"BN_clear_free",void,void *);SO_CRYPTO_FN(load,"BN_bin2bn",void *,const unsigned char *,int,void *);SO_CRYPTO_FN(store,"BN_bn2binpad",int,const void *,unsigned char *,int);SO_CRYPTO_FN(flags,"BN_set_flags",void,void *,int);SO_CRYPTO_FN(inv,"BN_mod_inverse",void *,void *,const void *,const void *,void *);
    SO_CRYPTO_FN(sign,"ECDSA_do_sign_ex",void *,const unsigned char *,int,const void *,const void *,void *);SO_CRYPTO_FN(getrs,"ECDSA_SIG_get0",void,const void *,const void **,const void **);SO_CRYPTO_FN(sf,"ECDSA_SIG_free",void,void *);
    if(!nid||!kn||!kf||!kg||!kpriv||!kpub||!pn||!pf||!mul||!xy||!cn||!cf||!bn||!bf||!load||!store||!flags||!inv||!sign||!getrs||!sf)return 0;
    void *ek=NULL,*point=NULL,*ctx=NULL,*d=NULL,*x=NULL,*y=NULL,*nonce=NULL,*order=NULL,*kinv=NULL,*sig=NULL;const void *group=NULL;int ok=0;
    unsigned char pub[64]={0},hash[32]={0},K[32]={0},V[32],material[97]={0},reduced[32]={0};memset(V,1,32);
    int id=nid("secp256k1");if(!id||!(ek=kn(id))||!(group=kg(ek))||!(point=pn(group))||!(ctx=cn())||!(d=bn())||!(x=bn())||!(y=bn()))goto done;
    flags(d,4);if(!load(key,32,d)||!mul(group,point,d,NULL,NULL,ctx)||!xy(group,point,x,y,ctx)||store(x,pub,32)!=32||store(y,pub+32,32)!=32)goto done;
    so_keccak256(pub,64,hash);memcpy(addr,hash+12,20);if(!digest){ok=1;goto done;}
    if(!kpriv(ek,d)||!kpub(ek,point)||!(nonce=bn())||!(order=bn())||!(kinv=bn())||!load(so_eth_order,32,order))goto done;flags(nonce,4);flags(kinv,4);
    memcpy(reduced,digest,32);if(memcmp(reduced,so_eth_order,32)>=0)so_eth_sub(reduced,reduced,so_eth_order);
    memcpy(material,V,32);material[32]=0;memcpy(material+33,key,32);memcpy(material+65,reduced,32);
    if(!so_eth_hmac(K,material,97,K)||!so_eth_hmac(K,V,32,V))goto done;
    memcpy(material,V,32);material[32]=1;if(!so_eth_hmac(K,material,97,K)||!so_eth_hmac(K,V,32,V))goto done;
    for(unsigned attempt=0;attempt<128;attempt++){
        if(!so_eth_hmac(K,V,32,V))goto done;
        if(so_eth_nonzero(V,32)&&memcmp(V,so_eth_order,32)<0){
            if(!load(V,32,nonce)||!mul(group,point,nonce,NULL,NULL,ctx)||!xy(group,point,x,y,ctx)||store(x,pub,32)!=32||store(y,pub+32,32)!=32)goto done;
            /* Ethereum carries only y parity, not the rare x>=order bit. */
            if(so_eth_nonzero(pub,32)&&memcmp(pub,so_eth_order,32)<0){
                if(!inv(kinv,nonce,order,ctx))goto done;
                sig=sign(digest,32,kinv,x,ek);if(!sig)goto done;
                const void *rr=NULL,*ss=NULL;getrs(sig,&rr,&ss);if(!rr||!ss||store(rr,rs,32)!=32||store(ss,rs+32,32)!=32||memcmp(rs,pub,32))goto done;
                if(so_eth_nonzero(rs+32,32)&&memcmp(rs+32,so_eth_order,32)<0){*parity=pub[63]&1;if(memcmp(rs+32,so_eth_half,32)>0){so_eth_sub(rs+32,so_eth_order,rs+32);*parity^=1;}ok=1;goto done;}
                sf(sig);sig=NULL;
            }
        }
        memcpy(material,V,32);material[32]=0;if(!so_eth_hmac(K,material,33,K)||!so_eth_hmac(K,V,32,V))goto done;
    }
 done:if(sig)sf(sig);if(point)pf(point);if(ek)kf(ek);if(ctx)cf(ctx);bf(d);bf(x);bf(y);bf(nonce);bf(order);bf(kinv);so_eth_clean(K,sizeof K);so_eth_clean(V,sizeof V);so_eth_clean(material,sizeof material);so_eth_clean(reduced,sizeof reduced);so_eth_clean(pub,sizeof pub);so_eth_clean(hash,sizeof hash);return ok;
}
static inline int so_eth_uint(SOValue *v,unsigned char out[32]){if(!so_integer(v)||v->kind==PY3_SOBJ_BOOL)return 0;uint32_t bits[SO_BIT_WORDS];if(!so_bits_load(v,bits,0))return 0;for(size_t i=8;i<SO_BIT_WORDS;i++)if(bits[i])return 0;for(size_t i=0;i<32;i++)out[31-i]=(unsigned char)(bits[i/4]>>((i%4)*8));return 1;}
static inline int so_rlp_prefix(SOBuf *b,size_t n,unsigned base){if(n<=55)return so_bc(b,(char)(base+n));unsigned char bytes[sizeof(size_t)];size_t k=0;for(size_t v=n;v;v>>=8)bytes[sizeof bytes-1-k++]=(unsigned char)v;return so_bc(b,(char)(base+55+k))&&so_buf(b,(const char*)bytes+sizeof bytes-k,k);}
static inline int so_rlp_string(SOBuf *b,const unsigned char *p,size_t n){return n==1&&p[0]<128?so_bc(b,(char)p[0]):so_rlp_prefix(b,n,0x80)&&(!n||so_buf(b,(const char*)p,n));}
static inline int so_rlp_integer(SOBuf *b,const unsigned char *p,size_t n){while(n&&!*p){p++;n--;}return so_rlp_string(b,p,n);}
static inline int so_rlp_list(SOBuf *b,SOBuf *body){return so_rlp_prefix(b,body->n,0xc0)&&so_buf(b,body->p,body->n);}
static inline SORef so_eth_account_address(SOValue *v){unsigned char key[32]={0},addr[20];char text[43];SORef result=0;if(!so_eth_key(v,key)){result=so_err("ValueError","invalid secp256k1 private key");goto done;}if(!so_eth_curve(key,NULL,addr,NULL,NULL)){result=so_err("RuntimeError","native secp256k1 address derivation failed");goto done;}so_eth_checksum_bytes(addr,text);SORef fields[]={so_text(PY3_SOBJ_STR,"address"),so_text(PY3_SOBJ_STR,text)};if(fields[0]&&fields[1])result=so_record_new("eth_account.LocalAccount",fields,2);done:so_eth_clean(key,sizeof key);return result;}
static inline SORef so_eth_sign_legacy(SOValue *tx,SOValue *secret){
    SORef result=0;unsigned char key[32]={0},addr[20],to[20],nums[5][32],rs[64],v[33]={0},digest[32];unsigned parity=0;char checksum[43];unsigned char *data=NULL;SOBuf base={0},body={0},wire={0};
    if(!so_eth_key(secret,key)){result=so_err("ValueError","invalid secp256k1 private key");goto done;}
    if(!tx||tx->kind!=PY3_SOBJ_DICT||tx->count!=7){result=so_err("ValueError","legacy EIP-155 transaction requires seven reviewed fields");goto done;}
    const char *names[]={"nonce","gasPrice","gas","value","chainId"};for(size_t i=0;i<5;i++)if(!so_eth_uint(so_get(so_named(tx,names[i])),nums[i])){result=so_err("ValueError","legacy transaction requires unsigned uint256 fields");goto done;}
    if(!so_eth_nonzero(nums[4],32)){result=so_err("ValueError","positive chainId required");goto done;}
    SOValue *dest=so_get(so_named(tx,"to")),*payload=so_get(so_named(tx,"data"));if(!so_is_text(dest)||strlen(dest->text)!=42||strncmp(dest->text,"0x",2)||!so_eth_unhex(dest->text+2,40,to)){result=so_err("ValueError","legacy transaction requires a destination address");goto done;}
    so_eth_checksum_bytes(to,checksum);if(strcmp(dest->text,checksum)){result=so_err("ValueError","destination address must be checksummed");goto done;}
    if(!so_is_text(payload)||strncmp(payload->text,"0x",2)){result=so_err("ValueError","legacy transaction requires 0x-prefixed calldata");goto done;}size_t n=strlen(payload->text+2);if(n%2||n>SO_MAX_TEXT-512||!(data=malloc(n/2+1))||!so_eth_unhex(payload->text+2,n,data)){result=so_err("ValueError","invalid legacy transaction calldata");goto done;}
    if(!so_rlp_integer(&base,nums[0],32)||!so_rlp_integer(&base,nums[1],32)||!so_rlp_integer(&base,nums[2],32)||!so_rlp_string(&base,to,20)||!so_rlp_integer(&base,nums[3],32)||!so_rlp_string(&base,data,n/2)||!so_buf(&body,base.p,base.n)||!so_rlp_integer(&body,nums[4],32)||!so_rlp_integer(&body,NULL,0)||!so_rlp_integer(&body,NULL,0)||!so_rlp_list(&wire,&body))goto done;
    so_keccak256((unsigned char*)wire.p,wire.n,digest);if(!so_eth_curve(key,digest,addr,rs,&parity)){result=so_err("RuntimeError","native legacy transaction signing failed");goto done;}
    unsigned carry=35+parity;for(int i=31;i>=0;i--){unsigned k=2u*nums[4][i]+carry;v[i+1]=(unsigned char)k;carry=k>>8;}v[0]=(unsigned char)carry;
    free(body.p);body=(SOBuf){0};free(wire.p);wire=(SOBuf){0};if(!so_buf(&body,base.p,base.n)||!so_rlp_integer(&body,v,33)||!so_rlp_integer(&body,rs,32)||!so_rlp_integer(&body,rs+32,32)||!so_rlp_list(&wire,&body))goto done;
    SORef raw=so_bytes_new(wire.p,wire.n);SORef fields[]={so_text(PY3_SOBJ_STR,"raw_transaction"),raw};if(fields[0]&&raw)result=so_record_new("eth_account.SignedTransaction",fields,2);
 done:so_eth_clean(key,sizeof key);free(data);free(base.p);free(body.p);free(wire.p);return result;
}
