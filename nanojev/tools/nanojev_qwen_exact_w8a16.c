/* Exact signed W8 * A16 -> I64 row GEMV. Defensive research kernel.
   Portable scalar fallback; AVX2 path uses bounded 1024-input chunks. */
#include <stdint.h>
#include <stddef.h>
#if defined(__AVX2__)
#include <immintrin.h>
#endif
#ifdef _OPENMP
#include <omp.h>
#endif
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif
API int w8a16_gemv(const int8_t *weights, const int16_t *input,
                   int64_t *output, size_t rows, size_t cols) {
    if (!weights || !input || !output || rows == 0 || cols == 0 ||
        rows > 200000 || cols > 16384) return 1;
    /* Magnitudes <= 128*32768, and even the longest full row fits int64.
       In each 1024-coordinate block each AVX2 lane sees <= 128 products
       of magnitude <= 4194304, so its signed 32-bit sum cannot overflow. */
    #pragma omp parallel for schedule(static)
    for (ptrdiff_t row=0; row<(ptrdiff_t)rows; ++row) {
        const int8_t *w=weights+(size_t)row*cols;
        int64_t total=0;
#if defined(__AVX2__)
        for (size_t start=0;start<cols;start+=1024) {
            size_t end=start+1024<cols?start+1024:cols;
            size_t j=start;
            __m256i acc=_mm256_setzero_si256();
            for (;j+16<=end;j+=16) {
                __m128i wb=_mm_loadu_si128((const __m128i *)(w+j));
                __m256i ww=_mm256_cvtepi8_epi16(wb);
                __m256i xx=_mm256_loadu_si256((const __m256i *)(input+j));
                acc=_mm256_add_epi32(acc,_mm256_madd_epi16(ww,xx));
            }
            int32_t lanes[8];_mm256_storeu_si256((__m256i *)lanes,acc);
            for (int k=0;k<8;++k) total+=(int64_t)lanes[k];
            for (;j<end;++j) total+=(int64_t)w[j]*(int64_t)input[j];
        }
#else
        for (size_t j=0;j<cols;++j) total+=(int64_t)w[j]*(int64_t)input[j];
#endif
        output[row]=total;
    }
    return 0;
}

#include <stdlib.h>
#define P1 16777213
#define P2 16777199
/* Exact field vector dot, transposed trusted canonical residues.
   The second operand is generated inside the requester, never supplied by
   the worker. 16384 products of two 24-bit residues fit uint64 exactly. */
API int private_field_dot(const int64_t *input,const int32_t *projector,
                          int64_t *output,size_t n,size_t banks,int32_t p) {
    if (!input || !projector || !output || n==0 || n>200000 ||
        banks==0 || banks>16 || (p!=P1 && p!=P2)) return 1;
    uint32_t *x=(uint32_t *)malloc(n*sizeof(uint32_t));
    if (!x) return 2;
    if (p==P1) {
        for (size_t j=0;j<n;++j) {
            int64_t t=input[j]%P1; x[j]=(uint32_t)(t<0?t+P1:t);
        }
    } else {
        for (size_t j=0;j<n;++j) {
            int64_t t=input[j]%P2; x[j]=(uint32_t)(t<0?t+P2:t);
        }
    }
    for (size_t b=0;b<banks;++b) {
        const int32_t *r=projector+b*n;
        uint64_t acc=0;
        for (size_t start=0;start<n;start+=16384) {
            size_t end=(start+16384<n)?start+16384:n;
            uint64_t sum=0;
            for (size_t j=start;j<end;++j)
                sum+=(uint64_t)x[j]*(uint64_t)r[j];
            acc=(acc+sum%(uint32_t)p)%(uint32_t)p;
        }
        output[b]=(int64_t)acc;
    }
    free(x);
    return 0;
}

/* Explicit threading control, also accepted by the scalar/non-OpenMP build. */
API int njlv_set_threads(int threads) {
    if (threads<1 || threads>64) return 1;
#ifdef _OPENMP
    omp_set_dynamic(0);
    omp_set_num_threads(threads);
#endif
    return 0;
}
