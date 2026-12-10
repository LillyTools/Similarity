"""Independent audio similarity research components."""

from .audio_correlation import MatchResult, best_match, normalized_cross_correlation

__all__ = ["MatchResult", "best_match", "normalized_cross_correlation"]
