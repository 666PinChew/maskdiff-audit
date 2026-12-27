from itertools import permutations

import numpy as np
import pytest
from pycocotools import mask as cm

from maskdiff.geometry import Invalid, decode_rle, edge_diff, holes, polygon


def test_half_open():
    square = ["0.5", "0.5", "2.5", "0.5", "2.5", "2.5", "0.5", "2.5"]
    expected = [[1, 1, 0], [1, 1, 0], [0, 0, 0]]
    for order in [square, square[2:] + square[:2], square + square[:2], square[::-1]]:
        assert np.array_equal(polygon(order, (3, 3)), expected)


def test_ties():
    # Along the diagonal x=y the left and right triangles partition the image.
    left = polygon([0, 0, 4, 4, 0, 4], (4, 4))
    r = polygon([0, 0, 4, 0, 4, 4], (4, 4))
    assert np.all(left ^ r)
    assert np.array_equal(left, np.tril(np.ones((4, 4)), -1))
    for pairs in permutations([(0, 0), (4, 4), (0, 4)]):
        assert np.array_equal(polygon([v for pt in pairs for v in pt], (4, 4)), left)


def test_thin():
    with pytest.raises(Invalid, match="empty_raster"):
        polygon([".1", 0, ".3", 0, ".3", 10, ".1", 10], (10, 10))


def test_subpixel_exact():
    y = "0.500000000000000001"
    assert polygon([0, y, 2, y, 2, 2, 0, 2], (2, 2)).sum() == 2


def test_rle_and_holes():
    m = np.ones((25, 40), np.uint8)
    m[5:15, 10:30] = 0
    s = cm.encode(np.asfortranarray(m))["counts"].decode("ascii")
    assert np.array_equal(decode_rle({"counts": s, "size": [25, 40]}, (25, 40)), m)
    assert holes(m.astype(bool))[1] == [200]
    m[0:5, 12] = 0
    assert not holes(m.astype(bool))[1]
    diag = np.array([[0, 1, 1], [1, 0, 1], [1, 1, 1]], bool)
    assert holes(diag)[1] == [1]


def test_boundaries():
    a = np.ones((10, 10), int)
    b = a.copy()
    a[:, 5:] = 2
    b[:, 7:] = 2
    count, excluded, mask = edge_diff(a, b)
    assert (count, excluded, int(mask.sum())) == (20, 0, 40)
    assert edge_diff(a, 3 - a)[0] == 0


@pytest.mark.parametrize("counts", [[-1, 5], [5], [1, 1], "P", "_", ":", [], [0, 2.5, 1.5]])
def test_bad_rle(counts):
    with pytest.raises(Invalid):
        decode_rle({"size": [2, 2], "counts": counts}, (2, 2))


def test_uncompressed_rle():
    assert np.array_equal(
        decode_rle({"size": [2, 3], "counts": [0, 1, 2, 2, 1]}, (2, 3)), [[1, 0, 1], [0, 1, 0]]
    )


def test_bridge_and_bowtie():
    notes = []
    path = [0, 0, 5, 0, 5, 5, 0, 5, 0, 0, 1, 1, 1, 4, 4, 4, 4, 1, 1, 1, 0, 0]
    assert holes(polygon(path, (5, 5), notes=notes))[1] == [9]
    assert notes == ["repeated_vertex"]
    notes = []
    assert polygon([0, 0, 4, 4, 0, 4, 4, 0], (4, 4), notes=notes).sum() == 8
    assert notes == ["non_simple"]
