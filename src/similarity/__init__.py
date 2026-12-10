"""Independent audio similarity research components."""

from .audio_correlation import MatchResult, best_match, normalized_cross_correlation
from .fft_correlation import fft_cross_correlation_sums, fft_normalized_cross_correlation
from .opencl_fft_audio import OpenCLFFTAudioMatcher

__all__ = [
    "MatchResult",
    "best_match",
    "normalized_cross_correlation",
    "fft_cross_correlation_sums",
    "fft_normalized_cross_correlation",
    "OpenCLFFTAudioMatcher",
]
