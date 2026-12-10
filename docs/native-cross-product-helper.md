# Native cross-product helper used by CorrelatePearson

## Function and dispatch

CorrelatePearson calls the wrapper at 0x140001a40. The wrapper reads the process CPU-feature selector at 0x140dcf008 and jumps through the function table at 0x140dcf258.

The table contains six non-null implementation entries:

| Dispatch entry | Native target |
|---:|---:|
| 0 | 0x140008700 |
| 1 | 0x1400097a0 |
| 2 | 0x14000a7e0 |
| 3 | 0x14000b880 |
| 4 | 0x14000c9e0 |
| 5 | 0x14000dae0 |

These are CPU-selected implementations of the same helper contract. The observed targets contain scalar/SSE/AVX-style code paths and substantial size/alignment handling.

## Call-site arguments

In CorrelatePearson, the helper receives the template pointer and length, the longer data pointer and length, plus output/scratch pointers and auxiliary length/flag values on the stack. The returned candidate-sized array is subsequently treated as dot[k] in the Pearson numerator.

## What is established

- The number of output candidate positions is N-M+1, matching the sliding cross-product needed by the Pearson formula.
- The helper has multiple CPU-specific implementations selected at runtime; the caller does not directly invoke a single scalar loop.
- The selected routine handles pointer alignment, scratch/output buffer preparation, vector-width loops, and size-dependent processing paths.
- One visible branch tests a size threshold of 0x17f (383) before taking a larger-workload path. The function also prepares scratch/plan-like structures for some branches and uses vectorized operations in the optimized paths.
- The candidate output is used as the dot-product term in the following native arithmetic: M*dot[k] - sum_x[k]*sum_y.

## What is not yet proven

- The complete mathematical implementation inside all six targets.
- Whether each large-input branch uses an FFT, a specialized convolution routine, or another IPP-like internal algorithm. The call to helper 0x1400038c0 and its dependent plan/buffer operations need separate analysis before assigning the algorithm a name.
- Exact alignment/offset semantics for all auxiliary arguments.
- Bit-for-bit numerical behavior of the native helper relative to NumPy/SciPy implementations.

## Independent reconstruction strategy

The repository exposes the cross-product as an injectable dot_products argument in src/similarity/native_pearson.py. This makes the algorithm modular:

1. obtain dot[k] from a reference direct correlation, CPU FFT, or OpenCL FFT backend;
2. calculate rolling sums and squared sums with prefix sums;
3. apply the recovered scaled Pearson numerator and denominator;
4. replace non-finite results with zero and clamp to [-1.0, 1.25].

Do not copy the native implementation. Recreate the mathematical contract independently and validate CPU/GPU outputs against deterministic test vectors.
