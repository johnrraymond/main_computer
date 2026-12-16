/* Reviewed POSIX filesystem and descriptor subset. Not a Windows ACL or
 * process-supervision implementation. Raw descriptors require explicit close
 * or transfer to the existing managed FILE object, as in CPython. */
#ifndef PY3_SERVICE_OS_H
#define PY3_SERVICE_OS_H
#include <signal.h>
#define SO_OS_FD_LIMIT 1024
static int so_os_fds[SO_OS_FD_LIMIT]; /* fd+1; zero = unused */
static inline int so_os_fd_number(SOValue *v){return v&&v->kind==PY3_SOBJ_INT&&v->num>=0&&v->num<INT_MAX?(int)v->num:-1;}
static inline int so_os_fd_slot(int fd){if(fd<0)return -1;for(int i=0;i<SO_OS_FD_LIMIT;i++)if(so_os_fds[i]==fd+1)return i;return -1;}
static inline int so_os_live_fd(int fd){if(fd<0)return 0;if(so_os_fd_slot(fd)>=0)return 1;for(size_t i=0;i<SO_MAX_OBJECTS;i++){SOValue *v=so_values[i];if(v&&v->kind==PY3_SOBJ_FILE&&v->file&&fileno(v->file)==fd)return 1;}return 0;}
static inline SORef so_os_error(int e,const char *msg){return so_file_error(e,msg);}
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
#endif
