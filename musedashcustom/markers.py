"""Non-destructive, millisecond-accurate annotations stored only in .mdc projects."""

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Markers:
    bookmarks: tuple = ()
    a: int | None = None
    b: int | None = None

    def checked(self, maximum):
        for point in (self.a, self.b):
            if point is not None and (
                type(point) is not int or not 0 <= point <= maximum
            ):
                raise ValueError("循环点超出歌曲范围")
        if self.a is not None and self.b is not None and self.b - self.a < 250:
            raise ValueError("B 点需晚于 A 点至少 0.25 秒")
        if not isinstance(self.bookmarks, (tuple, list)) or len(self.bookmarks) > 256:
            raise ValueError("每首歌最多 256 个书签")
        previous = -1
        for entry in self.bookmarks:
            if not isinstance(entry, (tuple, list)) or len(entry) != 2:
                raise ValueError("书签结构无效")
            pos, title = entry
            if (
                type(pos) is not int
                or not previous < pos <= maximum
                or not isinstance(title, str)
                or not 0 < len(title.strip()) <= 48
            ):
                raise ValueError("书签时间或名称无效")
            previous = pos
        return self

    @property
    def span(self):
        if self.a is not None and self.b is not None:
            return self.a, self.b
        return None

    def put(self, position, title):
        labels = dict(self.bookmarks)
        labels[position] = " ".join(title.split()) or f"标记 {len(labels) + 1}"
        return replace(self, bookmarks=tuple(sorted(labels.items())))

    def without(self, position):
        return replace(
            self,
            bookmarks=tuple(item for item in self.bookmarks if item[0] != position),
        )

    def next(self, current, direction):
        if not self.bookmarks:
            return None
        ordered = self.bookmarks if direction > 0 else self.bookmarks[::-1]
        return next(
            (ms for ms, _ in ordered if (ms - current) * direction > 0), ordered[0][0]
        )


def parse_markers(data):
    try:
        marks = Markers(**data).checked(1200000)
    except TypeError as exc:
        raise ValueError("工程定位信息无效") from exc
    return replace(marks, bookmarks=tuple(map(tuple, marks.bookmarks)))
