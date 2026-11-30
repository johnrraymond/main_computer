/* Process-lifetime stream identities. The random prefix remains opaque;
 * the fixed-width suffix is injective over successful sequence advances.
 * No state reset is permitted while the service is running. */
static size_t parity_next_id(uint64_t *sequence,const char *nonce,size_t n,char out[81]){
    static const char hex[]="0123456789abcdef";
    if(!nonce||n!=24||*sequence==UINT64_MAX)return 0;
    for(size_t i=0;i<n;i++){
        unsigned char c=(unsigned char)nonce[i];
        if(!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='-'||c=='_'))return 0;
    }
    uint64_t next=*sequence+1;
    memcpy(out,nonce,24);out[24]='-';
    for(unsigned i=0;i<16;i++)out[25+i]=hex[(next>>(60-4*i))&15u];
    out[41]='\0';*sequence=next;return 41;
}
