/* Experimental reusable packed-byte primitives. No SEH policy. */
#ifndef PY3_BAKEOFF_PRIMITIVES_H
#define PY3_BAKEOFF_PRIMITIVES_H
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
static const char bk_alphabet[]="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
static inline void bk_mask(unsigned char *p,size_t n,const unsigned char key[4]) {
    for(size_t i=0;i<n;i++) p[i]^=key[i&3];
}
static inline size_t bk_encode(const unsigned char *p,size_t n,char *out) {
    size_t i=0,j=0;
    for(;i+3<=n;i+=3) {
        unsigned v=((unsigned)p[i]<<16)|((unsigned)p[i+1]<<8)|p[i+2];
        out[j++]=bk_alphabet[v>>18]; out[j++]=bk_alphabet[(v>>12)&63];
        out[j++]=bk_alphabet[(v>>6)&63]; out[j++]=bk_alphabet[v&63];
    }
    if(i<n) {
        unsigned v=((unsigned)p[i]<<16)|((i+1<n?(unsigned)p[i+1]:0)<<8);
        out[j++]=bk_alphabet[v>>18];out[j++]=bk_alphabet[(v>>12)&63];
        out[j++]=i+1<n?bk_alphabet[(v>>6)&63]:'=';out[j++]='=';
    }
    return j;
}
static inline int bk_digit(unsigned char c) {
    if(c>='A'&&c<='Z')return c-'A';
    if(c>='a'&&c<='z')return c-'a'+26;
    if(c>='0'&&c<='9')return c-'0'+52;
    if(c=='+')return 62;
    if(c=='/')return 63;
    return -1;
}
/* Fast path only: reject noncanonical encodings (including nonzero pad bits).
 * The generated caller uses the original decoder for these cases. */
static inline int bk_decode(const char *p,size_t n,unsigned char *out,size_t *len) {
    size_t j=0;
    if(n%4)return 0;
    for(size_t i=0;i<n;i+=4) {
        int a=bk_digit(p[i]),b=bk_digit(p[i+1]),c=bk_digit(p[i+2]),d=bk_digit(p[i+3]);
        if(a<0||b<0)return 0;
        out[j++]=(unsigned char)((a<<2)|(b>>4));
        if(c<0) { if(i+4!=n||p[i+2]!='='||p[i+3]!='='||(b&15))return 0; break; }
        out[j++]=(unsigned char)((b<<4)|(c>>2));
        if(d<0) { if(i+4!=n||p[i+3]!='='||(c&3))return 0; break; }
        out[j++]=(unsigned char)((c<<6)|d);
    }
    *len=j;return 1;
}
#endif
