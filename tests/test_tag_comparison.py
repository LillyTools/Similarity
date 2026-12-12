import numpy as np
import pytest

from similarity.sequence_similarity import utf16le_code_units
from similarity.tag_comparison import TagTextFields, compare_tag_text_fields


def test_utf16le_encoder_handles_korean_and_supplementary_characters():
    value = "Similarity 림월드 🎵"
    expected = np.frombuffer(value.encode("utf-16-le"), dtype="<u2").astype(np.uint16)
    np.testing.assert_array_equal(utf16le_code_units(value), expected)


def test_utf16le_encoder_preserves_lone_surrogates():
    assert utf16le_code_units(chr(0xD800)).tolist() == [0xD800]


def test_identical_four_tag_strings_score_one():
    fields = TagTextFields("filename.flac", "title", "album", "artist")
    result = compare_tag_text_fields(fields, fields)
    assert result.score == np.float32(1.0)
    assert result.components == (np.float32(1.0),) * 4


def test_empty_tag_fields_score_zero():
    empty = TagTextFields("", "", "", "")
    result = compare_tag_text_fields(empty, empty)
    assert result.score == np.float32(0.0)
    assert result.active_weights == (np.float32(0.0),) * 4


def test_mutual_cross_field_swap_selects_crossed_pair():
    first = TagTextFields("filename", "B", "album", "A")
    second = TagTextFields("filename", "A", "album", "B")
    result = compare_tag_text_fields(first, second)
    assert result.components[1] == np.float32(1.0)
    assert result.components[3] == np.float32(1.0)


def test_missing_field_uses_filename_fallback_against_present_field_68():
    first = TagTextFields("artist name", "title", "album", "")
    second = TagTextFields("other", "title", "album", "artist name")
    result = compare_tag_text_fields(first, second)
    assert result.components[3] == np.float32(1.0)


def test_missing_field_uses_filename_fallback_against_present_field_28():
    first = TagTextFields("title value", "", "album", "artist")
    second = TagTextFields("other", "title value", "album", "artist")
    result = compare_tag_text_fields(first, second)
    assert result.components[1] == np.float32(1.0)


def test_active_weights_are_based_on_score_or_both_nonempty_fields():
    first = TagTextFields("same", "first", "", "")
    second = TagTextFields("same", "second", "", "")
    result = compare_tag_text_fields(first, second)
    assert result.active_weights[0] == np.float32(0.15)
    assert result.active_weights[1] == np.float32(0.30)
    assert result.score < 1.0


def test_each_component_can_score_perfectly_when_it_is_the_only_active_field():
    first = TagTextFields("same", "", "", "")
    second = TagTextFields("same", "", "", "")
    result = compare_tag_text_fields(first, second)
    assert result.score == np.float32(1.0)
    assert result.active_weights == (np.float32(0.15), np.float32(0.0), np.float32(0.0), np.float32(0.0))


def test_tag_api_validates_inputs():
    with pytest.raises(TypeError):
        compare_tag_text_fields("not fields", TagTextFields("", "", "", ""))
