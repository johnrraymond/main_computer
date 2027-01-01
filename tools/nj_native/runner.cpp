// Candidate-specific native end-to-end verifier. No worker state is accepted.
#include "llama.h"
#include "ggml.h"
#include "ggml-backend.h"
extern "C" {
#include "sha256.h"
uint64_t nj_native_graph_count(int kind);
}
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
#include <thread>
#include <mutex>
#include <condition_variable>
#include <atomic>
#include <cstdio>
#include <cstring>

using clock_tn = std::chrono::steady_clock;
static double elapsed(clock_tn::time_point a) {
    return std::chrono::duration<double>(clock_tn::now()-a).count();
}
static void need(bool x, const char * msg) { if (!x) throw std::runtime_error(msg); }
static std::string json_array(const std::vector<int> &v) {
    std::ostringstream o; o << '['; for (size_t i=0;i<v.size();++i) { if(i) o<<','; o<<v[i]; } o<<']'; return o.str();
}
static std::string hex(const unsigned char *p) {
    std::ostringstream o; o<<std::hex<<std::setfill('0');
    for (int i=0;i<32;i++) o<<std::setw(2)<<unsigned(p[i]);
    return o.str();
}

static FILE * nj_capture_file = nullptr;
static bool nj_capture_cb(ggml_tensor * t, bool ask, void *) {
    if (ask) return nj_capture_file != nullptr;
    if (std::getenv("NJ_CAPTURE_NODE12") && !(t->op==GGML_OP_MUL_MAT && t->src[0] && std::strcmp(ggml_get_name(t->src[0]),"blk.0.hc_attn_down_inject.weight")==0 && t->ne[1]==8)) return true;
    if (!nj_capture_file) return true;
    size_t nb = ggml_nbytes(t);
    std::vector<unsigned char> buf(nb);
    ggml_backend_tensor_get(t, buf.data(), 0, nb);
    unsigned char d[32]; sha256_hash(d, buf.data(), nb);
    std::fprintf(nj_capture_file, "{\"name\":\"%s\",\"op\":\"%s\",\"type\":\"%s\",\"ne\":[%lld,%lld,%lld,%lld],\"nbytes\":%zu,\"sha256\":\"%s\"}\n",
        ggml_get_name(t), ggml_op_name(t->op), ggml_type_name(t->type),
        (long long)t->ne[0],(long long)t->ne[1],(long long)t->ne[2],(long long)t->ne[3], nb, hex(d).c_str());
    std::fflush(nj_capture_file);
    static bool dumped77=false;
    if(!dumped77 && std::strcmp(ggml_get_name(t),"node_77")==0 && t->src[0]){
        dumped77=true;
        ggml_tensor * src=t->src[0];
        size_t snb=ggml_nbytes(src);
        std::vector<unsigned char> sbuf(snb);
        ggml_backend_tensor_get(src,sbuf.data(),0,snb);
        unsigned char sd[32]; sha256_hash(sd,sbuf.data(),snb);
        std::fprintf(stderr,"NJ_NODE77_SRC %s buffer %s sha256 %s nbytes %zu\n",ggml_get_name(src),
            src->buffer?ggml_backend_buffer_name(src->buffer):"null",hex(sd).c_str(),snb);
        char path[1024]; std::snprintf(path,sizeof(path),"%s.node77-src0.bin",std::getenv("NJ_CAPTURE_FILE"));
        FILE * f=std::fopen(path,"wb"); if(f){std::fwrite(sbuf.data(),1,snb,f);std::fclose(f);}
    }
    static bool dumped=false;
    if(!dumped && t->op==GGML_OP_MUL_MAT && t->src[0] && std::strcmp(ggml_get_name(t->src[0]),"blk.0.hc_attn_down_inject.weight")==0 && t->ne[1]==8){
        dumped=true;
        for(int k=0;k<2;k++){
            ggml_tensor * src=t->src[k];
            size_t snb=ggml_nbytes(src);
            std::vector<unsigned char> sbuf(snb);
            ggml_backend_tensor_get(src,sbuf.data(),0,snb);
            unsigned char sd[32]; sha256_hash(sd,sbuf.data(),snb);
            std::fprintf(nj_capture_file,"{\"src_of\":\"node_12\",\"index\":%d,\"name\":\"%s\",\"type\":\"%s\",\"ne\":[%lld,%lld,%lld,%lld],\"nb\":[%zu,%zu,%zu,%zu],\"nbytes\":%zu,\"sha256\":\"%s\",\"buffer\":\"%s\"}\n",
                k,ggml_get_name(src),ggml_type_name(src->type),
                (long long)src->ne[0],(long long)src->ne[1],(long long)src->ne[2],(long long)src->ne[3],
                src->nb[0],src->nb[1],src->nb[2],src->nb[3],snb,hex(sd).c_str(),
                src->buffer?ggml_backend_buffer_name(src->buffer):"null");
            std::fflush(nj_capture_file);
            char path[1024]; std::snprintf(path,sizeof(path),"%s.src%d.bin",std::getenv("NJ_CAPTURE_FILE"),k);
            FILE * f=std::fopen(path,"wb"); if(f){std::fwrite(sbuf.data(),1,snb,f);std::fclose(f);}
        }
    }
    return true;
}
struct Runtime {
    llama_model *model=nullptr;
    llama_context *ctx=nullptr;
    llama_batch_ext *batch=nullptr;
    const llama_vocab *vocab=nullptr;
    int nv=0, batch_cap=0, nseq=1;
    bool owns_model=true; // NJ_MULTI02 contexts share one model allocation
    std::vector<int> pos; // per-sequence next position
    ~Runtime() {
        if(batch) llama_batch_ext_free(batch);
        if(ctx) llama_free(ctx);
        if(model && owns_model) llama_model_free(model);
    }
    void decode_seq(int seq, const int * ids, int n, bool all) {
        need(n>0 && n<=batch_cap, "batch capacity");
        need(seq>=0 && seq<nseq,"sequence range");
        llama_batch_ext_clear(batch);
        for(int j=0;j<n;j++) {
            need(ids[j]>=0 && ids[j]<nv,"invalid token");
            int idx=llama_batch_ext_add_token(batch,seq,ids[j]);
            need(idx==j,"extended batch index");
            llama_pos p=pos[seq]+j;
            need(llama_batch_ext_set_pos(batch,idx,&p),"position failed");
            need(llama_batch_ext_set_output_logits(batch,idx,all || j==n-1),"logits flag failed");
        }
        need(llama_process(ctx,LLAMA_PROCESS_TYPE_DECODE,batch)==0,"native decode failed");
        llama_synchronize(ctx);
        pos[seq]+=n;
    }
    void decode(const int * ids, int n, bool all) { decode_seq(0,ids,n,all); }
    // One shared-model forward pass over every sequence: tokens are added as
    // contiguous per-sequence blocks of k, matching split_equal's layout, so
    // expert grouping in the graph never crosses a sequence boundary.
    // claims[s] points at this chunk's first token for sequence s.
    void decode_mixed(const std::vector<const int*> & claims, int k) {
        need(int(claims.size())==nseq && k>0 && k*nseq<=batch_cap,"mixed batch capacity");
        llama_batch_ext_clear(batch);
        int idx_expect=0;
        for(int s=0;s<nseq;s++) {
            for(int j=0;j<k;j++) {
                int id=claims[s][j];
                need(id>=0 && id<nv,"invalid token");
                int idx=llama_batch_ext_add_token(batch,s,id);
                need(idx==idx_expect++,"extended batch index");
                llama_pos p=pos[s]+j;
                need(llama_batch_ext_set_pos(batch,idx,&p),"position failed");
                need(llama_batch_ext_set_output_logits(batch,idx,true),"logits flag failed");
            }
        }
        need(llama_process(ctx,LLAMA_PROCESS_TYPE_DECODE,batch)==0,"native mixed decode failed");
        llama_synchronize(ctx);
        for(int s=0;s<nseq;s++) pos[s]+=k;
    }
    const float *row(int i) {
        auto *r=llama_get_logits_ith(ctx,i); need(r!=nullptr,"missing logits"); return r;
    }
    int argmax(const float *r) {
        int best=0;
        for(int j=0;j<nv;j++) {
            need(std::isfinite(r[j]),"nonfinite logits");
            if(r[j]>r[best]) best=j;
        }
        return best;
    }
    void clear_memory() {
        llama_synchronize(ctx);
        llama_memory_clear(llama_get_memory(ctx),true);
        std::fill(pos.begin(),pos.end(),0);
    }
    // Prefill one sequence in the qualified single-sequence form (chunk-sized
    // batches, last-token logits only). Caller clears memory first when a
    // fresh set of sequences is starting.
    void prefill_seq(int seq, const std::vector<int>& p, int chunk) {
        for(size_t j=0;j<p.size();j+=size_t(chunk))
            decode_seq(seq,p.data()+j,int(std::min<size_t>(chunk,p.size()-j)),false);
    }
    void prefill(const std::vector<int>& p) {
        clear_memory();
        prefill_seq(0,p,batch_cap);
    }
};

