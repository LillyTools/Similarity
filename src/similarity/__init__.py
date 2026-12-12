"""Independent audio similarity research components."""

from .audio_correlation import MatchResult, best_match, normalized_cross_correlation
from .fft_correlation import (
    adaptive_cross_correlation_sums,
    fft_cross_correlation_sums,
    fft_cross_correlation_sums_full,
    fft_cross_correlation_sums_tiled,
    fft_normalized_cross_correlation,
    plan_native_target5_cross_correlation,
)
from .opencl_fft_audio import OpenCLFFTAudioMatcher
from .native_pearson import correlate_pearson_candidates, correlate_pearson_candidates_auto
from .precise_aggregation import precise_12_slot_bidirectional_score, precise_23_part_score
from .precise_slot_candidates import compose_precise_slot_candidates, native_slot_pearson_candidates
from .precise_window_stats import SlidingFeatureStatistics, prepare_sliding_feature_statistics
from .precise_prepared_comparison import (
    Prepared12Comparison,
    Prepared23Comparison,
    compare_prepared_12_slot_features,
    compare_prepared_23_part_features,
)
from .fft_magnitude import (
    complex_fft_magnitudes,
    positive_frequency_magnitudes,
    correlogram_magnitude_frames,
    precise_build_magnitude_frames,
)
from .correlogram_bands import (
    CorrelogramBand,
    CORRELOGRAM_BANDS,
    CORRELOGRAM_UPPER_EDGES_HZ,
    correlogram_bands,
    correlogram_frequency_to_bin,
    correlate_adjacent_spectrum_frames,
    finalize_correlogram_feature_rows,
    prepare_correlogram_feature_vector,
    compare_correlogram_spectrum_frames,
    prepare_correlogram_feature_vector_from_fft,
    compare_correlogram_fft_frames,
)
from .buildbarks_bands import (
    BuildBarksBand,
    BuildBarksBandStatistics,
    BUILD_BARKS_BANDS,
    buildbarks_bands,
    buildbarks_frequency_to_bin,
    buildbarks_band_statistics,
    correlate_buildbarks_bands,
)

__all__ = [
    "MatchResult",
    "best_match",
    "normalized_cross_correlation",
    "fft_cross_correlation_sums",
    "fft_cross_correlation_sums_full",
    "fft_cross_correlation_sums_tiled",
    "fft_normalized_cross_correlation",
    "adaptive_cross_correlation_sums",
    "plan_native_target5_cross_correlation",
    "OpenCLFFTAudioMatcher",
    "correlate_pearson_candidates",
    "correlate_pearson_candidates_auto",
    "precise_12_slot_bidirectional_score",
    "precise_23_part_score",
    "compose_precise_slot_candidates",
    "native_slot_pearson_candidates",
    "SlidingFeatureStatistics",
    "prepare_sliding_feature_statistics",
    "Prepared12Comparison",
    "Prepared23Comparison",
    "compare_prepared_12_slot_features",
    "compare_prepared_23_part_features",
    "complex_fft_magnitudes",
    "positive_frequency_magnitudes",
    "correlogram_magnitude_frames",
    "precise_build_magnitude_frames",
    "CorrelogramBand",
    "CORRELOGRAM_BANDS",
    "CORRELOGRAM_UPPER_EDGES_HZ",
    "correlogram_bands",
    "correlogram_frequency_to_bin",
    "correlate_adjacent_spectrum_frames",
    "finalize_correlogram_feature_rows",
    "prepare_correlogram_feature_vector",
    "compare_correlogram_spectrum_frames",
    "prepare_correlogram_feature_vector_from_fft",
    "compare_correlogram_fft_frames",
    "BuildBarksBand",
    "BuildBarksBandStatistics",
    "buildbarks_band_statistics",
    "BUILD_BARKS_BANDS",
    "buildbarks_bands",
    "buildbarks_frequency_to_bin",
    "correlate_buildbarks_bands",
]
