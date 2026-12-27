"""An optional comparison with one integer-coordinate OpenCV call, never a test oracle."""

import json

import cv2
import numpy as np

from maskdiff.geometry import RASTER, polygon

points = np.array([[8, 8], [56, 8], [56, 56], [8, 56]], dtype=np.int32)
bitmap = np.zeros((64, 64), np.uint8)
cv2.fillPoly(bitmap, [points], 1, lineType=cv2.LINE_8, shift=0)
reference = polygon(points.ravel().tolist(), bitmap.shape)
print(
    json.dumps(
        dict(
            cv2=cv2.__version__,
            rule=RASTER,
            coordinates="integer, shift=0, LINE_8",
            opencv_area=int(bitmap.sum()),
            maskdiff_area=int(reference.sum()),
            xor_pixels=int((bitmap ^ reference).sum()),
        )
    )
)
