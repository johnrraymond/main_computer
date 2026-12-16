/* Shared bounded standard-library operations. No application-specific dispatch. */
#ifndef PY3_SERVICE_COMMON_H
#define PY3_SERVICE_COMMON_H
static inline int so_common_add_text(SOValue *out,SOBuf *buf){
    SORef item=so_text_span(buf->p?buf->p:"",buf->n);
    buf->n=0;if(buf->p)buf->p[0]=0;
    return item&&so_add(out,0,item);
}
static inline int so_common_csv_field(SOValue *out,SOBuf *buf){
    return so_codepoints(buf->p?buf->p:"",buf->n)<=131072&&so_common_add_text(out,buf);
}
static inline SORef so_common_csv(SOValue *lines){
    /* list(csv.reader(lines)), default Excel dialect, non-strict.
     * Input is an already materialized sequence, not a lazy iterator. */
    if(!lines||(lines->kind!=PY3_SOBJ_LIST&&lines->kind!=PY3_SOBJ_TUPLE))return so_err("TypeError","CSV materialization requires list or tuple of lines");
    SORef result=so_new(PY3_SOBJ_LIST),row=0;SOValue *out=so_get(result),*fields=NULL;SOBuf buf={0};
    if(!out)return 0;
    enum {START,FIELD,QUOTED,AFTER,ENDLINE} state=START;
    for(size_t i=0;i<lines->count;i++){
        SOValue *line=so_get(lines->items[i].v);if(!so_text_value(line)){free(buf.p);return so_err("CSVError","iterator should return strings");}
        if(!fields){row=so_new(PY3_SOBJ_LIST);fields=so_get(row);if(!fields)goto fail;}
        size_t n=so_text_size(line);int active=(state==QUOTED)||fields->count;
        for(size_t j=0;j<n;j++){
            char c=line->text[j];
            if(state==ENDLINE){if(c!='\r'&&c!='\n'){free(buf.p);return so_err("CSVError","new-line character seen in unquoted field");}continue;}
            if(state==QUOTED){if(c=='"')state=AFTER;else if(!so_bc(&buf,c))goto fail;continue;}
            if(state==AFTER&&c=='"'){if(!so_bc(&buf,c))goto fail;state=QUOTED;continue;}
            if(c=='\n'||c=='\r'){
                if(active||state!=START){if(!so_common_csv_field(fields,&buf))goto fail;}
                state=ENDLINE;continue;
            }
            active=1;
            if(c==','){if(!so_common_csv_field(fields,&buf))goto fail;state=START;continue;}
            if(state==START&&c=='"'){state=QUOTED;continue;}
            if(!so_bc(&buf,c))goto fail;state=FIELD;
        }
        if(state==QUOTED)continue;
        if(state!=ENDLINE&&(active||state!=START)){if(!so_common_csv_field(fields,&buf))goto fail;}
        if(!so_add(out,0,row))goto fail;fields=NULL;state=START;
    }
    if(fields){if(!so_common_csv_field(fields,&buf)||!so_add(out,0,row))goto fail;}
    free(buf.p);return result;
fail:{int oversized=so_codepoints(buf.p?buf.p:"",buf.n)>131072;free(buf.p);return so_err(oversized?"CSVError":"OverflowError",oversized?"field larger than field limit (131072)":"CSV exceeds native resource bound");}
}
static inline SORef so_common_html(SOValue *x,SOValue *quote){
    if(!so_text_value(x)||!quote||quote->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","html.escape requires text and boolean quote");
    SOBuf b={0};for(size_t i=0;i<so_text_size(x);i++){
        const char *s=NULL;char c=x->text[i];switch(c){case '&':s="&amp;";break;case '<':s="&lt;";break;case '>':s="&gt;";break;case '"':if(quote->num)s="&quot;";break;case '\'':if(quote->num)s="&#x27;";break;}
        if(!(s?so_bs(&b,s):so_bc(&b,c))){free(b.p);return so_err("OverflowError","escaped text exceeds native bound");}
    }SORef r=so_text_span(b.p?b.p:"",b.n);free(b.p);return r;
}
static inline SORef so_common_math(const char *cmd,SOValue *x){
    if(!strcmp(cmd,"common_math_fsum")){
        if(!x||(x->kind!=PY3_SOBJ_LIST&&x->kind!=PY3_SOBJ_TUPLE))return so_err("TypeError","fsum requires materialized sequence");
        if(fegetround()!=FE_TONEAREST)return so_err("RuntimeError","fsum requires nearest-even rounding");
        double p[2048];size_t n=0;double hi=0,lo=0;
        for(size_t j=0;j<x->count;j++){
            SOValue *v=so_get(x->items[j].v);double a,b;if(!v||v->kind==PY3_SOBJ_COMPLEX||!so_real_parts(v,&a,&b))return so_err("TypeError","fsum requires finite real numbers");
            if(!isfinite(a))return so_err("OverflowError","nonfinite fsum operand");
            size_t i=0;for(size_t k=0;k<n;k++){double y=p[k];if(fabs(a)<fabs(y)){double tmp=a;a=y;y=tmp;}hi=a+y;if(!isfinite(hi))return so_err("OverflowError","intermediate overflow in fsum");volatile double yr=hi-a;lo=y-yr;if(lo!=0)p[i++]=lo;a=hi;}
            n=i;if(a!=0){if(n>=sizeof(p)/sizeof(p[0]))return so_err("OverflowError","fsum partials exceed native bound");p[n++]=a;}
        }
        hi=0;lo=0;if(n){hi=p[--n];while(n){double a=hi,y=p[--n];hi=a+y;volatile double yr=hi-a;lo=y-yr;if(lo!=0)break;}if(n&&((lo<0&&p[n-1]<0)||(lo>0&&p[n-1]>0))){double y=lo*2,a=hi+y;volatile double yr=a-hi;if(y==yr)hi=a;}}
        return so_real_new(PY3_SOBJ_FLOAT,hi,0);
    }
    if(!x||x->kind==PY3_SOBJ_COMPLEX||(!so_integer(x)&&x->kind!=PY3_SOBJ_FLOAT))return so_err("TypeError","math operation requires real number");
    if(strcmp(cmd,"common_math_isfinite")&&so_integer(x))return x->kind==PY3_SOBJ_BOOL?so_num(PY3_SOBJ_INT,x->num):x->identity;
    double a,b;if(!so_real_parts(x,&a,&b))return so_err("OverflowError","number exceeds binary64 domain");
    if(!strcmp(cmd,"common_math_isfinite"))return so_num(PY3_SOBJ_BOOL,isfinite(a));
    char buf[384];double v=!strcmp(cmd,"common_math_ceil")?ceil(a):floor(a);if(v==0)v=0;
    int k=snprintf(buf,sizeof buf,"%.0f",v);if(k<1||k>SO_MAX_INT_DIGITS+(buf[0]=='-'))return so_err("OverflowError","integer exceeds native domain");return so_exact_int(buf);
}
static inline int so_common_shell_safe(unsigned char c){return c&&((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||strchr("_@%+=:,./-",c));}
static inline SORef so_common_quote(SOValue *x){
    if(!so_text_value(x))return so_err("TypeError","shlex.quote requires text");
    size_t n=so_text_size(x),i=0;while(i<n&&so_common_shell_safe((unsigned char)x->text[i]))i++;
    if(n&&i==n)return x->identity;
    SOBuf b={0};if(!so_bc(&b,'\''))goto fail;
    for(i=0;i<n;i++)if(!(x->text[i]=='\''?so_bs(&b,"'\"'\"'"):so_bc(&b,x->text[i])))goto fail;
    if(!so_bc(&b,'\''))goto fail;
    {SORef r=so_text_span(b.p,b.n);free(b.p);return r;}
fail:free(b.p);return so_err("OverflowError","quoted text exceeds native bound");
}
static inline SORef so_common_split(SOValue *x,SOValue *posix){
    if(!so_text_value(x)||!posix||posix->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","shlex.split requires text and boolean posix");
    SORef r=so_new(PY3_SOBJ_LIST);SOValue *out=so_get(r);SOBuf b={0};if(!out)return 0;
    size_t n=so_text_size(x);int active=0;char q=0;
    for(size_t i=0;i<n;i++){
        char c=x->text[i];if(q){
            if(c==q){q=0;if(!posix->num){if(!so_bc(&b,c)||!so_common_add_text(out,&b))goto fail;active=0;}continue;}
            if(posix->num&&q=='"'&&c=='\\'){
                if(++i>=n)goto escape;
                c=x->text[i];if(c!='"'&&c!='\\'&&!so_bc(&b,'\\'))goto fail;
            }
            if(!so_bc(&b,c))goto fail;continue;
        }
        if(c==' '||c=='\t'||c=='\r'||c=='\n'){if(active&&!so_common_add_text(out,&b))goto fail;active=0;continue;}
        if((c=='\''||c=='"')&&(posix->num||!active)){q=c;active=1;if(!posix->num&&!so_bc(&b,c))goto fail;continue;}
        active=1;if(posix->num&&c=='\\'){if(++i>=n)goto escape;c=x->text[i];}
        if(!so_bc(&b,c))goto fail;
    }
    if(q){free(b.p);return so_err("ValueError","No closing quotation");}
    if(active&&!so_common_add_text(out,&b))goto fail;
    free(b.p);return r;
escape:free(b.p);return so_err("ValueError","No escaped character");
fail:free(b.p);return so_err("OverflowError","shell tokens exceed native bound");
}
static inline SORef so_common_struct(SOValue *v,unsigned size,int unpack){
    SOValue *order=so_get(so_text(PY3_SOBJ_STR,"big")),*sign=so_get(so_num(PY3_SOBJ_BOOL,0));if(!order||!sign)return 0;
    if(unpack){if(!so_binary(v))return so_err("TypeError","struct.unpack requires bytes");if(v->num!=(long long)size)return so_err("StructError","unpack requires exact buffer size");SORef item=so_from_bytes(v,order,sign);SOValue *ival=so_get(item);if(!ival||ival->kind==PY3_SOBJ_ERROR)return item;SORef r=so_new(PY3_SOBJ_TUPLE);SOValue *out=so_get(r);return out&&so_add(out,0,item)?r:0;}
    if(!so_integer(v))return so_err("StructError","required argument is not an integer");
    SOValue *len=so_get(so_num(PY3_SOBJ_INT,size));if(!len)return 0;SORef r=so_to_bytes(v,len,order,sign);SOValue *out=so_get(r);if(out&&out->kind==PY3_SOBJ_ERROR)return so_err("StructError","integer out of range");return r;
}
static inline SORef so_common_hex(SOValue *v,int decode){
    static const char hex[]="0123456789abcdef";size_t n;
    if(decode){if(so_binary(v))n=(size_t)v->num;else if(so_text_value(v)){n=so_text_size(v);for(size_t i=0;i<n;i++)if((unsigned char)v->text[i]>127)return so_err("ValueError","string argument should contain only ASCII characters");}else return so_err("TypeError","unhexlify requires bytes or ASCII text");if(n%2)return so_err("BinasciiError","Odd-length string");}
    else{if(!so_binary(v))return so_err("TypeError","hexlify requires bytes");n=(size_t)v->num;if(n>SO_MAX_TEXT/2)return so_err("OverflowError","hex exceeds native bound");}
    size_t size=decode?n/2:n*2;unsigned char *b=malloc(size?size:1);if(!b)return 0;
    if(decode){for(size_t i=0;i<size;i++){int h=so_hex((unsigned char)v->text[i*2]),l=so_hex((unsigned char)v->text[i*2+1]);if(h<0||l<0){free(b);return so_err("BinasciiError","Non-hexadecimal digit found");}b[i]=(unsigned char)(h*16+l);}}
    else for(size_t i=0;i<n;i++){unsigned char c=v->text[i];b[i*2]=hex[c>>4];b[i*2+1]=hex[c&15];}
    SORef r=so_bytes_new(b,size);free(b);return r;
}
/* Literal-only replacement: no regex metacharacters or replacement escapes.
 * More complex regexes are rejected at compilation, not approximated. */
static inline SORef so_common_literal_sub(SOValue *p,SOValue *replacement,SOValue *input){
    if(!so_is_text(p)||!*p->text||!so_text_value(replacement)||!so_text_value(input)||strpbrk(p->text,".[]{}()*+?^$|\\")||memchr(replacement->text,'\\',so_text_size(replacement)))return so_err("ValueError","regex replacement outside literal domain");
    SOBuf b={0};size_t n=so_text_size(input),pn=strlen(p->text);for(size_t i=0;i<n;){if(pn<=n-i&&!memcmp(input->text+i,p->text,pn)){if(!so_buf(&b,replacement->text,so_text_size(replacement)))goto fail;i+=pn;}else{if(!so_bc(&b,input->text[i++]))goto fail;}}
    {SORef r=so_text_span(b.p?b.p:"",b.n);free(b.p);return r;}
fail:free(b.p);return so_err("OverflowError","substitution exceeds native bound");
}
#endif
