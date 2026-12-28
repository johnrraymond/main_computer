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
    if (!nj_capture_file) return true;
    size_t nb = ggml_nbytes(t);
    std::vector<unsigned char> buf(nb);
    ggml_backend_tensor_get(t, buf.data(), 0, nb);
    unsigned char d[32]; sha256_hash(d, buf.data(), nb);
    std::fprintf(nj_capture_file, "{\"name\":\"%s\",\"op\":\"%s\",\"type\":\"%s\",\"ne\":[%lld,%lld,%lld,%lld],\"nbytes\":%zu,\"sha256\":\"%s\"}\n",
        ggml_get_name(t), ggml_op_name(t->op), ggml_type_name(t->type),
        (long long)t->ne[0],(long long)t->ne[1],(long long)t->ne[2],(long long)t->ne[3], nb, hex(d).c_str());
    std::fflush(nj_capture_file);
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
int main(int argc,char **argv) {
    try {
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
