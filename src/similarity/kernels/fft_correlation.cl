// Independently authored OpenCL 1.2 block-FFT correlation kernels.
// A 512-point radix-2 transform handles 512 - template_length + 1 offsets
// per work-group. The host computes sliding mean/variance arrays, matching the
// separation of correlation and normalization used by the reference design.

#define FFT_N 512
#define FFT_PI 3.14159265358979323846f

inline uint reverse_9_bits(uint value)
{
    uint reversed = 0u;
    for (uint bit = 0u; bit < 9u; ++bit)
    {
        reversed = (reversed << 1) | (value & 1u);
        value >>= 1;
    }
    return reversed;
}

inline void bit_reverse_permute_512(
    __local float *real_part,
    __local float *imag_part,
    const uint lane,
    const uint lane_count)
{
    // DIT expects bit-reversed input. The forward path is loaded in that
    // order by the host kernel; the inverse path must permute the spectrum
    // after complex multiplication and before the inverse DIT stages.
    for (uint i = lane; i < FFT_N; i += lane_count)
    {
        const uint j = reverse_9_bits(i);
        if (i < j)
        {
            const float real_value = real_part[i];
            const float imag_value = imag_part[i];
            real_part[i] = real_part[j];
            imag_part[i] = imag_part[j];
            real_part[j] = real_value;
            imag_part[j] = imag_value;
        }
    }
    barrier(CLK_LOCAL_MEM_FENCE);
}

inline void fft_512_local(
    __local float *real_part,
    __local float *imag_part,
    const uint lane,
    const uint lane_count,
    const int inverse)
{
    if (inverse)
        bit_reverse_permute_512(real_part, imag_part, lane, lane_count);

    for (uint stage = 2; stage <= FFT_N; stage <<= 1)
    {
        const uint half_stage = stage >> 1;
        for (uint butterfly = lane; butterfly < (FFT_N >> 1); butterfly += lane_count)
        {
            const uint group = butterfly / half_stage;
            const uint j = butterfly - group * half_stage;
            const uint a = group * stage + j;
            const uint b = a + half_stage;
            const float sign = inverse ? 1.0f : -1.0f;
            const float angle = sign * 2.0f * FFT_PI * (float)j / (float)stage;
            const float wr = native_cos(angle);
            const float wi = native_sin(angle);
            const float ur = real_part[a];
            const float ui = imag_part[a];
            const float vr = real_part[b];
            const float vi = imag_part[b];
            const float tr = vr * wr - vi * wi;
            const float ti = vr * wi + vi * wr;
            real_part[a] = ur + tr;
            imag_part[a] = ui + ti;
            real_part[b] = ur - tr;
            imag_part[b] = ui - ti;
        }
        barrier(CLK_LOCAL_MEM_FENCE);
    }

    if (inverse)
    {
        for (uint i = lane; i < FFT_N; i += lane_count)
        {
            real_part[i] *= (1.0f / (float)FFT_N);
            imag_part[i] *= (1.0f / (float)FFT_N);
        }
        barrier(CLK_LOCAL_MEM_FENCE);
    }
}

__kernel void prepare_reversed_template_fft(
    __global const float *template_data,
    const int template_length,
    __global float *template_real_fft,
    __global float *template_imag_fft)
{
    __local float real_part[FFT_N];
    __local float imag_part[FFT_N];
    const uint lane = get_local_id(0);
    const uint lane_count = get_local_size(0);

    for (uint i = lane; i < FFT_N; i += lane_count)
    {
        const uint reversed_index = reverse_9_bits(i);
        real_part[reversed_index] = (i < (uint)template_length)
            ? template_data[template_length - 1 - i] : 0.0f;
        imag_part[reversed_index] = 0.0f;
    }
    barrier(CLK_LOCAL_MEM_FENCE);

    fft_512_local(real_part, imag_part, lane, lane_count, 0);

    for (uint i = lane; i < FFT_N; i += lane_count)
    {
        template_real_fft[i] = real_part[i];
        template_imag_fft[i] = imag_part[i];
    }
}

__kernel void correlate_fft_blocks(
    __global const float *signal,
    const int signal_length,
    const int template_length,
    __global const float *template_real_fft,
    __global const float *template_imag_fft,
    __global float *dot_products)
{
    __local float real_part[FFT_N];
    __local float imag_part[FFT_N];
    const uint lane = get_local_id(0);
    const uint lane_count = get_local_size(0);
    const int step = FFT_N - template_length + 1;
    const int block_id = (int)get_group_id(0);
    const int block_start = block_id * step;
    const int output_count = signal_length - template_length + 1;
    const int valid_count = min(step, output_count - block_start);

    for (uint i = lane; i < FFT_N; i += lane_count)
    {
        const uint reversed_index = reverse_9_bits(i);
        const int source_index = block_start + (int)i;
        real_part[reversed_index] = (source_index < signal_length)
            ? signal[source_index] : 0.0f;
        imag_part[reversed_index] = 0.0f;
    }
    barrier(CLK_LOCAL_MEM_FENCE);

    fft_512_local(real_part, imag_part, lane, lane_count, 0);

    for (uint i = lane; i < FFT_N; i += lane_count)
    {
        const float ar = real_part[i];
        const float ai = imag_part[i];
        const float br = template_real_fft[i];
        const float bi = template_imag_fft[i];
        real_part[i] = ar * br - ai * bi;
        imag_part[i] = ar * bi + ai * br;
    }
    barrier(CLK_LOCAL_MEM_FENCE);

    fft_512_local(real_part, imag_part, lane, lane_count, 1);

    for (int offset = (int)lane; offset < valid_count; offset += (int)lane_count)
    {
        dot_products[block_start + offset] = real_part[offset + template_length - 1];
    }
}

__kernel void normalize_fft_correlations(
    __global const float *dot_products,
    __global const float *window_sums,
    __global const float *window_variances,
    const float template_mean,
    const float template_variance,
    const int output_count,
    const float epsilon,
    __global float *scores)
{
    const int index = (int)get_global_id(0);
    if (index >= output_count)
        return;

    const float variance_x = window_variances[index];
    const float denominator_squared = variance_x * template_variance;
    float score = 0.0f;
    if (variance_x > epsilon && template_variance > epsilon && denominator_squared > epsilon)
    {
        const float covariance = dot_products[index] - window_sums[index] * template_mean;
        score = covariance * native_rsqrt(denominator_squared);
    }
    scores[index] = clamp(score, -1.0f, 1.0f);
}
