# Native 12-slot rolling statistics — helper 0x1408f06e0

**Status:** the output arrays are confirmed as rolling means and rolling inverse standard deviations for the M-sample candidate windows.

## Call path

PrecisePrecalculate iterates twelve feature descriptors and calls 0x1408f06e0 for each one. CalculatePrecise reads M=300 from global 0x140dd8028 and passes that window length through the preparation call chain. The helper creates N-M+1 output positions.

## Observed operator order

1. 0x140001bc0 squares the input feature vector.
2. 0x140001bf0 calculates initial sums of raw and squared values.
3. A rolling loop updates both sums by subtracting the outgoing sample and adding the incoming sample, unrolled over four candidate offsets.
4. 0x140001a70 divides both rolling sums by M.
5. The normalized first-moment vector is squared and subtracted from the normalized second-moment vector.
6. 0x140001b60 applies a lower variance floor of 1e-6.
7. 0x140001c20 takes the square root.
8. 0x140001c50 calculates 1.0/value using the literal 1.0 at 0x140d7b75c.

## Confirmed equation

~~~text
mean[k] = sum(x[k:k+M]) / M
mean_square[k] = sum(x[k:k+M]^2) / M
variance[k] = max(mean_square[k] - mean[k]^2, 1e-6)
inverse_std[k] = 1 / sqrt(variance[k])
~~~

The same M used in the N-M+1 candidate count is the normalization divisor. In this executable M=300.

## Centered reference statistics

The 12-slot wrapper 0x1408f13c0 selects one reference window at c=floor((reference_length-M)/2). It obtains the reference-side mean and inverse standard deviation from the two rolling arrays at index c. The other stream contributes rolling arrays at every candidate position.

## Independent implementation

src/similarity/precise_window_stats.py implements the sequence using prefix sums and float32 output arrays. Its tests cover hand-calculated windows, the 1e-6 variance floor, equal-length input/window, and invalid inputs.

## Remaining work

- Confirm the semantic identity and BuildBarks mapping of each descriptor.
- Recover the cache-generation and full upstream feature construction path.
- Compare prepared arrays or scores against the original application's Precise API.