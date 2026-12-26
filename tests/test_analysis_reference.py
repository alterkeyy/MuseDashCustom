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
