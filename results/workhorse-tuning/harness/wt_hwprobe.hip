// wt_hwprobe: measured memory bandwidth and fp16 GEMM throughput of the gfx1151 iGPU, for the decode/prefill ceilings.
// Build: hipcc -O3 --offload-arch=gfx1151 wt_hwprobe.hip -lhipblas -o wt_hwprobe
// Read bandwidth: a grid-stride kernel sums a 4 GiB buffer (read-only, the decode access pattern), best of 10.
// Copy bandwidth: hipMemcpy device to device of 2 GiB (counted as read + write), best of 10.
// GEMM: hipblasHgemm (fp16 in, fp16 out) at 4096^3 and 8192^3, best of 5 after warm-up; 2*N^3 FLOPs.
#include <hip/hip_runtime.h>
#include <hipblas/hipblas.h>
#include <cstdio>
#include <cstring>
#include <vector>
#define CK(x) do { hipError_t e = (x); if (e != hipSuccess) { printf("HIP error %s at %d\n", hipGetErrorString(e), __LINE__); return 1; } } while (0)

__global__ void readsum(const uint4* __restrict__ p, size_t n, unsigned* out) {
  unsigned acc = 0;
  for (size_t i = blockIdx.x * (size_t)blockDim.x + threadIdx.x; i < n; i += (size_t)gridDim.x * blockDim.x) {
    uint4 v = p[i]; acc ^= v.x ^ v.y ^ v.z ^ v.w;
  }
  if (acc == 0x12345678u) *out = acc;  // keeps the loads alive
}

static float time_ms(hipEvent_t a, hipEvent_t b) { float ms; hipEventElapsedTime(&ms, a, b); return ms; }

int main() {
  hipEvent_t a, b; CK(hipEventCreate(&a)); CK(hipEventCreate(&b));
  size_t bytes = (size_t)4 << 30; uint4* buf; unsigned* out;
  CK(hipMalloc(&buf, bytes)); CK(hipMalloc(&out, 4)); CK(hipMemset(buf, 1, bytes));
  size_t n = bytes / sizeof(uint4); float best = 1e9;
  for (int i = 0; i < 11; i++) {
    hipEventRecord(a); readsum<<<4096, 256>>>(buf, n, out); hipEventRecord(b); hipEventSynchronize(b);
    if (i) best = std::min(best, time_ms(a, b));
  }
  printf("{\"read_gbs\": %.1f, ", bytes / best / 1e6);
  size_t half = bytes / 2; best = 1e9;
  for (int i = 0; i < 11; i++) {
    hipEventRecord(a); CK(hipMemcpy((char*)buf + half, buf, half, hipMemcpyDeviceToDevice)); hipEventRecord(b); hipEventSynchronize(b);
    if (i) best = std::min(best, time_ms(a, b));
  }
  printf("\"copy_gbs_rw\": %.1f, ", 2.0 * half / best / 1e6);
  CK(hipFree(buf));
  hipblasHandle_t h; hipblasCreate(&h);
  int sizes[2] = {4096, 8192};
  for (int s = 0; s < 2; s++) {
    int N = sizes[s]; hipblasHalf *A, *B, *C; size_t e = (size_t)N * N * sizeof(hipblasHalf);
    CK(hipMalloc(&A, e)); CK(hipMalloc(&B, e)); CK(hipMalloc(&C, e));
    CK(hipMemset(A, 0x2C, e)); CK(hipMemset(B, 0x2C, e));  // non-zero fp16 (0x2C2C ~ 0.06): zeros draw less power
    hipblasHalf one, zero; unsigned short o = 0x3C00, z = 0; std::memcpy(&one, &o, 2); std::memcpy(&zero, &z, 2);
    best = 1e9;
    for (int i = 0; i < 6; i++) {
      hipEventRecord(a);
      hipblasHgemm(h, HIPBLAS_OP_N, HIPBLAS_OP_N, N, N, N, &one, A, N, B, N, &zero, C, N);
      hipEventRecord(b); hipEventSynchronize(b);
      if (i) best = std::min(best, time_ms(a, b));
    }
    printf("\"hgemm_%d_tflops\": %.1f%s", N, 2.0 * N * N * (double)N / best / 1e9, s == 0 ? ", " : "}\n");
    hipFree(A); hipFree(B); hipFree(C);
  }
  hipblasDestroy(h);
  return 0;
}
