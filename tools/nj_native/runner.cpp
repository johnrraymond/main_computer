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
    int nv=0, pos=0, batch_cap=0;
    ~Runtime() {
        if(batch) llama_batch_ext_free(batch);
        if(ctx) llama_free(ctx);
        if(model) llama_model_free(model);
    }
    void decode(const int * ids, int n, bool all) {
        need(n>0 && n<=batch_cap, "batch capacity");
        llama_batch_ext_clear(batch);
        for(int j=0;j<n;j++) {
            need(ids[j]>=0 && ids[j]<nv,"invalid token");
            int idx=llama_batch_ext_add_token(batch,0,ids[j]);
            need(idx==j,"extended batch index");
            llama_pos p=pos+j;
            need(llama_batch_ext_set_pos(batch,idx,&p),"position failed");
            need(llama_batch_ext_set_output_logits(batch,idx,all || j==n-1),"logits flag failed");
        }
        need(llama_process(ctx,LLAMA_PROCESS_TYPE_DECODE,batch)==0,"native decode failed");
        llama_synchronize(ctx);
        pos+=n;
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
    void prefill(const std::vector<int>& p) {
        llama_synchronize(ctx);
        llama_memory_clear(llama_get_memory(ctx),true);
        pos=0;
        for(size_t j=0;j<p.size();j+=batch_cap)
            decode(p.data()+j,int(std::min<size_t>(batch_cap,p.size()-j)),false);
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
        need((mode && (std::string(mode)=="1" || std::string(mode)=="2"))==(role=="candidate"),"candidate environment mismatch");
        int gpu=std::stoi(argv[3]), threads=std::stoi(argv[4]), chunk=std::stoi(argv[5]), context=std::stoi(argv[6]), count=std::stoi(argv[7]);
        need(chunk>=2 && chunk<=16 && count>=1 && count<=8192 && threads>0 && gpu>=0 && context>count,"invalid arguments");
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
        need(rt.nv==248320,"unexpected vocabulary");
        auto cp=llama_context_default_params();
        cp.n_ctx=context; cp.n_batch=chunk; cp.n_ubatch=chunk;
        cp.n_seq_max=1; cp.n_threads=threads; cp.n_threads_batch=threads;
        cp.n_rs_seq=0; cp.moe_cache_size=0; cp.flash_attn_type=LLAMA_FLASH_ATTN_TYPE_ENABLED;
        const char * cap = std::getenv("NJ_CAPTURE_FILE");
        if (cap) { nj_capture_file = std::fopen(cap, "w"); need(nj_capture_file != nullptr, "capture file open failed"); cp.cb_eval = nj_capture_cb; }
        rt.ctx=llama_init_from_model(rt.model,cp); need(rt.ctx!=nullptr,"context creation failed");
        rt.batch=llama_batch_ext_init(rt.ctx); need(rt.batch!=nullptr,"batch init failed"); rt.batch_cap=chunk;
        auto load_s=elapsed(begin);
        std::string prompt; need(bool(std::getline(std::cin,prompt)) && !prompt.empty(),"missing requester prompt");
        int n=-llama_tokenize(rt.vocab,prompt.data(),int(prompt.size()),nullptr,0,false,true);
        need(n>0 && n+count<=context,"prompt outside context");
        std::vector<int> p(n);
        need(llama_tokenize(rt.vocab,prompt.data(),int(prompt.size()),p.data(),n,false,true)==n,"tokenize failed");
        if(!p.empty() && p[0]==llama_vocab_bos(rt.vocab)) p.erase(p.begin()); // worker parity: installed tokenize adds no BOS
        std::cout<<std::setprecision(10)<<"NJ {\"ready\":true,\"load_seconds\":"<<load_s<<",\"prompt_ids\":"<<json_array(p)
                 <<",\"cuda_available\":"<<(cuda?"true":"false")<<",\"ggml_commit\":\""<<ggml_commit()<<"\",\"vocab\":"<<rt.nv<<"}"<<std::endl;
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
                need(in.eof() && claim.size()==size_t(count),"claim length/format");
            }
            double hash_s=0;
            begin=clock_tn::now(); rt.prefill(p);
            auto prefill_s=elapsed(begin);
            auto record=[&](const float *r) {
                int v=rt.argmax(r); predicted.push_back(v);
                if(audit) {
                    auto h0=clock_tn::now(); unsigned char d[32];
                    sha256_hash(d,reinterpret_cast<const unsigned char *>(r),size_t(rt.nv)*sizeof(float));
                    hashes.push_back(hex(d)); hash_s+=elapsed(h0);
                }
                return v;
            };
            if(role=="worker") {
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
