// Independent OpenCL implementation of normalized cross-correlation.
// One work-group computes one candidate alignment offset.
// This is a direct-correlation kernel, not copied from the reference program.

__kernel void normalized_xcorr(
    __global const float *signal,
    __global const float *pattern,
    __global float *scores,
    const int signal_length,
    const int pattern_length,
    const float pattern_mean,
    const float pattern_variance,
    const float epsilon,
    __local float *partial_signal,
    __local float *partial_signal_squared,
    __local float *partial_dot)
{
    const int offset = (int)get_group_id(0);
    const int lane = (int)get_local_id(0);
    const int lanes = (int)get_local_size(0);

    float sum_signal = 0.0f;
    float sum_signal_squared = 0.0f;
    float sum_dot = 0.0f;

    for (int i = lane; i < pattern_length; i += lanes)
    {
        const float sample = signal[offset + i];
        const float reference = pattern[i];
        sum_signal += sample;
        sum_signal_squared += sample * sample;
        sum_dot += sample * reference;
    }

    partial_signal[lane] = sum_signal;
    partial_signal_squared[lane] = sum_signal_squared;
    partial_dot[lane] = sum_dot;
    barrier(CLK_LOCAL_MEM_FENCE);

    for (int stride = lanes >> 1; stride > 0; stride >>= 1)
    {
        if (lane < stride)
        {
            partial_signal[lane] += partial_signal[lane + stride];
            partial_signal_squared[lane] += partial_signal_squared[lane + stride];
            partial_dot[lane] += partial_dot[lane + stride];
        }
        barrier(CLK_LOCAL_MEM_FENCE);
    }

    if (lane == 0)
    {
        const float n = (float)pattern_length;
        const float sum_x = partial_signal[0];
        const float sum_x2 = partial_signal_squared[0];
        const float dot = partial_dot[0];
        const float variance_x = sum_x2 - (sum_x * sum_x / n);
        const float covariance = dot - (sum_x * pattern_mean);
        const float denominator_squared = variance_x * pattern_variance;

        float result = 0.0f;
        if (variance_x > epsilon && pattern_variance > epsilon && denominator_squared > epsilon)
            result = covariance * native_rsqrt(denominator_squared);

        scores[offset] = clamp(result, -1.0f, 1.0f);
    }
}
