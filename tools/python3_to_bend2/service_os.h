/* Reviewed POSIX filesystem and descriptor subset. Not a Windows ACL or
 * process-supervision implementation. Raw descriptors require explicit close
 * or transfer to the existing managed FILE object, as in CPython. */
#ifndef PY3_SERVICE_OS_H
#define PY3_SERVICE_OS_H
#include <signal.h>
#include <dirent.h>
#include <sys/file.h>
#define SO_OS_FD_LIMIT 1024
static int so_os_fds[SO_OS_FD_LIMIT]; /* fd+1; zero = unused */
static inline int so_os_fd_number(SOValue *v){return v&&v->kind==PY3_SOBJ_INT&&v->num>=0&&v->num<INT_MAX?(int)v->num:-1;}
static inline int so_os_fd_slot(int fd){if(fd<0)return -1;for(int i=0;i<SO_OS_FD_LIMIT;i++)if(so_os_fds[i]==fd+1)return i;return -1;}
static inline int so_os_live_fd(int fd){if(fd<0)return 0;if(so_os_fd_slot(fd)>=0)return 1;for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOValue *v=so_values[i];if(v&&v->kind==PY3_SOBJ_FILE&&v->file&&fileno(v->file)==fd)return 1;}return 0;}
static inline SORef so_os_error(int e,const char *msg){return so_file_error(e,msg);}
/* Descriptor-relative directory removal. Never follow a final symlink or
 * a symlink encountered within the opened tree. Verify directory identity
 * before descending and again before removing its directory entry. */
