/* Bounded POSIX direct-argv subprocess.run. Uses the same ticket/poll pattern
 * as native HTTP: the worker owns only copied C data, never object-store refs.
 * No shell, interpreter fallback, Windows emulation, or foreign PID control. */
#ifndef PY3_SERVICE_PROCESS_H
#define PY3_SERVICE_PROCESS_H
#include <spawn.h>
#include <poll.h>
#include <sys/wait.h>
#define SO_PROC_JOBS 8
#define SO_PROC_OUTPUT (2u*1024u*1024u)
#define SO_PROC_ARGC 256u
#define SO_PROC_ARG_BYTES 131072u
#define SO_PROC_PIPE -1
#define SO_PROC_STDOUT -2
#define SO_PROC_DEVNULL -3
extern int pipe2(int [2],int);
extern char **environ;
typedef struct {
    char **argv;size_t argc;int tuple_args;pid_t pid;int fd[2],check,text,ascii,replace;
    double timeout,deadline;int timed,status,error,overflow,expired;unsigned long long token;
    SOBuf capture[2];atomic_int done;
} SOProcessJob;
static SOProcessJob *so_process_jobs[SO_PROC_JOBS];static unsigned long long so_process_sequence;
static inline double so_process_clock(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))return -1;return (double)t.tv_sec+(double)t.tv_nsec/1e9;}
static inline void so_process_close(int *fd){if(*fd>=0){close(*fd);*fd=-1;}}
static inline void so_process_free(SOProcessJob *j){if(!j)return;for(size_t i=0;i<j->argc;i++)free(j->argv[i]);free(j->argv);for(int i=0;i<2;i++){so_process_close(&j->fd[i]);free(j->capture[i].p);}free(j);}
static inline int so_process_pipe(int f[2]){
    f[0]=f[1]=-1;if(pipe2(f,O_CLOEXEC))return errno;
    /* Avoid file-action aliasing if the parent started with closed stdio. */
    for(int i=0;i<2;i++)if(f[i]<3){int n=fcntl(f[i],F_DUPFD_CLOEXEC,3);if(n<0){int e=errno;so_process_close(&f[0]);so_process_close(&f[1]);return e;}close(f[i]);f[i]=n;}
    int flags=fcntl(f[0],F_GETFL);if(flags<0||fcntl(f[0],F_SETFL,flags|O_NONBLOCK)<0){int e=errno;so_process_close(&f[0]);so_process_close(&f[1]);return e;}return 0;
}
/* Never signal a PID after the child has been reaped. Only the exact child
 * created by this job is eligible for timeout/failed-worker cleanup. */
