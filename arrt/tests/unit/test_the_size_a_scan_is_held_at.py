"""The size a scan is held at, from the size its source has: tiles halve until they fit, a file is reduced to fit."""

import pytest

from arrt.library.acquisition.service import size_held
from arrt.persistence.records import AcquisitionMethod


@pytest.mark.parametrize(
    ("offered", "method", "held"),
    [
        ((8192, 6000), AcquisitionMethod.DEZOOMIFY, (8192, 6000)),
        ((8193, 6000), AcquisitionMethod.DEZOOMIFY, (4096, 3000)),
        # What Chicago's own Silver Sun came back at, 2026-12-29.
        ((9043, 6645), AcquisitionMethod.DEZOOMIFY, (4521, 3322)),
        ((5000, 40000), AcquisitionMethod.DEZOOMIFY, (625, 5000)),
        ((8193, 6000), AcquisitionMethod.DIRECT_HTTP, (8192, 5999)),
        ((10000, 16384), AcquisitionMethod.DIRECT_HTTP, (5000, 8192)),
        ((0, 0), AcquisitionMethod.DIRECT_HTTP, (0, 0)),
    ],
)
def test_the_size_held(offered, method, held):
    assert size_held(offered, method, ceiling=8192) == held