static std::vector<unsigned char> nj_iso_out;
static ggml_backend_dev_t nj_installed_dev=nullptr;
static int nj_mulmat_isolated(const char * spec_path) {
    FILE * f=std::fopen(spec_path,"rb"); need(f!=nullptr,"spec open");
    std::string spec; char buf[4096]; size_t r;
    while((r=std::fread(buf,1,sizeof(buf),f))>0) spec.append(buf,r);
    std::fclose(f);
    auto get_str=[&](const char * key){ std::string k=std::string("\"")+key+"\":\""; size_t a=spec.find(k); need(a!=std::string::npos,key); a+=k.size(); size_t b=spec.find('"',a); return spec.substr(a,b-a); };
    auto get_int=[&](const char * key){ std::string k=std::string("\"")+key+"\":"; size_t a=spec.find(k); need(a!=std::string::npos,key); return std::stoi(spec.substr(a+k.size())); };
    struct ggml_init_params ip{16*1024*1024,nullptr,std::getenv("NJ_BACKEND_DLL")!=nullptr};
    ggml_context * ctx=ggml_init(ip); need(ctx!=nullptr,"ggml_init");
    ggml_tensor * srcs[2];
    for(int k=0;k<2;k++){
        std::string path=get_str(k==0?"src0_path":"src1_path");
        int type=get_int(k==0?"src0_type":"src1_type");
        int64_t ne[4]={get_int(k==0?"src0_ne0":"src1_ne0"),get_int(k==0?"src0_ne1":"src1_ne1"),1,1};
        srcs[k]=ggml_new_tensor(ctx,(ggml_type)type,2,ne);
        FILE * sf=std::fopen(path.c_str(),"rb"); need(sf!=nullptr,"src open");
        size_t nb=ggml_nbytes(srcs[k]);
        if(srcs[k]->data) need(std::fread(srcs[k]->data,1,nb,sf)==nb,"src read"); std::fclose(sf);
    }
    ggml_set_input(srcs[0]); ggml_set_input(srcs[1]);
    ggml_tensor * out=ggml_mul_mat(ctx,srcs[0],srcs[1]);
    ggml_set_output(out);
    ggml_cgraph * graph=ggml_new_graph(ctx);
    ggml_build_forward_expand(graph,out);
    const char * backend_dll=std::getenv("NJ_BACKEND_DLL");
    if(backend_dll){
        ggml_backend_reg_t reg=ggml_backend_load(backend_dll);
        need(reg!=nullptr,"backend load failed");
        need(ggml_backend_reg_dev_count(reg)>0,"backend no devices");
        ggml_backend_dev_t dev=ggml_backend_reg_dev_get(reg,0);
        ggml_backend_t backend=ggml_backend_dev_init(dev,nullptr);
        need(backend!=nullptr,"backend init failed");
        std::fprintf(stderr,"NJ_BACKEND %s dev %s\n",ggml_backend_reg_name(reg),ggml_backend_dev_name(dev));
        ggml_backend_sched_t sched=ggml_backend_sched_new(&backend,nullptr,1,GGML_DEFAULT_GRAPH_SIZE,false,false);
        need(sched!=nullptr,"sched new failed");
        // thread count proven invariant for this operation
        need(ggml_backend_sched_alloc_graph(sched,graph),"sched alloc failed");
        for(int k=0;k<2;k++){
            std::string path=get_str(k==0?"src0_path":"src1_path");
            FILE * sf=std::fopen(path.c_str(),"rb"); need(sf!=nullptr,"src reopen");
            size_t nb=ggml_nbytes(srcs[k]); std::vector<unsigned char> data(nb);
            need(std::fread(data.data(),1,nb,sf)==nb,"src reread"); std::fclose(sf);
            ggml_backend_tensor_set(srcs[k],data.data(),0,nb);
        }
        need(ggml_backend_sched_graph_compute(sched,graph)==GGML_STATUS_SUCCESS,"sched compute failed");
        ggml_backend_sched_synchronize(sched);
        nj_iso_out.assign(ggml_nbytes(out),0); std::vector<unsigned char> & out_data=nj_iso_out;
        ggml_backend_tensor_get(out,out_data.data(),0,out_data.size());
        if(out->data) std::memcpy(out->data,out_data.data(),out_data.size()); else { /* hash from out_data below */ }
        ggml_backend_sched_free(sched);
        ggml_backend_free(backend);
    } else {
        struct ggml_cplan plan=ggml_graph_plan(graph,get_int("threads"),nullptr);
        std::vector<unsigned char> work(plan.work_size);
        plan.work_data=work.data();
        need(ggml_graph_compute(graph,&plan)==GGML_STATUS_SUCCESS,"graph compute");
    }
    const char * out_path=std::getenv("NJ_MULMAT_OUT");
    if(out_path){ FILE * of=std::fopen(out_path,"wb"); need(of!=nullptr,"out open"); const unsigned char * src=nj_iso_out.empty()?(const unsigned char*)out->data:nj_iso_out.data(); std::fwrite(src,1,ggml_nbytes(out),of); std::fclose(of); }
    unsigned char d[32]; { const unsigned char * src=nj_iso_out.empty()?(const unsigned char*)out->data:nj_iso_out.data(); sha256_hash(d,src,ggml_nbytes(out)); }
    std::cout<<"NJ_MULMAT {\"sha256\":\""<<hex(d)<<"\",\"nbytes\":"<<ggml_nbytes(out)<<"}"<<std::endl;
    ggml_free(ctx);
    return 0;
}
int main(int argc,char **argv) {
    try {
        const char * sig=std::getenv("NJ_SIGMOID_FILE");
        if(sig){
            llama_backend_init();
            ggml_backend_t backend=ggml_backend_init_by_type(GGML_BACKEND_DEVICE_TYPE_GPU,nullptr);
            need(backend!=nullptr,"cuda backend init failed");
            struct ggml_init_params ip{16*1024*1024,nullptr,true};
            ggml_context * ctx=ggml_init(ip);
            ggml_tensor * in=ggml_new_tensor_3d(ctx,GGML_TYPE_F32,128,32,8);
            ggml_set_input(in);
            ggml_tensor * out=ggml_sigmoid(ctx,in);
            ggml_set_output(out);
            ggml_cgraph * g=ggml_new_graph(ctx);
            ggml_build_forward_expand(g,out);
            ggml_backend_sched_t sched=ggml_backend_sched_new(&backend,nullptr,1,GGML_DEFAULT_GRAPH_SIZE,false,false);
            need(ggml_backend_sched_alloc_graph(sched,g),"sched alloc failed");
            FILE * f=std::fopen(sig,"rb"); need(f!=nullptr,"sigmoid input open");
            std::vector<unsigned char> buf(ggml_nbytes(in));
            need(std::fread(buf.data(),1,buf.size(),f)==buf.size(),"sigmoid input read"); std::fclose(f);
            ggml_backend_tensor_set(in,buf.data(),0,buf.size());
            need(ggml_backend_sched_graph_compute(sched,g)==GGML_STATUS_SUCCESS,"sigmoid compute failed");
            std::vector<unsigned char> ob(ggml_nbytes(out));
            ggml_backend_tensor_get(out,ob.data(),0,ob.size());
            unsigned char d[32]; sha256_hash(d,ob.data(),ob.size());
            std::printf("NJ_SIGMOID {\"sha256\":\"%s\",\"nbytes\":%zu}\n",hex(d).c_str(),ob.size());
            return 0;
        }
        const char * iso=std::getenv("NJ_MULMAT_SPEC");
        if(iso) return nj_mulmat_isolated(iso);
        need(argc==8,"usage: runner MODEL ROLE GPU_LAYERS THREADS CHUNK CONTEXT COUNT");
        std::string role=argv[2];
        need(role=="worker" || role=="oracle" || role=="ordinary" || role=="candidate","unknown role");
        const char *mode=std::getenv("NJ_NATIVE_VERIFY");
        need((mode && (std::string(mode)=="1" || std::string(mode)=="2" || std::string(mode)=="3" || std::string(mode)=="4" || std::string(mode)=="5"))==(role=="candidate"),"candidate environment mismatch");
        int gpu=std::stoi(argv[3]), threads=std::stoi(argv[4]), chunk=std::stoi(argv[5]), context=std::stoi(argv[6]), count=std::stoi(argv[7]);
        need(chunk>=2 && chunk<=512 && count>=1 && count<=8192 && threads>0 && gpu>=0 && context>count,"invalid arguments");
        // Shared-model multi-sequence verification: NJ_NSEQ sequences in one
        // context, candidate role only, mode 1/3 graph (mode 2 grouping is
        // single-sequence only in the graph patch).
        int nseq=1;
        if(const char * ns=std::getenv("NJ_NSEQ")) nseq=std::stoi(ns);
        need(nseq>=1 && nseq<=4,"NJ_NSEQ range");
        need(nseq==1 || (role=="candidate" && mode && (std::string(mode)=="1" || std::string(mode)=="3")),
             "multi-sequence requires candidate mode 1 or 3");
        // NJ_MULTI02: one model allocation, NJ_NCTX independent contexts on
        // concurrent host threads, each running the qualified single-sequence
        // graph (mode 1/3). This is NOT mixed-sequence batching (NJ_MULTI01,
        // inexact at level>=2) and does not assume any bottleneck: whether
        // bandwidth, CPU, or hidden serialization limits scaling is what the
        // measurement decides. THREADS argument is per-context here.
        int nctx=1;
        if(const char * nc=std::getenv("NJ_NCTX")) nctx=std::stoi(nc);
        need(nctx>=1 && nctx<=6,"NJ_NCTX range");
        need(nctx==1 || (nseq==1 && role=="candidate"),
             "multi-context requires candidate single-sequence graph");
        need(nctx==1 || !std::getenv("NJ_CAPTURE_FILE"),"capture callback is not thread-safe");
        // The candidate statically links its own registered backends. Do not
        // scan the host for dynamic DLLs (which could mix incompatible builds).
        llama_backend_init();
        const char * backend_dll=std::getenv("NJ_BACKEND_DLL");
        if(backend_dll){
            for(size_t i=0;i<ggml_backend_reg_count();i++){
                ggml_backend_reg_t r=ggml_backend_reg_get(i);
                std::fprintf(stderr,"NJ_REG %zu %s devices %zu\n",i,ggml_backend_reg_name(r),ggml_backend_reg_dev_count(r));
            }
            for(size_t i=0;i<ggml_backend_reg_count();){
                ggml_backend_reg_t r=ggml_backend_reg_get(i);
                bool is_cpu=false;
                for(size_t j=0;j<ggml_backend_reg_dev_count(r);j++)
                    if(ggml_backend_dev_type(ggml_backend_reg_dev_get(r,j))==GGML_BACKEND_DEVICE_TYPE_CPU) is_cpu=true;
                if(is_cpu){ std::fprintf(stderr,"NJ_REG_UNLOAD_STATIC_CPU %s\n",ggml_backend_reg_name(r)); ggml_backend_unload(r); }
                else i++;
            }
            ggml_backend_reg_t reg=ggml_backend_load(backend_dll);
            need(reg!=nullptr,"backend load failed");
            std::fprintf(stderr,"NJ_BACKEND_LOADED %s devices %zu\n",ggml_backend_reg_name(reg),ggml_backend_reg_dev_count(reg));
            nj_installed_dev=ggml_backend_reg_dev_get(reg,0);
            int cpu_devs=0; ggml_backend_dev_t only_cpu=nullptr;
            for(size_t i=0;i<ggml_backend_dev_count();i++){ auto *d=ggml_backend_dev_get(i); if(ggml_backend_dev_type(d)==GGML_BACKEND_DEVICE_TYPE_CPU){cpu_devs++; only_cpu=d;} }
            std::fprintf(stderr,"NJ_CPU_DEVICES %d installed_is_only %s\n",cpu_devs,(cpu_devs==1 && only_cpu==nj_installed_dev)?"true":"false");
            need(cpu_devs==1 && only_cpu==nj_installed_dev,"competing CPU backend remains registered");
        }
        for(size_t i=0;i<ggml_backend_dev_count();i++){
            auto *dev=ggml_backend_dev_get(i);
            std::fprintf(stderr,"NJ_DEVICE %zu %s type %d\n",i,ggml_backend_dev_name(dev),(int)ggml_backend_dev_type(dev));
        }
        bool cuda=false;
        for(size_t i=0;i<ggml_backend_dev_count();i++) {
            auto *dev=ggml_backend_dev_get(i);
            const char *name=ggml_backend_dev_name(dev);
            if(name && std::string(name).rfind("CUDA",0)==0) cuda=true;
        }
        need(gpu==0 || (cuda && llama_supports_gpu_offload()),"requested CUDA backend unavailable");
        Runtime rt;
        auto begin=clock_tn::now();
        llama_model_params mp=llama_model_default_params(); mp.n_gpu_layers=gpu;
        static ggml_backend_dev_t devices[3];
        if(nj_installed_dev){
            int di=0;
            if(gpu>0){ for(size_t i=0;i<ggml_backend_dev_count();i++){ auto *d=ggml_backend_dev_get(i); if(std::string(ggml_backend_dev_name(d)).rfind("CUDA",0)==0) devices[di++]=d; } }
            devices[di++]=nj_installed_dev; devices[di]=nullptr;
            mp.devices=devices;
            std::fprintf(stderr,"NJ_DEVICES_FORCED %d installed_cpu_last\n",di);
        }
        rt.model=llama_model_load_from_file(argv[1],mp);
        need(rt.model!=nullptr,"model load failed");
        char arch[128]={};
        need(llama_model_meta_val_str(rt.model,"general.architecture",arch,sizeof(arch))>0 &&
             std::string(arch)=="qwen4exp","wrong model architecture");
        rt.vocab=llama_model_get_vocab(rt.model); rt.nv=llama_vocab_n_tokens(rt.vocab);
        auto load_s=elapsed(begin);
        need(rt.nv==248320,"unexpected vocabulary");
        if(nctx>1) {
            // NJ_MULTI02 branch: shared model (rt.model), independent
            // contexts. Sequential control (NJ_CTX_SEQUENTIAL=1) runs the
            // same contexts one after another in this process; concurrent
            // runs them on host threads released from one barrier.
            // Bottleneck is NOT assumed: no DRAM counters are read here, so
            // scaling results alone cannot name bandwidth vs CPU vs hidden
            // serialization.
            bool sequential = std::getenv("NJ_CTX_SEQUENTIAL") &&
                              std::string(std::getenv("NJ_CTX_SEQUENTIAL"))=="1";
            std::vector<std::vector<int>> prompts;
            for(int s=0;s<nctx;s++) {
                std::string prompt; need(bool(std::getline(std::cin,prompt)) && !prompt.empty(),"missing requester prompt");
                int n=-llama_tokenize(rt.vocab,prompt.data(),int(prompt.size()),nullptr,0,false,true);
                need(n>0 && n+count<=context,"prompt outside context");
                std::vector<int> p(n);
                need(llama_tokenize(rt.vocab,prompt.data(),int(prompt.size()),p.data(),n,false,true)==n,"tokenize failed");
                if(!p.empty() && p[0]==llama_vocab_bos(rt.vocab)) p.erase(p.begin());
                prompts.push_back(p);
            }
            std::vector<Runtime> ctxs(nctx);
            auto ctx_begin=clock_tn::now();
            for(int s=0;s<nctx;s++) {
                auto cp2=llama_context_default_params();
                cp2.n_ctx=context; cp2.n_batch=chunk; cp2.n_ubatch=std::getenv("NJ_UBATCH")?std::stoi(std::getenv("NJ_UBATCH")):chunk;
                cp2.n_seq_max=1; cp2.n_threads=threads; cp2.n_threads_batch=threads;
                cp2.n_rs_seq=std::getenv("NJ_RS_SEQ")?std::stoi(std::getenv("NJ_RS_SEQ")):0; cp2.moe_cache_size=0;
                cp2.flash_attn_type=LLAMA_FLASH_ATTN_TYPE_ENABLED;
                ctxs[s].model=rt.model; ctxs[s].owns_model=false;
                ctxs[s].vocab=rt.vocab; ctxs[s].nv=rt.nv;
                ctxs[s].ctx=llama_init_from_model(rt.model,cp2);
                need(ctxs[s].ctx!=nullptr,"multi-context creation failed");
                ctxs[s].batch=llama_batch_ext_init(ctxs[s].ctx);
                need(ctxs[s].batch!=nullptr,"multi-context batch init failed");
                ctxs[s].batch_cap=chunk; ctxs[s].nseq=1; ctxs[s].pos.assign(1,0);
            }
            double ctx_create_s=elapsed(ctx_begin);
            std::cout<<std::setprecision(10)<<"NJ {\"ready\":true,\"load_seconds\":"<<load_s
                     <<",\"nctx\":"<<nctx<<",\"sequential\":"<<(sequential?"true":"false")
                     <<",\"threads_per_context\":"<<threads
                     <<",\"context_create_seconds\":"<<ctx_create_s<<",\"prompt_ids\":[";
            for(int s=0;s<nctx;s++){ if(s) std::cout<<','; std::cout<<json_array(prompts[s]); }
            std::cout<<"],\"cuda_available\":"<<(cuda?"true":"false")
                     <<",\"ggml_commit\":\""<<ggml_commit()<<"\",\"vocab\":"<<rt.nv<<"}"<<std::endl;
            std::string line;
            while(std::getline(std::cin,line)) {
                if(line=="QUIT") break;
                std::istringstream in(line); std::string word; in>>word;
                need(word=="VERIFY" || word=="SCORE","verifier only accepts token claims");
                bool audit=word=="VERIFY";
                std::vector<int> claim; int id;
                while(in>>id) { need(id>=0 && id<rt.nv,"claim token range"); claim.push_back(id); }
                need(in.eof() && claim.size()==size_t(count)*size_t(nctx),"claim length/format");
                struct Res { std::vector<int> pred; std::vector<std::string> dig;
                             double start=0,end=0,hash_s=0,prefill_s=0; std::string error; };
                std::vector<Res> res(nctx);
                auto wall_begin=clock_tn::now();
                std::mutex m; std::condition_variable cv; int arrived=0; bool go=false;
                auto work=[&](int s){
                    try {
                        if(!sequential) {
                            std::unique_lock<std::mutex> lk(m);
                            if(++arrived==nctx){ go=true; cv.notify_all(); }
                            else cv.wait(lk,[&]{ return go; });
                        }
                        res[s].start=elapsed(wall_begin);
                        Runtime & r=ctxs[s];
                        r.prefill(prompts[s]);
                        res[s].prefill_s=elapsed(wall_begin)-res[s].start;
                        auto record=[&](const float *row){
                            res[s].pred.push_back(r.argmax(row));
                            if(audit){
                                auto h0=clock_tn::now(); unsigned char d[32];
                                sha256_hash(d,reinterpret_cast<const unsigned char*>(row),
                                            size_t(r.nv)*sizeof(float));
                                res[s].dig.push_back(hex(d)); res[s].hash_s+=elapsed(h0);
                            }
                        };
                        record(r.row(-1));
                        const int * mine=claim.data()+size_t(s)*count;
                        for(int j=0;j<count-1;j+=chunk) {
                            int k=std::min(chunk,count-1-j);
                            r.decode(mine+j,k,true);
                            for(int i=0;i<k;i++) record(r.row(i));
                        }
                        need(int(res[s].pred.size())==count,"multi-context prediction count");
                    } catch(const std::exception &e) { res[s].error=e.what(); }
                    res[s].end=elapsed(wall_begin);
                };
                if(sequential) { for(int s=0;s<nctx;s++) work(s); }
                else {
                    std::vector<std::thread> th;
                    for(int s=0;s<nctx;s++) th.emplace_back(work,s);
                    for(auto &t:th) t.join();
                }
                double total=elapsed(wall_begin);
                for(int s=0;s<nctx;s++) need(res[s].error.empty(),res[s].error.c_str());
                double hash_s=0; for(auto &r:res) hash_s+=r.hash_s;
                std::cout<<"NJ {\"seconds_including_hash\":"<<total
                         <<",\"hash_seconds\":"<<hash_s
                         <<",\"seconds\":"<<total
                         <<",\"nctx\":"<<nctx<<",\"sequential\":"<<(sequential?"true":"false")
                         <<",\"axis2_graph_builds\":"<<nj_native_graph_count(0)
                         <<",\"indexed_graph_builds\":"<<nj_native_graph_count(1)
                         <<",\"per_context\":[";
                for(int s=0;s<nctx;s++){
                    if(s) std::cout<<',';
                    std::cout<<"{\"start_offset_s\":"<<res[s].start
                             <<",\"end_offset_s\":"<<res[s].end
                             <<",\"seconds\":"<<res[s].end-res[s].start
                             <<",\"prefill_seconds\":"<<res[s].prefill_s
                             <<",\"hash_seconds\":"<<res[s].hash_s<<'}';
                }
                std::cout<<"],\"predicted\":[";
                bool first=true;
                for(int s=0;s<nctx;s++) for(int v:res[s].pred){ if(!first) std::cout<<','; first=false; std::cout<<v; }
                std::cout<<"],\"row_sha256\":[";
                first=true;
                for(int s=0;s<nctx;s++) for(auto &h:res[s].dig){ if(!first) std::cout<<','; first=false; std::cout<<'"'<<h<<'"'; }
                std::cout<<"]}"<<std::endl;
            }
            return 0;
        }
        auto cp=llama_context_default_params();
        // n_ctx is split across sequences; scale it so each sequence keeps
        // the requested per-sequence context. One ubatch holds every
        // sequence's chunk so they share a single forward pass.
        cp.n_ctx=context*nseq; cp.n_batch=chunk*nseq; cp.n_ubatch=chunk*nseq;
        cp.n_seq_max=nseq; cp.n_threads=threads; cp.n_threads_batch=threads;
        cp.n_rs_seq=std::getenv("NJ_RS_SEQ")?std::stoi(std::getenv("NJ_RS_SEQ")):0; cp.moe_cache_size=0; cp.flash_attn_type=LLAMA_FLASH_ATTN_TYPE_ENABLED;
        const char * cap = std::getenv("NJ_CAPTURE_FILE");
        if (cap) { nj_capture_file = std::fopen(cap, "w"); need(nj_capture_file != nullptr, "capture file open failed"); cp.cb_eval = nj_capture_cb; }
        rt.ctx=llama_init_from_model(rt.model,cp); need(rt.ctx!=nullptr,"context creation failed");
        rt.batch=llama_batch_ext_init(rt.ctx); need(rt.batch!=nullptr,"batch init failed");
        rt.batch_cap=chunk*nseq; rt.nseq=nseq; rt.pos.assign(nseq,0);
        std::vector<std::vector<int>> prompts;
        for(int s=0;s<nseq;s++) {
            std::string prompt; need(bool(std::getline(std::cin,prompt)) && !prompt.empty(),"missing requester prompt");
            int n=-llama_tokenize(rt.vocab,prompt.data(),int(prompt.size()),nullptr,0,false,true);
            need(n>0 && n+count<=context,"prompt outside context");
            std::vector<int> p(n);
            need(llama_tokenize(rt.vocab,prompt.data(),int(prompt.size()),p.data(),n,false,true)==n,"tokenize failed");
            if(!p.empty() && p[0]==llama_vocab_bos(rt.vocab)) p.erase(p.begin()); // worker parity: installed tokenize adds no BOS
            prompts.push_back(p);
        }
        const std::vector<int> & p=prompts[0];
        std::cout<<std::setprecision(10)<<"NJ {\"ready\":true,\"load_seconds\":"<<load_s<<",\"nseq\":"<<nseq<<",\"prompt_ids\":";
        if(nseq==1) std::cout<<json_array(p);
        else { std::cout<<'['; for(int s=0;s<nseq;s++){ if(s) std::cout<<','; std::cout<<json_array(prompts[s]); } std::cout<<']'; }
        std::cout<<",\"cuda_available\":"<<(cuda?"true":"false")<<",\"ggml_commit\":\""<<ggml_commit()<<"\",\"vocab\":"<<rt.nv<<"}"<<std::endl;
        std::string line;
        while(std::getline(std::cin,line)) {
            if(line=="QUIT") break;
            std::vector<int> claim,predicted; std::vector<std::string> hashes;
            bool audit=false;
            if(role=="worker") { need(line=="GENERATE","worker only generates"); }
            else {
                std::istringstream in(line);
                std::string word; in>>word; need(word=="VERIFY" || word=="SCORE","verifier only accepts token claims");
                audit=word=="VERIFY";
                int id; while(in>>id) { need(id>=0 && id<rt.nv,"claim token range"); claim.push_back(id); }
                need(in.eof() && claim.size()==size_t(count)*size_t(nseq),"claim length/format");
            }
            double hash_s=0;
            begin=clock_tn::now();
            double prefill_s=0;
            if(nseq==1) { rt.prefill(p); prefill_s=elapsed(begin); }
            auto record=[&](const float *r) {
                int v=rt.argmax(r); predicted.push_back(v);
                if(audit) {
                    auto h0=clock_tn::now(); unsigned char d[32];
                    sha256_hash(d,reinterpret_cast<const unsigned char *>(r),size_t(rt.nv)*sizeof(float));
                    hashes.push_back(hex(d)); hash_s+=elapsed(h0);
                }
                return v;
            };
            if(nseq>1) {
                // Prefill each sequence in qualified single-sequence form,
                // capturing its prompt prediction, then verify all sequences
                // together in mixed chunks of `chunk` tokens per sequence.
                // Results flatten sequence-major: script s occupies
                // [s*count,(s+1)*count).
                rt.clear_memory();
                std::vector<std::vector<int>> pred(nseq);
                std::vector<std::vector<std::string>> dig(nseq);
                auto record_seq=[&](int s,const float *r){
                    pred[s].push_back(rt.argmax(r));
                    if(audit){
                        auto h0=clock_tn::now(); unsigned char d[32];
                        sha256_hash(d,reinterpret_cast<const unsigned char *>(r),size_t(rt.nv)*sizeof(float));
                        dig[s].push_back(hex(d)); hash_s+=elapsed(h0);
                    }
                };
                for(int s=0;s<nseq;s++) {
                    rt.prefill_seq(s,prompts[s],chunk);
                    record_seq(s,rt.row(-1)); // prompt predicts claim[s][0]
                }
                prefill_s=elapsed(begin);
                for(int j=0;j<count-1;j+=chunk) {
                    int k=std::min(chunk,count-1-j);
                    if(k==1) {
                        // A 1-token-per-sequence ubatch is outside the exact
                        // graph shape; finish serially per sequence instead
                        // of silently dropping to ordinary grouping.
                        for(int s=0;s<nseq;s++) {
                            rt.decode_seq(s,claim.data()+size_t(s)*count+j,1,true);
                            record_seq(s,rt.row(0));
                        }
                    } else {
                        std::vector<const int*> ptrs;
                        for(int s=0;s<nseq;s++) ptrs.push_back(claim.data()+size_t(s)*count+j);
                        rt.decode_mixed(ptrs,k);
                        for(int s=0;s<nseq;s++)
                            for(int i=0;i<k;i++) record_seq(s,rt.row(s*k+i));
                    }
                }
                for(int s=0;s<nseq;s++) {
                    need(int(pred[s].size())==count,"multi-sequence prediction count");
                    predicted.insert(predicted.end(),pred[s].begin(),pred[s].end());
                    hashes.insert(hashes.end(),dig[s].begin(),dig[s].end());
                }
            } else if(role=="worker") {
                auto *r=rt.row(-1);
                for(int i=0;i<count;i++) {
                    int t=record(r); claim.push_back(t);
                    // Fixed-length greedy packet: allow EOS only as the final ID.
                    need(!llama_vocab_is_eog(rt.vocab,t) || i==count-1,"early EOS; choose a longer prompt");
                    if(i+1<count) { rt.decode(&t,1,false); r=rt.row(-1); }
                }
            } else {
                record(rt.row(-1)); // prompt predicts claim[0]
                const int cap=role=="oracle" ? 1:chunk;
                for(int j=0;j<count-1;j+=cap) {
                    int k=std::min(cap,count-1-j);
                    rt.decode(claim.data()+j,k,true);
                    for(int i=0;i<k;i++) record(rt.row(i));
                }
            }
            double total=elapsed(begin);
            std::cout<<"NJ {\"seconds_including_hash\":"<<total<<",\"hash_seconds\":"<<hash_s
                     <<",\"seconds\":"<<total-hash_s<<",\"prefill_seconds\":"<<prefill_s
                     <<",\"axis2_graph_builds\":"<<nj_native_graph_count(0)<<",\"indexed_graph_builds\":"<<nj_native_graph_count(1);
            if(role=="worker") std::cout<<",\"tokens\":"<<json_array(claim);
            else {
                std::cout<<",\"predicted\":"<<json_array(predicted)<<",\"row_sha256\":[";
                for(size_t i=0;i<hashes.size();i++) { if(i) std::cout<<','; std::cout<<'"'<<hashes[i]<<'"'; }
                std::cout<<']';
            }
            std::cout<<'}'<<std::endl;
        }
        return 0;
    } catch(const std::exception &e) { std::cerr<<"NJ_NATIVE_ERROR: "<<e.what()<<std::endl; return 1; }
}
