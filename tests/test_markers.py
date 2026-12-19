from dataclasses import asdict
import pytest
from musedashcustom.markers import Markers, parse_markers


def test_roundtrip_navigation_and_wrap():
    marks = Markers(a=250, b=1400).put(3000, "后段").put(500, "前段").put(3000, "副歌")
    assert marks.next(3000, 1) == 500
    assert marks.next(500, -1) == 3000
    assert marks.next(500, 1) == 3000
    assert marks.without(500).bookmarks == ((3000, "副歌"),)
    assert parse_markers(asdict(marks)) == marks


@pytest.mark.parametrize(
    "data",
    [
        dict(a=1000, b=1249),
        dict(a=-1),
        dict(a=False),
        dict(b=1200001),
        dict(bookmarks=[[1, "a"], [1, "b"]]),
        dict(bookmarks=[[20, ""]]),
        dict(bookmarks=[[2, "x"], [1, "y"]]),
        dict(bookmarks=[[1, "a" * 49]]),
    ],
)
def test_invalid_markers(data):
    with pytest.raises(ValueError):
        parse_markers(data)