static inline void so_process_abort_child(SOProcessJob *j){
    int st;pid_t p;do{p=waitpid(j->pid,&st,WNOHANG);}while(p<0&&errno==EINTR);
    if(p==0){(void)kill(j->pid,SIGKILL);do{p=waitpid(j->pid,&st,0);}while(p<0&&errno==EINTR);}
}
static void *so_process_worker(void *raw){
    SOProcessJob *j=raw;int reaped=0;
    for(;;){
        if(!reaped){pid_t p=waitpid(j->pid,&j->status,WNOHANG);if(p==j->pid)reaped=1;else if(p<0&&errno!=EINTR){j->error=errno;break;}}
        if(reaped&&j->fd[0]<0&&j->fd[1]<0)break;
        double now=so_process_clock();if(now<0){j->error=EIO;break;}
        if(j->timed&&now>=j->deadline){j->expired=1;break;}
        int delay=20;if(j->timed&&j->deadline-now<0.02)delay=(int)ceil((j->deadline-now)*1000);
        struct pollfd f[2]={{j->fd[0],POLLIN,0},{j->fd[1],POLLIN,0}};
        int rc=poll(f,2,delay);if(rc<0){if(errno==EINTR)continue;j->error=errno;break;}
        for(int i=0;i<2;i++)if(j->fd[i]>=0&&f[i].revents){
            if(f[i].revents&POLLNVAL){j->error=EBADF;break;}
            /* Limit each pass so a permanently writable pipe cannot starve
             * the other pipe or timeout checks. */
            for(int k=0;k<16;k++){char b[8192];ssize_t n=read(j->fd[i],b,sizeof b);
                if(n>0){if((size_t)n>SO_PROC_OUTPUT-j->capture[i].n){j->overflow=1;break;}if(!so_buf(&j->capture[i],b,(size_t)n)){j->error=ENOMEM;break;}continue;}
                if(!n){so_process_close(&j->fd[i]);break;}
                if(errno==EAGAIN||errno==EWOULDBLOCK)break;if(errno==EINTR)continue;j->error=errno;break;
            }
            if(j->error||j->overflow)break;
        }
        if(j->error||j->overflow)break;
    }
    if(!reaped)so_process_abort_child(j);
    so_process_close(&j->fd[0]);so_process_close(&j->fd[1]);atomic_store_explicit(&j->done,1,memory_order_release);return NULL;
}
static inline int so_process_bool(SOValue *v){return v&&v->kind==PY3_SOBJ_BOOL;}
static inline int so_process_stream(SOValue *v,int code){return v&&v->kind==PY3_SOBJ_INT&&v->num==code;}
/* argv,capture_output,stdout,stderr,stdin,text,encoding,errors,check,timeout,cwd,shell */
static inline SORef so_process_start(SORef *a){
    SOValue *argv=so_get(a[0]),*capture=so_get(a[1]),*out=so_get(a[2]),*err=so_get(a[3]),*in=so_get(a[4]),*text=so_get(a[5]),*enc=so_get(a[6]),*errors=so_get(a[7]),*check=so_get(a[8]),*timeout=so_get(a[9]),*cwd=so_get(a[10]),*shell=so_get(a[11]);
    if(!argv||(argv->kind!=PY3_SOBJ_LIST&&argv->kind!=PY3_SOBJ_TUPLE)||!argv->count||argv->count>SO_PROC_ARGC||!so_process_bool(capture)||!so_process_bool(text)||!so_process_bool(check)||!so_process_bool(shell)||shell->num)return so_err("ValueError","subprocess requires nonempty direct argv, no shell");
    if(capture->num?(out->kind!=PY3_SOBJ_NONE||err->kind!=PY3_SOBJ_NONE):(!so_process_stream(out,SO_PROC_PIPE)||!so_process_stream(err,SO_PROC_PIPE)))return so_err("ValueError","native run requires both output streams captured");
    if(in->kind!=PY3_SOBJ_NONE&&!so_process_stream(in,SO_PROC_DEVNULL))return so_err("ValueError","native run stdin supports inherited or DEVNULL only");
    if(cwd->kind!=PY3_SOBJ_NONE&&!so_pathlike(cwd))return so_err("TypeError","invalid subprocess cwd");
    if(enc->kind!=PY3_SOBJ_NONE&&(!so_is_text(enc)||(strcmp(enc->text,"utf-8")&&strcmp(enc->text,"ascii"))))return so_err("ValueError","unsupported subprocess encoding");
    if(errors->kind!=PY3_SOBJ_NONE&&(!so_is_text(errors)||(strcmp(errors->text,"strict")&&strcmp(errors->text,"replace"))))return so_err("ValueError","unsupported subprocess decode policy");
    double seconds=0,imag=0;if(timeout->kind!=PY3_SOBJ_NONE&&(!so_real_parts(timeout,&seconds,&imag)||imag||!isfinite(seconds)||seconds<0||seconds>86400))return so_err("ValueError","subprocess timeout outside native domain");
    /* Child must not inherit authority files or listening sockets. Refuse an
     * older libc without atomic spawn close-from rather than omit this step. */
    typedef int (*CloseFrom)(posix_spawn_file_actions_t*,int);typedef int (*Chdir)(posix_spawn_file_actions_t*,const char*);
    CloseFrom closefrom_=(CloseFrom)dlsym(RTLD_DEFAULT,"posix_spawn_file_actions_addclosefrom_np");
    Chdir chdir_=(Chdir)dlsym(RTLD_DEFAULT,"posix_spawn_file_actions_addchdir_np");
    if(!closefrom_||(cwd->kind!=PY3_SOBJ_NONE&&!chdir_))return so_err("RuntimeError","safe subprocess spawn unavailable on target libc");
    size_t slot=0;while(slot<SO_PROC_JOBS&&so_process_jobs[slot])slot++;if(slot==SO_PROC_JOBS)return so_err("RuntimeError","native subprocess job limit reached");
    SOProcessJob *j=calloc(1,sizeof(*j));if(!j)return 0;j->fd[0]=j->fd[1]=-1;j->argc=argv->count;j->tuple_args=argv->kind==PY3_SOBJ_TUPLE;atomic_init(&j->done,0);
    j->argv=calloc(j->argc+1,sizeof(char*));if(!j->argv){free(j);return 0;}
    size_t bytes=0;for(size_t i=0;i<j->argc;i++){SOValue *v=so_get(argv->items[i].v);if(!so_is_text(v)||strlen(v->text)>SO_PROC_ARG_BYTES-bytes){so_process_free(j);return so_err("TypeError","subprocess argv outside ASCII text domain");}bytes+=strlen(v->text);j->argv[i]=strdup(v->text);if(!j->argv[i]){so_process_free(j);return 0;}}
    if(!*j->argv[0]){so_process_free(j);return so_err("ValueError","empty subprocess executable");}
    j->text=text->num||enc->kind!=PY3_SOBJ_NONE||errors->kind!=PY3_SOBJ_NONE;j->ascii=enc->kind!=PY3_SOBJ_NONE&&!strcmp(enc->text,"ascii");j->replace=errors->kind!=PY3_SOBJ_NONE&&!strcmp(errors->text,"replace");j->check=check->num;j->timed=timeout->kind!=PY3_SOBJ_NONE;j->timeout=seconds;
    j->token=(++so_process_sequence)*SO_PROC_JOBS+slot;SORef ticket=so_num(PY3_SOBJ_INT,(long long)j->token);if(!ticket){so_process_free(j);return 0;}
    int p[2][2]={{-1,-1},{-1,-1}},rc=so_process_pipe(p[0]);if(!rc)rc=so_process_pipe(p[1]);
    posix_spawn_file_actions_t act;posix_spawnattr_t attr;int act_init=0,attr_init=0;
    if(!rc){rc=posix_spawn_file_actions_init(&act);act_init=!rc;}
    if(!rc){rc=posix_spawnattr_init(&attr);attr_init=!rc;}
    if(!rc&&cwd->kind!=PY3_SOBJ_NONE)rc=chdir_(&act,cwd->text);
    if(!rc&&in->kind!=PY3_SOBJ_NONE)rc=posix_spawn_file_actions_addopen(&act,STDIN_FILENO,"/dev/null",O_RDONLY,0);
    if(!rc)rc=posix_spawn_file_actions_adddup2(&act,p[0][1],STDOUT_FILENO);
    if(!rc)rc=posix_spawn_file_actions_adddup2(&act,p[1][1],STDERR_FILENO);
    if(!rc)rc=closefrom_(&act,3);
    if(!rc){sigset_t reset;sigemptyset(&reset);sigaddset(&reset,SIGPIPE);sigaddset(&reset,SIGXFSZ);rc=posix_spawnattr_setsigdefault(&attr,&reset);if(!rc)rc=posix_spawnattr_setflags(&attr,POSIX_SPAWN_SETSIGDEF);}
    if(!rc)rc=posix_spawnp(&j->pid,j->argv[0],&act,&attr,j->argv,environ);
    if(act_init)posix_spawn_file_actions_destroy(&act);if(attr_init)posix_spawnattr_destroy(&attr);
    for(int i=0;i<2;i++){so_process_close(&p[i][1]);j->fd[i]=p[i][0];}
    if(rc){so_process_free(j);return so_file_error(rc,"native subprocess spawn failed");}
    j->deadline=so_process_clock()+seconds;
    pthread_t thread;pthread_attr_t ta;rc=pthread_attr_init(&ta);if(!rc){rc=pthread_attr_setdetachstate(&ta,PTHREAD_CREATE_DETACHED);if(!rc)rc=pthread_create(&thread,&ta,so_process_worker,j);pthread_attr_destroy(&ta);}
    if(rc){so_process_abort_child(j);so_process_free(j);return so_file_error(rc,"native subprocess worker unavailable");}
    so_process_jobs[slot]=j;return ticket;
}
static inline SORef so_process_output(SOBuf *b,SOProcessJob *j,int binary){
    if(binary)return so_bytes_new(b->p?b->p:"",b->n);
    SOBuf text={0};SORef r=0;for(size_t i=0;i<b->n;i++){unsigned char ch=b->p[i];if(ch=='\r'){if(i+1<b->n&&b->p[i+1]=='\n')i++;if(!so_bc(&text,'\n'))goto done;}
        else if(j->ascii&&ch>127){if(!j->replace){r=so_err("UnicodeDecodeError","non-ASCII subprocess output");goto done;}if(!so_buf(&text,"\xef\xbf\xbd",3))goto done;}
        else if(!so_bc(&text,(char)ch))goto done;}
    r=so_utf8_decode(text.p?text.p:"",text.n,j->replace);
 done:free(text.p);return r;
}
static inline SORef so_process_result(SOProcessJob *j){
    if(j->overflow)return so_err("SubprocessError","native subprocess capture limit exceeded");if(j->error)return so_file_error(j->error,"native subprocess wait failed");
    SORef args=so_new(j->tuple_args?PY3_SOBJ_TUPLE:PY3_SOBJ_LIST);SOValue *list=so_get(args);if(!list)return 0;for(size_t i=0;i<j->argc;i++){SORef v=so_text(PY3_SOBJ_STR,j->argv[i]);if(!v||!so_add(list,0,v))return 0;}
    SORef out=so_process_output(&j->capture[0],j,j->expired||!j->text),err=so_process_output(&j->capture[1],j,j->expired||!j->text);if(!out||!err)return 0;if(so_get(out)->kind==PY3_SOBJ_ERROR)return out;if(so_get(err)->kind==PY3_SOBJ_ERROR)return err;
    int code=WIFEXITED(j->status)?WEXITSTATUS(j->status):WIFSIGNALED(j->status)?-WTERMSIG(j->status):0;
    SORef r=j->expired?so_err("TimeoutExpired","native subprocess timed out"):j->check&&code?so_err("CalledProcessError","native subprocess exited nonzero"):so_url_obj("native.subprocess.CompletedProcess");SOValue *v=so_get(r);if(!v)return 0;
    if(!so_put_name(v,"stdout",out)||!so_put_name(v,"stderr",err))return 0;
    if(v->kind==PY3_SOBJ_ERROR){if(!so_put_name(v,"cmd",args)||!so_put_name(v,"output",out))return 0;if(j->expired){SORef t=so_real_new(PY3_SOBJ_FLOAT,j->timeout,0);return t&&so_put_name(v,"timeout",t)?r:0;}}
    else if(!so_put_name(v,"args",args))return 0;
    SORef number=so_num(PY3_SOBJ_INT,code);return number&&so_put_name(v,"returncode",number)?r:0;
}
static inline SORef so_process_dispatch(const char *cmd,SORef *a,size_t n,int *handled,int *pending){
    *handled=1;*pending=0;
    if(!strcmp(cmd,"process_run_start")&&n==12)return so_process_start(a);
    if(!strcmp(cmd,"process_run_poll")&&n==1){SOValue *v=so_get(a[0]);if(!v||v->kind!=PY3_SOBJ_INT||v->num<SO_PROC_JOBS)return so_err("RuntimeError","invalid process ticket");size_t slot=(size_t)v->num%SO_PROC_JOBS;SOProcessJob *j=so_process_jobs[slot];if(!j||j->token!=(unsigned long long)v->num)return so_err("RuntimeError","process ticket expired");if(!atomic_load_explicit(&j->done,memory_order_acquire)){*pending=1;return 0;}SORef r=so_process_result(j);so_process_jobs[slot]=NULL;so_process_free(j);return r;}
    *handled=0;return 0;
}
#endif
