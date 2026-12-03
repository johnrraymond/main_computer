/* Finite Decimal storage and exact ASCII display. Arithmetic remains in DC
 * (Bend) and crosses this ABI only as exact coefficient/exponent handles. */
#ifndef PY3_SERVICE_DECIMAL_OBJECT_H
#define PY3_SERVICE_DECIMAL_OBJECT_H
static inline SORef so_decimal_new(SORef c,SORef e){
    SOValue *co=so_get(c),*ex=so_get(e);
    if(!co||(co->kind!=PY3_SOBJ_INT&&co->kind!=PY3_SOBJ_BIGINT)||!so_is_number(ex)||ex->num< -1000||ex->num>1000)return so_err("NativeDomainError","decimal coefficient or exponent outside service ABI");
    SORef r=so_new(PY3_SOBJ_DECIMAL);SOValue *v=so_get(r);
    return v&&so_add(v,0,c)&&so_add(v,0,e)?r:0;
}
static inline SORef so_decimal_input(SORef a){
    SOValue *v=so_get(a);if(!v)return 0;
    if(so_is_text(v)){
        const char *p=v->text;while(*p&&isspace((unsigned char)*p))p++;
        /* DC represents signed integers, not a separate negative zero. Refuse
         * that domain rather than silently changing a financial display. */
        if(*p=='-'){const char *q=p+1;int seen=0,nonzero=0,valid=1;for(;*q&&*q!='e'&&*q!='E'&&!isspace((unsigned char)*q);q++){
            if(*q>='0'&&*q<='9'){seen=1;nonzero|=*q!='0';}else if(*q!='.'&&*q!='_'){valid=0;break;}}
            if(valid&&seen&&!nonzero)return so_err("NativeDomainError","signed Decimal zero outside native ABI");}
    }else if(!so_integer(v)&&v->kind!=PY3_SOBJ_DECIMAL)return so_err("NativeDomainError","Decimal operand outside native ABI");
    return a;
}
static inline SORef so_decimal_text(SOValue *v,int fixed,int repr){
    if(!v||v->kind!=PY3_SOBJ_DECIMAL||v->count!=2)return 0;
    SOValue *co=so_get(v->items[0].v),*ex=so_get(v->items[1].v);if(!co||!ex)return 0;
    char small[32];const char *p=co->kind==PY3_SOBJ_BIGINT?co->text:small;
    if(co->kind!=PY3_SOBJ_BIGINT)snprintf(small,sizeof small,"%lld",co->num);
    int neg=*p=='-';if(neg)p++;
    long long n=(long long)strlen(p),e=ex->num,point=n+e,adjusted=point-1;
    char out[1300];size_t k=0;if(repr){memcpy(out,"Decimal('",9);k=9;}if(neg)out[k++]='-';
    if(!fixed&&(e>0||adjusted< -6)){
        out[k++]=*p;if(n>1){out[k++]='.';memcpy(out+k,p+1,(size_t)n-1);k+=(size_t)n-1;}
        int z=snprintf(out+k,sizeof out-k,"E%+lld",adjusted);if(z<0||(size_t)z>=sizeof out-k)return 0;k+=(size_t)z;
    }else if(point<=0){out[k++]='0';out[k++]='.';for(long long j=0;j< -point;j++)out[k++]='0';memcpy(out+k,p,(size_t)n);k+=(size_t)n;
    }else if(fixed&&e>0&&n==1&&*p=='0'){out[k++]='0';
    }else if(point>=n){memcpy(out+k,p,(size_t)n);k+=(size_t)n;for(long long j=n;j<point;j++)out[k++]='0';
    }else{memcpy(out+k,p,(size_t)point);k+=(size_t)point;out[k++]='.';memcpy(out+k,p+point,(size_t)(n-point));k+=(size_t)(n-point);}
    if(repr){out[k++]='\'';out[k++]=')';}out[k]=0;return so_text(PY3_SOBJ_STR,out);
}
#endif
