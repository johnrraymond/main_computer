/* Stable native ordering of already evaluated key handles. No callback is
 * invoked by C. Exact Decimal ordering does not use binary floating point. */
#ifndef PY3_SERVICE_SORT_H
#define PY3_SERVICE_SORT_H
static inline int so_order_coeff(SOValue *v,char small[32],const char **p,long long *e){
    *e=0;
    if(v->kind==PY3_SOBJ_DECIMAL){if(v->count!=2)return 0;SOValue *ex=so_get(v->items[1].v);v=so_get(v->items[0].v);if(!v||!ex||!so_is_number(ex))return 0;*e=ex->num;}
    if(!so_integer(v))return 0;
    if(v->kind==PY3_SOBJ_BIGINT)*p=v->text;else{snprintf(small,32,"%lld",v->num);*p=small;}
    return 1;
}
static inline int so_order_exact(SOValue *a,SOValue *b,int *out){
    char smalla[32],smallb[32];const char *x,*y;long long ex,ey;
    if(!so_order_coeff(a,smalla,&x,&ex)||!so_order_coeff(b,smallb,&y,&ey))return 0;
    int sx=*x=='-'?-1:1,sy=*y=='-'?-1:1;if(sx<0)x++;if(sy<0)y++;
    if(!strcmp(x,"0"))sx=0;if(!strcmp(y,"0"))sy=0;
    if(sx!=sy){*out=sx<sy?-1:1;return 1;}if(!sx){*out=0;return 1;}
    size_t nx=strlen(x),ny=strlen(y);long long px=(long long)nx+ex,py=(long long)ny+ey;
    int cmp=px<py?-1:px>py?1:0;
    if(!cmp){size_t n=nx>ny?nx:ny;for(size_t i=0;i<n;i++){char cx=i<nx?x[i]:'0',cy=i<ny?y[i]:'0';if(cx!=cy){cmp=cx<cy?-1:1;break;}}}
    *out=cmp*sx;return 1;
}
static inline int so_order_path(const char *a,const char *b){
    /* PurePosixPath orders component tuples, including the root component. */
    size_t ax=a[0]=='/'?(a[1]=='/'&&a[2]!='/'?2:1):0,bx=b[0]=='/'?(b[1]=='/'&&b[2]!='/'?2:1):0;
    if(ax&&bx&&ax!=bx)return ax<bx?-1:1;
    if(!ax&&!strcmp(a,"."))a+=1;if(!bx&&!strcmp(b,"."))b+=1;
    if(ax&&!bx)return !*b?1:(unsigned char)'/'<(unsigned char)*b?-1:1;
    if(bx&&!ax)return !*a?-1:(unsigned char)*a<(unsigned char)'/'?-1:1;
    a+=ax;b+=bx;
    while(*a&&*b){size_t na=strcspn(a,"/"),nb=strcspn(b,"/"),n=na<nb?na:nb;int c=memcmp(a,b,n);if(c)return c<0?-1:1;if(na!=nb)return na<nb?-1:1;a+=na;b+=nb;if(*a)a++;if(*b)b++;}
    return *a?1:*b?-1:0;
}
static inline int so_order_key(SORef ar,SORef br,unsigned depth,int *out){
    if(depth>64)return 0;SOValue *a=so_get(ar),*b=so_get(br);if(!a||!b)return 0;
    if(so_order_exact(a,b,out))return 1;
    if(a->kind==PY3_SOBJ_FLOAT||b->kind==PY3_SOBJ_FLOAT){
        double x,y,i,j;if(!so_real_parts(a,&x,&i)||!so_real_parts(b,&y,&j)||i||j||a->kind==PY3_SOBJ_COMPLEX||b->kind==PY3_SOBJ_COMPLEX)return 0;
        if((so_integer(a)&&!so_real_equal_integer(x,a))||(so_integer(b)&&!so_real_equal_integer(y,b)))return 0;
        *out=x<y?-1:x>y?1:0;return 1;
    }
    if(a->kind==PY3_SOBJ_STR&&b->kind==PY3_SOBJ_STR){int c=strcmp(a->text,b->text);*out=c<0?-1:c>0?1:0;return 1;}
    if(a->kind==PY3_SOBJ_PATH&&b->kind==PY3_SOBJ_PATH){*out=so_order_path(a->text,b->text);return 1;}
    if(a->kind==PY3_SOBJ_BYTES&&b->kind==PY3_SOBJ_BYTES){size_t n=(size_t)(a->num<b->num?a->num:b->num);int c=memcmp(a->text,b->text,n);*out=c<0?-1:c>0?1:a->num<b->num?-1:a->num>b->num?1:0;return 1;}
    if(a->kind==b->kind&&(a->kind==PY3_SOBJ_TUPLE||a->kind==PY3_SOBJ_LIST)){
        size_t n=a->count<b->count?a->count:b->count;
        for(size_t i=0;i<n;i++){SORef x=a->items[i].v,y=b->items[i].v;if(x==y||so_eq(x,y))continue;int c;if(!so_order_key(x,y,depth+1,&c))return 0;if(c){*out=c;return 1;}}
        *out=a->count<b->count?-1:a->count>b->count?1:0;return 1;
    }
    /* None and complex are not orderable, even against themselves. */
    return 0;
}
static inline SORef so_sort_order(SOValue *values,SOValue *keys,int reverse){
    if(!values||!keys||values->kind!=PY3_SOBJ_LIST||keys->kind!=PY3_SOBJ_LIST||values->count!=keys->count)return so_err("TypeError","invalid native sort rows");
    size_t n=values->count,*order=malloc((n?n:1)*sizeof *order),*work=malloc((n?n:1)*sizeof *work);if(!order||!work){free(order);free(work);return so_err("MemoryError","sort workspace exhausted");}
    for(size_t i=0;i<n;i++)order[i]=i;
    for(size_t width=1;width<n;width*=2){for(size_t lo=0;lo<n;lo+=2*width){size_t mid=lo+width<n?lo+width:n,hi=mid+width<n?mid+width:n,i=lo,j=mid,k=lo;
        while(i<mid&&j<hi){int cmp;if(!so_order_key(keys->items[order[i]].v,keys->items[order[j]].v,0,&cmp)){free(order);free(work);return so_err("TypeError","sort keys outside native ordering domain");}
            /* Equal keys always keep original order, including reverse. */
            work[k++]=((reverse?cmp>=0:cmp<=0)?order[i++]:order[j++]);}
        while(i<mid)work[k++]=order[i++];while(j<hi)work[k++]=order[j++];}size_t *swap=order;order=work;work=swap;}
    SORef r=so_new(PY3_SOBJ_LIST);SOValue *v=so_get(r);for(size_t i=0;v&&i<n;i++)if(!so_add(v,0,values->items[order[i]].v)){r=0;break;}
    free(order);free(work);return r;
}
static inline void so_sort_swap(SOValue *a,SOValue *b){
    SOPair *p=a->items;a->items=b->items;b->items=p;size_t count=a->count,cap=a->cap;a->count=b->count;a->cap=b->cap;b->count=count;b->cap=cap;a->version++;b->version++;
}
#endif
