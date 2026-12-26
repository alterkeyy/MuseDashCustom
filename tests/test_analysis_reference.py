import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from scripts.measure_onsets import native_analyzer


@pytest.mark.parametrize(
    "variant",
    [[120, [[1, 0.9, 12]]], [119, [[1, 0.9, 11]]], [120, []]],
)
def test_native_analysis_checks_bpm_and_complete_rows(tmp_path, monkeypatch, variant):
    old, new = tmp_path / "old", tmp_path / "new"
    old.touch()
    new.touch()
    payloads = []
    rows = [120, [[1, 0.9, 11]]]

    def run(cmd, input, **options):
        assert options["check"] and options["timeout"]
        payloads.append(input)
        response = rows if Path(cmd[0]) == old else variant
        return subprocess.CompletedProcess(cmd, 0, json.dumps(response).encode())

    monkeypatch.setattr(subprocess, "run", run)
    pcm = np.arange(5, dtype=">f8")
    with pytest.raises(AssertionError, match="Native analysis differs"):
        native_analyzer(new, old)(pcm)
    assert payloads == [pcm.astype("<f4").tobytes()] * 2
    assert native_analyzer(old, old)(pcm) == rows


def test_tempo_comparison_does_not_hide_regressions_behind_improvements(monkeypatch):
    from scripts import compare_tempo as review

    monkeypatch.setattr(review, "song", lambda style, bpm, seed, n: bpm)
    cases = [("first", 80, 0, 32), ("second", 160, 0, 32)]
    hits = [[1.2, 1, 12]]

    def old(_):
        return 160, hits

    def new(_):
        return 80, hits

    report = review.compare(cases, old, new)
    assert report == dict(count=2, before=1, after=1, changed=2, regressions=1)
    with pytest.raises(ValueError, match="Onsets"):
        review.compare(cases, old, lambda bpm: (bpm, [[1.1, 1, 12]]))


def test_tempo_case_lists_keep_the_seeded_regression():
    from scripts.compare_tempo import fixed_cases, randomized_cases

    assert len(list(fixed_cases())) == 200
    cases = list(randomized_cases(42))
    assert len(cases) == 256
    assert ("backbeat", 80.63, 68072809, 82) in cases
