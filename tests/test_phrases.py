import pytest

from musedashcustom.phrases import copy_phrase, paste, transformed

NOTES = [
    (0.1, 11, "01"),
    (0.5, 11, "0F"),
    (0.75, 12, "02"),
    (1.5, 11, "0F"),
    (1.75, 11, "0E"),
    (1.75, 12, "0E"),
    (2, 12, "0H"),
]


def test_pairs_and_right_open_selection():
    phrase = copy_phrase(NOTES, (500, 2000))
    assert len(phrase.events) == 5
    assert phrase.length == 1.5
    assert transformed(NOTES, (500, 2000), "remove") == [NOTES[0], NOTES[-1]]
    assert len(copy_phrase(NOTES, (500, 1500)).events) == 3


@pytest.mark.parametrize("span", [None, (400, 800), (900, 1800), (3000, 3500)])
def test_partial_ranges_cannot_drop_endpoints(span):
    with pytest.raises(ValueError):
        copy_phrase(NOTES, span)
    with pytest.raises(ValueError):
        transformed(NOTES, span, "remove")


def test_mirror_is_reversible():
    mirrored = transformed(NOTES, (0, 2100), "mirror")
    assert (0.75, 11, "03") in mirrored and (2, 12, "0H") in mirrored
    assert transformed(mirrored, (0, 2100), "mirror") == NOTES


def test_paste_merges_without_overwriting_or_shortening():
    phrase = copy_phrase(NOTES, (500, 2000))
    assert paste([], phrase, 2.5, 5)[0] == (2.5, 11, "0F")
    combined = paste(NOTES, phrase, 3, 6)
    assert len(combined) == 12
    for at in (0.5, 0.6, 1, 4.9):
        with pytest.raises(ValueError):
            paste(NOTES, phrase, at, 5)
    assert len(NOTES) == 7