static inline int so_os_rmtree_at(int parent,const char *name,unsigned depth,int ignore,int root){
    if(depth>128)return ignore?0:ELOOP;
    struct stat before,opened,after;
    if(fstatat(parent,name,&before,AT_SYMLINK_NOFOLLOW))return ignore?0:errno;
    if(!S_ISDIR(before.st_mode)){
        if(root)return ignore?0:(S_ISLNK(before.st_mode)?EINVAL:ENOTDIR);
        return unlinkat(parent,name,0)&&!ignore?errno:0;
    }
    int fd=openat(parent,name,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    if(fd<0)return ignore?0:errno;
    if(fstat(fd,&opened)||opened.st_dev!=before.st_dev||opened.st_ino!=before.st_ino){close(fd);return ignore?0:ESTALE;}
    DIR *d=fdopendir(fd);if(!d){int e=errno;close(fd);return ignore?0:e;}
    int e=0;
    for(;;){errno=0;struct dirent *ent=readdir(d);if(!ent){e=errno;break;}
        if(!strcmp(ent->d_name,".")||!strcmp(ent->d_name,".."))continue;
        e=so_os_rmtree_at(fd,ent->d_name,depth+1,ignore,0);if(e&&!ignore)break;
    }
    if(!e||ignore){
        if(fstatat(parent,name,&after,AT_SYMLINK_NOFOLLOW))e=errno;
        else if(after.st_dev!=opened.st_dev||after.st_ino!=opened.st_ino||!S_ISDIR(after.st_mode))e=ESTALE;
        else if(unlinkat(parent,name,AT_REMOVEDIR))e=errno;
        else e=0;
    }
    closedir(d);return ignore?0:e;
}
static inline SORef so_os_rmtree(SOValue *path,SOValue *ignore){
    if(!so_pathlike(path)||!ignore||ignore->kind!=PY3_SOBJ_BOOL)return so_err("TypeError","rmtree requires a path and boolean ignore_errors");
    char *p=strdup(path->text);if(!p)return 0;size_t n=strlen(p);
    while(n>1&&p[n-1]=='/')p[--n]=0;
    char *slash=strrchr(p,'/');const char *name=slash?slash+1:p;
    if(!*name||!strcmp(name,".")||!strcmp(name,"..")){free(p);return ignore->num?so_new(PY3_SOBJ_NONE):so_err("ValueError","rmtree root or dot target outside reviewed domain");}
    const char *dir=".";if(slash){*slash=0;dir=slash==p?"/":p;}
    int parent=open(dir,O_RDONLY|O_DIRECTORY|O_CLOEXEC);int e=parent<0?errno:so_os_rmtree_at(parent,name,0,ignore->num!=0,1);
    if(parent>=0)close(parent);free(p);return e&&!ignore->num?so_os_error(e,"rmtree failed"):so_new(PY3_SOBJ_NONE);
}
static inline SORef so_os_constant(const char *s){
#define OSC(name) if(!strcmp(s,#name))return so_num(PY3_SOBJ_INT,name)
    OSC(O_RDONLY);OSC(O_WRONLY);OSC(O_RDWR);OSC(O_CREAT);OSC(O_EXCL);OSC(O_TRUNC);OSC(O_APPEND);OSC(O_DIRECTORY);OSC(O_NOFOLLOW);OSC(O_CLOEXEC);
    OSC(EADDRNOTAVAIL);OSC(ENOENT);OSC(EEXIST);OSC(EACCES);OSC(EPERM);OSC(EBADF);OSC(ENOTDIR);OSC(EISDIR);OSC(EINVAL);OSC(EINTR);OSC(ESRCH);OSC(EAGAIN);
    OSC(SIGINT);OSC(SIGTERM);
#undef OSC
    return so_err("AttributeError","unsupported OS constant");
}
static inline SORef so_os_open(SOValue *path,SOValue *flags,SOValue *mode){
    if(!so_pathlike(path)||!flags||flags->kind!=PY3_SOBJ_INT||!mode||mode->kind!=PY3_SOBJ_INT)return so_err("TypeError","open requires path, integer flags and mode");
    int allowed=O_ACCMODE|O_CREAT|O_EXCL|O_TRUNC|O_APPEND|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC;
    if(flags->num<0||flags->num>INT_MAX||(flags->num&~allowed)||((flags->num&O_ACCMODE)==O_ACCMODE)||mode->num<0||mode->num>07777)return so_err("ValueError","open flags or mode outside reviewed domain");
    int slot=-1;for(int i=0;i<SO_OS_FD_LIMIT;i++)if(!so_os_fds[i]){slot=i;break;}
    if(slot<0)return so_err("OSError","native descriptor limit reached");
    int fd=open(path->text,(int)flags->num|O_CLOEXEC|O_NONBLOCK,(mode_t)mode->num);if(fd<0)return so_os_error(errno,"open failed");
    struct stat st;if(fstat(fd,&st)){int e=errno;close(fd);return so_os_error(e,"fstat failed");}
    if(!S_ISREG(st.st_mode)&&!S_ISDIR(st.st_mode)){close(fd);return so_err("OSError","only regular files and directories are supported");}
    SORef r=so_num(PY3_SOBJ_INT,fd);if(!r){close(fd);return 0;}so_os_fds[slot]=fd+1;return r;
}
static inline SORef so_os_mkstemp(SOValue *dir,SOValue *prefix,SOValue *suffix){
    int slot=-1;for(int i=0;i<SO_OS_FD_LIMIT;i++)if(!so_os_fds[i]){slot=i;break;}if(slot<0)return so_err("OSError","native descriptor limit reached");
    int fd=-1;char *name=NULL;SORef err=so_tempfile_create(dir,prefix,suffix,&fd,&name);if(fd<0)return err;
    SORef number=so_num(PY3_SOBJ_INT,fd),path=so_text(PY3_SOBJ_STR,name),r=so_new(PY3_SOBJ_TUPLE);SOValue *out=so_get(r);
    if(!number||!path||!out||!so_add(out,0,number)||!so_add(out,0,path)){close(fd);unlink(name);free(name);return 0;}
    so_os_fds[slot]=fd+1;free(name);return r;
}
/* POSIX tempfile.gettempdir: same ordered candidate policy as Python.
 * Test a real exclusive temporary file, not merely access(W_OK).
 * The object-store lock serializes first selection; cache only a success. */
static inline SORef so_tempfile_gettempdir(void){
    static char *cached=NULL;
    if(cached)return so_text(PY3_SOBJ_STR,cached);
    char *cwd=getcwd(NULL,0);
    const char *candidates[]={getenv("TMPDIR"),getenv("TEMP"),getenv("TMP"),"/tmp","/var/tmp","/usr/tmp",cwd};
    for(size_t i=0;i<sizeof(candidates)/sizeof(*candidates);i++){
        const char *candidate=candidates[i];if(!candidate||!*candidate)continue;
        char *absolute=NULL;if(candidate[0]=='/')absolute=strdup(candidate);
        else if(cwd&&asprintf(&absolute,"%s/%s",cwd,candidate)<0)absolute=NULL;
        if(!absolute)continue;
        char *normalized=NULL;size_t length=0;
        if(!py3_path(absolute,strlen(absolute),1,&normalized,&length)){free(absolute);continue;}free(absolute);
        char *probe=NULL;if(asprintf(&probe,"%s/.py3-temp-XXXXXX",normalized)<0){free(normalized);continue;}
        extern int mkostemp(char *,int);
        int fd=mkostemp(probe,O_CLOEXEC);
        if(fd<0){free(probe);free(normalized);continue;}
        const char data[]="blat";ssize_t wrote;do{wrote=write(fd,data,sizeof(data)-1);}while(wrote<0&&errno==EINTR);
        int closed=close(fd),removed=unlink(probe);free(probe);
        if(wrote==(ssize_t)(sizeof(data)-1)&&!closed&&!removed){cached=normalized;free(cwd);return so_text(PY3_SOBJ_STR,cached);}
        free(normalized);
    }
    free(cwd);return so_err("FileNotFoundError","no usable temporary directory found");
}
/* Owned regular-file descriptors only. A blocking flock must yield the Bend
 * scheduler; native acquisition is attempted nonblocking on every poll. */
static inline SORef so_file_flock(SOValue *v,int acquire,int *pending){
    int fd=so_os_fd_number(v);*pending=0;
    if(so_os_fd_slot(fd)<0)return so_os_error(EBADF,"descriptor not owned by native os.open");
    struct stat st;if(fstat(fd,&st))return so_os_error(errno,"flock fstat failed");
    if(!S_ISREG(st.st_mode))return so_err("ValueError","flock requires regular file");
    int rc;do{rc=flock(fd,acquire?(LOCK_EX|LOCK_NB):LOCK_UN);}while(rc<0&&errno==EINTR);
    if(!rc)return so_new(PY3_SOBJ_NONE);
    if(acquire&&(errno==EWOULDBLOCK||errno==EAGAIN)){*pending=1;return 0;}
    return so_os_error(errno,"flock failed");
}
static inline SORef so_os_fdopen(SOValue *v,SOValue *mode,SOValue *encoding){
    int fd=so_os_fd_number(v),slot=so_os_fd_slot(fd);if(slot<0)return so_os_error(EBADF,"descriptor not owned by native os.open");
    if(!so_is_text(mode))return so_err("TypeError","fdopen mode must be text");
    const char *m=mode->text;int binary=!strcmp(m,"rb")||!strcmp(m,"wb")||!strcmp(m,"ab"),ascii=0;
    if(!binary&&strcmp(m,"r")&&strcmp(m,"w")&&strcmp(m,"a"))return so_err("ValueError","fdopen mode outside reviewed domain");
    if(encoding->kind!=PY3_SOBJ_NONE){if(binary||!so_is_text(encoding)||(strcmp(encoding->text,"utf-8")&&strcmp(encoding->text,"ascii")))return so_err("ValueError","fdopen encoding outside reviewed domain");ascii=!strcmp(encoding->text,"ascii");}
    struct stat st;if(fstat(fd,&st))return so_os_error(errno,"fdopen fstat failed");if(!S_ISREG(st.st_mode))return so_os_error(EISDIR,"fdopen requires regular file");
    FILE *f=fdopen(fd,m);if(!f)return so_os_error(errno,"fdopen failed");so_os_fds[slot]=0;
    char name[32];snprintf(name,sizeof name,"%d",fd);SORef r=so_file_handle(f,name,binary);SOValue *out=so_get(r);if(out){out->file_ascii=ascii;out->file_descriptor_name=1;}return r;
}
static inline SORef so_os_descriptor(const char *cmd,SOValue *v,SOValue *mode){
    int fd=so_os_fd_number(v),slot=so_os_fd_slot(fd);if(!strcmp(cmd,"os_close")){
        if(slot<0)return so_os_error(EBADF,"descriptor not owned by native os.open");so_os_fds[slot]=0;if(close(fd))return so_os_error(errno,"close failed");return so_new(PY3_SOBJ_NONE);}
    if(!so_os_live_fd(fd))return so_os_error(EBADF,"descriptor not owned by native runtime");
    int rc;if(!strcmp(cmd,"os_fchmod")){if(!mode||mode->kind!=PY3_SOBJ_INT||mode->num<0||mode->num>07777)return so_err("ValueError","invalid fchmod mode");rc=fchmod(fd,(mode_t)mode->num);}else rc=fsync(fd);
    return rc?so_os_error(errno,"descriptor operation failed"):so_new(PY3_SOBJ_NONE);
}
static inline SORef so_os_stat(const char *cmd,SOValue *path){
    if(!so_pathlike(path))return so_err("TypeError","expected path-like text");struct stat st;int nofollow=!strcmp(cmd,"os_lstat")||!strcmp(cmd,"os_lexists")||!strcmp(cmd,"os_is_symlink");
    int rc=nofollow?lstat(path->text,&st):stat(path->text,&st);
    int pred=!strcmp(cmd,"os_exists")||!strcmp(cmd,"os_lexists")||!strcmp(cmd,"os_is_symlink")||!strcmp(cmd,"os_is_dir");
    if(rc){int e=errno;if(pred&&(e==ENOENT||e==ENOTDIR||e==ELOOP))return so_num(PY3_SOBJ_BOOL,0);return so_os_error(e,"stat failed");}
    if(pred)return so_num(PY3_SOBJ_BOOL,!strcmp(cmd,"os_is_symlink")?S_ISLNK(st.st_mode):!strcmp(cmd,"os_is_dir")?S_ISDIR(st.st_mode):1);
    if(!strcmp(cmd,"os_getsize"))return so_num(PY3_SOBJ_INT,(long long)st.st_size);
    SORef r=so_new(PY3_SOBJ_STAT);SOValue *v=so_get(r);if(!v)return 0;
#define SO_STAT_FIELD(k,val) do{SORef a=so_num(PY3_SOBJ_INT,(long long)(val));if(!a||!so_put_name(v,k,a))return 0;}while(0)
    SO_STAT_FIELD("st_mode",st.st_mode);SO_STAT_FIELD("st_size",st.st_size);SO_STAT_FIELD("st_uid",st.st_uid);SO_STAT_FIELD("st_gid",st.st_gid);
#undef SO_STAT_FIELD
    return r;
}
static inline SORef so_os_mode_test(const char *cmd,SOValue *v){if(!v||v->kind!=PY3_SOBJ_INT||v->num<0||v->num>UINT_MAX)return so_err("TypeError","expected stat mode");mode_t m=(mode_t)v->num;return so_num(PY3_SOBJ_BOOL,!strcmp(cmd,"stat_S_ISDIR")?S_ISDIR(m):!strcmp(cmd,"stat_S_ISREG")?S_ISREG(m):S_ISLNK(m));}
static inline SORef so_os_pid_exists(SOValue *v){
    /* Liveness only, never proof of process identity. No signal is delivered. */
    if(!v||v->kind!=PY3_SOBJ_INT||v->num>INT_MAX)return so_err("TypeError","expected PID integer");if(v->num<0)return so_num(PY3_SOBJ_BOOL,0);
    if(v->num==0)return so_err("ValueError","PID zero outside reviewed process domain");
    if(kill((pid_t)v->num,0)==0||errno==EPERM)return so_num(PY3_SOBJ_BOOL,1);if(errno==ESRCH)return so_num(PY3_SOBJ_BOOL,0);return so_os_error(errno,"PID liveness check failed");
}
/* Read-only process identity for the Linux native target. A PID alone is not
 * an identity. Store the kernel start tick at construction and compare it on
 * every liveness query. Do not send signals or expose foreign PID control. */
#if defined(__linux__)
static inline int so_os_process_stat_fields(int pid,unsigned long long *ticks,char *state,int *ppid){
    char path[64],buf[8192];snprintf(path,sizeof path,"/proc/%d/stat",pid);
    FILE *f=fopen(path,"r");if(!f)return errno;
    size_t n=fread(buf,1,sizeof(buf)-1,f);int e=ferror(f)?(errno?errno:EIO):0;
    if(n==sizeof(buf)-1&&!feof(f))e=EOVERFLOW;
    fclose(f);if(e)return e;buf[n]=0;
    /* comm can include spaces, closing parentheses, or newlines; locate the
     * final closing parenthesis, not the first whitespace-separated token. */
    char *p=strrchr(buf,')');if(!p||p[1]!=' '||!p[2]||p[3]!=' ')return EIO;
    if(state)*state=p[2];
    p+=4; /* field 4: ppid */
    for(int field=4;field<=22;field++){
        while(*p==' ')p++;
        char *end=p;while(*end&&*end!=' '&&*end!='\n')end++;
        if(end==p)return EIO;
        if(field==4&&ppid){
            errno=0;char *parsed=NULL;long value=strtol(p,&parsed,10);
            if(errno||parsed!=end||value<0||value>INT_MAX)return EIO;*ppid=(int)value;
        }
        if(field==22){
            if(!isdigit((unsigned char)*p))return EIO;
            errno=0;char *parsed=NULL;unsigned long long value=strtoull(p,&parsed,10);
            if(errno||parsed!=end||value>SIZE_MAX)return EIO;
            *ticks=value;return 0;
        }
        p=end;
    }
    return EIO;
}
static inline int so_os_process_start_ticks(int pid,unsigned long long *ticks){return so_os_process_stat_fields(pid,ticks,NULL,NULL);}
static inline int so_os_process_boot_time(double *boot){
    FILE *f=fopen("/proc/stat","r");if(!f)return errno;
    char *line=NULL;size_t cap=0;int e=EIO;
    while(getline(&line,&cap,f)>=0){
        if(strncmp(line,"btime ",6))continue;
        errno=0;char *end=NULL;unsigned long long sec=strtoull(line+6,&end,10);
        if(!errno&&end!=line+6&&(*end=='\n'||!*end)&&sec>0){*boot=(double)sec;e=0;}
        break;
    }
    free(line);fclose(f);return e;
}
#endif
static inline SORef so_os_process_error(int e){
    if(e==ENOENT||e==ESRCH)return so_err("NoSuchProcess","process does not exist");
    /* An unreadable or malformed process observation is never evidence of
     * absence or identity; fail closed in the caller's AccessDenied handler. */
    return so_err("AccessDenied","process identity unavailable");
}
static inline SORef so_os_process_identity(SOValue *pid){
    if(!pid||pid->kind!=PY3_SOBJ_INT)return so_err("TypeError","expected PID integer");
    if(pid->num<=0||pid->num>INT_MAX)return so_err("ValueError","PID outside reviewed positive domain");
#if defined(__linux__)
    unsigned long long ticks,again;double boot;
    int e=so_os_process_start_ticks((int)pid->num,&ticks);if(e)return so_os_process_error(e);
    e=so_os_process_boot_time(&boot);if(e)return so_os_process_error(e);
    long hz=sysconf(_SC_CLK_TCK);if(hz<=0)return so_os_process_error(EIO);
    e=so_os_process_start_ticks((int)pid->num,&again);if(e)return so_os_process_error(e);
    if(ticks!=again)return so_os_process_error(ESRCH);
    SORef r=so_new(PY3_SOBJ_PROCESS_IDENTITY);SOValue *v=so_get(r);
    if(v){v->num=pid->num;v->version=(size_t)ticks;v->real=boot+(double)ticks/(double)hz;}return r;
#else
    return so_os_process_error(ENOSYS);
#endif
}
static inline SORef so_os_process_observe(const char *cmd,SOValue *v){
    if(!v||v->kind!=PY3_SOBJ_PROCESS_IDENTITY)return so_err("AttributeError","not a process identity");
    if(!strcmp(cmd,"os_process_create_time"))return so_real_new(PY3_SOBJ_FLOAT,v->real,0);
#if defined(__linux__)
    unsigned long long ticks;char state=0;int parent=0;int e=so_os_process_stat_fields((int)v->num,&ticks,&state,&parent);
    int running=!strcmp(cmd,"os_process_is_running");
    if(e==ENOENT||e==ESRCH)return running?so_num(PY3_SOBJ_BOOL,0):so_os_process_error(e);
    if(e)return so_os_process_error(e);
    if(ticks!=v->version)return running?so_num(PY3_SOBJ_BOOL,0):so_os_process_error(ESRCH);
    /* A zombie retains its identity until reaped. */
    if(running)return so_num(PY3_SOBJ_BOOL,1);
    if(!strcmp(cmd,"os_process_ppid"))return so_num(PY3_SOBJ_INT,parent);
    if(!strcmp(cmd,"os_process_status")){
        const char *text="?";switch(state){case 'R':text="running";break;case 'S':text="sleeping";break;case 'D':text="disk-sleep";break;case 'T':text="stopped";break;case 't':text="tracing-stop";break;case 'Z':text="zombie";break;case 'X':case 'x':text="dead";break;case 'K':text="wake-kill";break;case 'W':text="waking";break;case 'I':text="idle";break;case 'P':text="parked";break;}
        return so_text(PY3_SOBJ_STR,text);
    }
    if(!strcmp(cmd,"os_process_cmdline")){
        char path[64];snprintf(path,sizeof path,"/proc/%d/cmdline",(int)v->num);
        FILE *f=fopen(path,"rb");if(!f)return so_os_process_error(errno);
        SOBuf buf={0};char chunk[4096];size_t got;int err=0;
        while((got=fread(chunk,1,sizeof chunk,f))!=0){if(got>SO_MAX_TEXT-buf.n||!so_buf(&buf,chunk,got)){err=EOVERFLOW;break;}}
        if(!err&&ferror(f))err=errno?errno:EIO;fclose(f);
        if(!err){err=so_os_process_stat_fields((int)v->num,&ticks,&state,NULL);if(!err&&ticks!=v->version)err=ESRCH;}
        if(err){free(buf.p);return so_os_process_error(err);}
        if(!buf.n&&state=='Z'){free(buf.p);return so_err("ZombieProcess","process is a zombie");}
        SORef r=so_new(PY3_SOBJ_LIST);SOValue *out=so_get(r);if(!out){free(buf.p);return 0;}
        if(buf.n){
            /* Native service identity accepts kernel NUL-separated argv only.
             * Noncanonical setproctitle data is not proof of identity. */
            if(buf.p[buf.n-1]!=0){free(buf.p);return so_os_process_error(EIO);}
            for(size_t start=0;start<buf.n;){size_t k=strlen(buf.p+start);SORef arg=so_utf8_decode(buf.p+start,k,0);SOValue *value=so_get(arg);
                if(!value||!so_text_value(value)||!so_add(out,0,arg)){free(buf.p);return so_os_process_error(EIO);}start+=k+1;}
        }
        free(buf.p);return r;
    }
    return so_err("AttributeError","unsupported process observation");
#else
    return so_os_process_error(ENOSYS);
#endif
}
#endif
