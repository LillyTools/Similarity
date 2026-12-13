"""Reference for the four-field UTF-16 tag comparison in CompareFile."""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np

from .sequence_similarity import native_uint16_sequence_similarity, utf16le_code_units

TAG_FIELD_WEIGHTS = (
    np.float32(0.15),
    np.float32(0.30),
    np.float32(0.15),
    np.float32(0.40),
)


@dataclass(frozen=True, slots=True)
class TagTextFields:
    """Four native wide-string fields.

    field_08 is the filename stem created from the source Windows path.
    Decoder-side APE GetInfo confirms +0x28=artist, +0x48=album and
    +0x68=title (GetInfo buffers +0x20c, +0x40c and +0x0c respectively).
    """
    field_08: str
    field_28: str
    field_48: str
    field_68: str

    @classmethod
    def from_source_record(
        cls,
        file_path: str,
        field_28: str,
        field_48: str,
        field_68: str,
    ) -> "TagTextFields":
        """Mirror native helper 0x1408f9b90's four-string construction.

        The path is reduced to the last Windows path component with its final
        extension removed. The other three strings are copied unchanged from
        their corresponding source-record offsets: +0x28 artist, +0x48 album,
        and +0x68 title, as confirmed by CDecoderAPE::GetInfo.
        """
        return cls(
            native_windows_filename_stem(file_path),
            field_28,
            field_48,
            field_68,
        )

    @property
    def artist(self) -> str:
        """Artist string at native Tags slot +0x28."""
        return self.field_28

    @property
    def album(self) -> str:
        """Album string at native Tags slot +0x48."""
        return self.field_48

    @property
    def title(self) -> str:
        """Title string at native Tags slot +0x68."""
        return self.field_68

    def code_units(self):
        return (
            utf16le_code_units(self.field_08),
            utf16le_code_units(self.field_28),
            utf16le_code_units(self.field_48),
            utf16le_code_units(self.field_68),
        )


@dataclass(frozen=True, slots=True)
class TagComparison:
    score: np.float32
    components: tuple[np.float32, np.float32, np.float32, np.float32]
    active_weights: tuple[np.float32, np.float32, np.float32, np.float32]



def native_windows_filename_stem(file_path: str) -> str:
    """Return the filename substring built by native helper 0x1408f9b90.

    Native code searches only for the Windows backslash separator (\\), then
    searches backwards for the final dot. The returned substring starts after
    the last backslash and ends before the final dot when that dot is inside
    the basename. Otherwise it includes the complete basename.
    """
    if not isinstance(file_path, str):
        raise TypeError("file_path must be str")

    basename_start = file_path.rfind("\\") + 1
    last_dot = file_path.rfind(".")
    if last_dot >= basename_start:
        return file_path[basename_start:last_dot]
    return file_path[basename_start:]


def compare_tag_text_fields(first: TagTextFields, second: TagTextFields) -> TagComparison:
    """Mirror the four-string aggregation in native helper 0x140906730.

    Fields are at offsets +0x08, +0x28, +0x48, and +0x68. The two middle
    matching candidates compare fields +0x68 and +0x28 both normally and
    crossed. Crossed pairing is selected only when BOTH crossed scores exceed
    their corresponding same-field scores. Missing-field fallbacks compare
    +0x08 against the present counterpart at +0x68 or +0x28.

    Components are returned in order: +0x08/+0x08 (weight .15),
    chosen +0x28/+0x68 pair (weight .30/.40), +0x48/+0x48 (weight .15).
    The +0x28 and +0x68 components are separately retained. Active weights
    depend on a non-zero score or both source strings being non-empty.
    """
    if not isinstance(first, TagTextFields) or not isinstance(second, TagTextFields):
        raise TypeError("first and second must be TagTextFields")

    a0, a1, a2, a3 = first.code_units()
    b0, b1, b2, b3 = second.code_units()

    s68_68 = native_uint16_sequence_similarity(a3, b3)
    s28_28 = native_uint16_sequence_similarity(a1, b1)
    s68_28 = native_uint16_sequence_similarity(a3, b1)
    s28_68 = native_uint16_sequence_similarity(a1, b3)

    if s68_28 > s68_68 and s28_68 > s28_28:
        s68_68, s28_28 = s68_28, s28_68

    if a3.size == 0 and b3.size > 0:
        s68_68 = np.float32(max(float(s68_68), float(native_uint16_sequence_similarity(a0, b3))))
    if b3.size == 0 and a3.size > 0:
        s68_68 = np.float32(max(float(s68_68), float(native_uint16_sequence_similarity(b0, a3))))

    if a1.size == 0 and b1.size > 0:
        s28_28 = np.float32(max(float(s28_28), float(native_uint16_sequence_similarity(a0, b1))))
    if b1.size == 0 and a1.size > 0:
        s28_28 = np.float32(max(float(s28_28), float(native_uint16_sequence_similarity(b0, a1))))

    s08_08 = native_uint16_sequence_similarity(a0, b0)
    s48_48 = native_uint16_sequence_similarity(a2, b2)
    components = (
        np.float32(s08_08),
        np.float32(s28_28),
        np.float32(s48_48),
        np.float32(s68_68),
    )

    active_weights = (
        np.float32(TAG_FIELD_WEIGHTS[0] if (s08_08 != 0 or (a0.size and b0.size)) else 0.0),
        np.float32(TAG_FIELD_WEIGHTS[1] if (s28_28 != 0 or (a1.size and b1.size)) else 0.0),
        np.float32(TAG_FIELD_WEIGHTS[2] if (s48_48 != 0 or (a2.size and b2.size)) else 0.0),
        np.float32(TAG_FIELD_WEIGHTS[3] if (s68_68 != 0 or (a3.size and b3.size)) else 0.0),
    )

    # Native denominator accumulation order: 0.40, 0.30, 0.15,
    # then 0.15. Preserve this float32 sequence.
    denominator = np.float32(active_weights[3])
    denominator = np.float32(denominator + active_weights[1])
    denominator = np.float32(denominator + active_weights[0])
    denominator = np.float32(denominator + active_weights[2])

    # Native numerator order is:
    # s28*0.30; s08+s48 then *0.15; s68*0.40; add .30+.40 then +.15.
    term_28 = np.float32(components[1] * TAG_FIELD_WEIGHTS[1])
    sum_08_48 = np.float32(components[0] + components[2])
    term_08_48 = np.float32(sum_08_48 * TAG_FIELD_WEIGHTS[0])
    term_68 = np.float32(components[3] * TAG_FIELD_WEIGHTS[3])
    numerator = np.float32(term_28 + term_68)
    numerator = np.float32(numerator + term_08_48)

    score = np.float32(0.0) if denominator == 0 else np.float32(numerator / denominator)
    score = np.float32(min(float(score), 1.0))
    return TagComparison(score, components, active_weights)
