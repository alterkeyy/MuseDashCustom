import argparse
import json
import subprocess
import sys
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


def test_synthetic_inputs_match_native_pcm_contract():
    from scripts.measure_onsets import RATE, sample
    from scripts.rhythm_lab import song

    pcm, targets = sample(120, "click")
    assert RATE == 11_025
    assert pcm.dtype == np.float32 and len(pcm) == RATE * 30
    np.testing.assert_allclose(np.diff(targets), 0.5)
    np.testing.assert_array_equal(song("rock", 83.5, 42), song("rock", 83.5, 42))


def test_default_and_explicit_native_paths(tmp_path, monkeypatch, capsys):
    from scripts import measure_onsets as lab

    candidate = tmp_path / "candidate"
    reference = tmp_path / "reference"
    monkeypatch.setattr(lab, "EXAMPLE", candidate)
    monkeypatch.setattr(sys, "argv", ["measure_onsets.py"])
    with pytest.raises(SystemExit) as err:
        lab.analysis_args(argparse.ArgumentParser())
    assert err.value.code == 2
    assert lab.BUILD in capsys.readouterr().err

    candidate.touch()
    reference.touch()
    args, _ = lab.analysis_args(argparse.ArgumentParser())
    assert args.native == candidate and args.compare is None
    monkeypatch.setattr(
        sys,
        "argv",
        ["measure_onsets.py", "--native", str(reference), "--compare", str(candidate)],
    )
    args, _ = lab.analysis_args(argparse.ArgumentParser())
    assert (args.native, args.compare) == (reference, candidate)
