/* Native UTC datetime subset used by Stable Hub. Integer microseconds, no
 * floating point epoch arithmetic. Unsupported local-zone rules fail closed. */
#ifndef PY3_SERVICE_DATETIME_H
#define PY3_SERVICE_DATETIME_H
#include <time.h>
#define SO_DT_NAIVE 2000
#define SO_DT_MIN (-62135596800000000LL)
#define SO_DT_MAX 253402300799999999LL
static inline SORef so_dt_new(long long utc,int offset){
    long long local; if(__builtin_add_overflow(utc,offset==SO_DT_NAIVE?0:(long long)offset*60000000LL,&local))return so_err("OverflowError","date value out of range");
    if(local<SO_DT_MIN||local>SO_DT_MAX)return so_err("OverflowError","date value out of range");
    SORef r=so_num(PY3_SOBJ_DATETIME,utc);if(r)so_get(r)->cursor=(size_t)(offset+2000);return r;
}
static inline int so_dt_offset(SOValue *v){return (int)v->cursor-2000;}
static inline int so_dt_digits(const char **p,int n,int *out){int v=0;for(int i=0;i<n;i++){if(**p<'0'||**p>'9')return 0;v=v*10+*(*p)++-'0';}*out=v;return 1;}
static inline SORef so_dt_parse(SOValue *x){
    if(!so_is_text(x))return so_err("TypeError","fromisoformat: argument must be str");
    const char *p=x->text;int year,month,day,h=0,m=0,s=0,us=0,offset=SO_DT_NAIVE,oh=0,om=0;
    if(!so_dt_digits(&p,4,&year)||*p++!='-'||!so_dt_digits(&p,2,&month)||*p++!='-'||!so_dt_digits(&p,2,&day))goto invalid;
    if(*p){if(*p!='T'&&*p!=' ')goto invalid;p++;
        if(!so_dt_digits(&p,2,&h)||*p++!=':'||!so_dt_digits(&p,2,&m))goto invalid;
        if(*p==':'){p++;if(!so_dt_digits(&p,2,&s))goto invalid;}
        if(*p=='.'){p++;int n=0;if(!isdigit((unsigned char)*p))goto invalid;while(isdigit((unsigned char)*p)){if(n<6)us=10*us+*p-'0';n++;p++;}while(n++<6)us*=10;}
        if(*p=='Z'){offset=0;p++;}else if(*p=='+'||*p=='-'){int sign=*p++=='-'?-1:1;
            if(!so_dt_digits(&p,2,&oh)||*p++!=':'||!so_dt_digits(&p,2,&om)||oh>23||om>59)goto invalid;offset=sign*(oh*60+om);}
    }
    if(*p||year<1||year>9999||month<1||month>12||day<1||day>31||h>23||m>59||s>59)goto invalid;
    struct tm t={.tm_year=year-1900,.tm_mon=month-1,.tm_mday=day,.tm_hour=h,.tm_min=m,.tm_sec=s},back;
    time_t epoch=timegm(&t);if(!gmtime_r(&epoch,&back)||back.tm_year!=year-1900||back.tm_mon!=month-1||back.tm_mday!=day||back.tm_hour!=h||back.tm_min!=m||back.tm_sec!=s)goto invalid;
    return so_dt_new((long long)epoch*1000000LL+us-(offset==SO_DT_NAIVE?0:(long long)offset*60000000LL),offset);
invalid:return so_err("ValueError","invalid or unsupported ISO datetime");
}
static inline SORef so_dt_iso_format(SOValue *v,int seconds_only){
    int offset=so_dt_offset(v);long long local=v->num+(offset==SO_DT_NAIVE?0:(long long)offset*60000000LL);
    long long sec=local/1000000,us=local%1000000;if(us<0){sec--;us+=1000000;}
    time_t t=(time_t)sec;struct tm tm;if(!gmtime_r(&t,&tm))return 0;
    char out[80];int n=snprintf(out,sizeof out,"%04d-%02d-%02dT%02d:%02d:%02d",tm.tm_year+1900,tm.tm_mon+1,tm.tm_mday,tm.tm_hour,tm.tm_min,tm.tm_sec);
    if(us&&!seconds_only)n+=snprintf(out+n,sizeof out-n,".%06lld",us);
    if(offset!=SO_DT_NAIVE){int a=abs(offset);snprintf(out+n,sizeof out-n,"%c%02d:%02d",offset<0?'-':'+',a/60,a%60);}return so_text(PY3_SOBJ_STR,out);
}
static inline SORef so_dt_iso(SOValue *v){return so_dt_iso_format(v,0);}
static inline SORef so_dt_dispatch(const char *cmd,SORef *args,size_t n,int *handled){
    SOValue *x=n?so_get(args[0]):NULL,*y=n>1?so_get(args[1]):NULL;*handled=1;
    #define DT(s) (!strcmp(cmd,s))
    if(DT("datetime_utc")&&!n)return so_num(PY3_SOBJ_TIMEZONE,0);
    if(DT("datetime_now")&&n==1&&x->kind==PY3_SOBJ_TIMEZONE){struct timespec t;if(clock_gettime(CLOCK_REALTIME,&t))return so_err("OSError","clock unavailable");return so_dt_new((long long)t.tv_sec*1000000LL+t.tv_nsec/1000,(int)x->num);}
    if(DT("datetime_parse")&&n==1)return so_dt_parse(x);
    if(DT("datetime_format_ymd")&&n==1&&x->kind!=PY3_SOBJ_DATETIME)return so_err("TypeError","date formatting requires datetime");
    if(DT("timedelta")&&n==7){long double us=0;const long long units[]={86400000000LL,1000000LL,1,1000,60000000LL,3600000000LL,604800000000LL};for(size_t i=0;i<n;i++){SOValue *a=so_get(args[i]);double r,im;if(!so_real_parts(a,&r,&im)||im!=0||!isfinite(r))return so_err("TypeError","unsupported duration");us+=(long double)r*units[i];}if(us<LLONG_MIN||us>LLONG_MAX)return so_err("OverflowError","duration outside native microsecond domain");return so_num(PY3_SOBJ_DURATION,(long long)nearbyintl(us));}
    if(x&&x->kind==PY3_SOBJ_DATETIME){int offset=so_dt_offset(x);
        if((DT("isoformat")||DT("isoformat_seconds"))&&n==1)return so_dt_iso_format(x,DT("isoformat_seconds"));
        if(DT("datetime_format_ymd")&&n==1){
            long long local=x->num+(offset==SO_DT_NAIVE?0:(long long)offset*60000000LL);
            time_t t=(time_t)(local/1000000-(local%1000000<0));struct tm tm;
            if(!gmtime_r(&t,&tm))return so_err("OverflowError","date value out of range");
            char out[16];snprintf(out,sizeof out,"%02d-%02d-%02d",(tm.tm_year+1900)%100,tm.tm_mon+1,tm.tm_mday);return so_text(PY3_SOBJ_STR,out);
        }
        if(DT("attr:tzinfo")&&n==1)return offset==SO_DT_NAIVE?so_new(PY3_SOBJ_NONE):so_num(PY3_SOBJ_TIMEZONE,offset);
        if(DT("utcoffset")&&n==1)return offset==SO_DT_NAIVE?so_new(PY3_SOBJ_NONE):so_num(PY3_SOBJ_DURATION,(long long)offset*60000000LL);
        if((DT("astimezone")||DT("datetime_replace_tz"))&&n==2&&y->kind==PY3_SOBJ_TIMEZONE){if(DT("astimezone")&&offset==SO_DT_NAIVE)return so_err("ValueError","local timezone conversion is not admitted");return so_dt_new(x->num+(DT("datetime_replace_tz")?(long long)((offset==SO_DT_NAIVE?0:offset)-y->num)*60000000LL:0),(int)y->num);}
        if(n==2&&y->kind==PY3_SOBJ_DURATION&&(DT("add")||DT("sub"))){long long t;int bad=DT("add")?__builtin_add_overflow(x->num,y->num,&t):__builtin_sub_overflow(x->num,y->num,&t);return bad?so_err("OverflowError","date value out of range"):so_dt_new(t,offset);}
        if(n==2&&y->kind==PY3_SOBJ_DATETIME){int mixed=(offset==SO_DT_NAIVE)!=(so_dt_offset(y)==SO_DT_NAIVE);if(DT("eq")||DT("ne"))return so_num(PY3_SOBJ_BOOL,(!mixed&&x->num==y->num)==DT("eq"));if(DT("sub")||DT("lt")||DT("le")||DT("gt")||DT("ge")||DT("max")||DT("min")){if(mixed)return so_err("TypeError","can't compare offset-naive and offset-aware datetimes");if(DT("max")||DT("min"))return (DT("max")?x->num>=y->num:x->num<=y->num)?args[0]:args[1];if(DT("sub"))return so_num(PY3_SOBJ_DURATION,x->num-y->num);return so_num(PY3_SOBJ_BOOL,DT("lt")?x->num<y->num:DT("le")?x->num<=y->num:DT("gt")?x->num>y->num:x->num>=y->num);}}
    }
    if(x&&x->kind==PY3_SOBJ_TIMEZONE&&n==2&&DT("utcoffset"))return so_num(PY3_SOBJ_DURATION,x->num*60000000LL);
    if(x&&x->kind==PY3_SOBJ_DURATION&&n==1&&DT("total_seconds"))return so_real_new(PY3_SOBJ_FLOAT,(double)x->num/1000000.0,0);
    *handled=0;return 0;
    #undef DT
}
#endif
