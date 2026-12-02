"""Keeping the plan's spots on the same places when the view isn't exactly the
same (the walk ending a step off, the camera a little tilted or zoomed).

Each plan has a reference picture (plans/<name>.png): the view after the walk
when its spots were right. After the walk, the live view is matched against it
on the scenery (houses, roads; the game's menus, the unit bar and the panels
are left out), and every spot is moved the way the scenery moved: a homography,
so a small tilt is followed too. Too few matches → the spots are used as
written (and the log says so).
"""
from __future__ import annotations

import cv2
import numpy as np

SCALE = 0.5                  # match on half-size pictures (fast, enough detail)
MIN_INLIERS = 15


def _mask(h: int, w: int) -> np.ndarray:
    """Where the scenery is: not the top bar, the unit bar, the side panels or the vote box."""
    mask = np.zeros((h, w), np.uint8)
    mask[int(h * 0.08):int(h * 0.82), int(w * 0.28):int(w * 0.93)] = 255
    mask[int(h * 0.10):int(h * 0.32), int(w * 0.42):int(w * 0.58)] = 0        # Start Game box
    mask[int(h * 0.62):, int(w * 0.40):int(w * 0.62)] = 0                     # money / pop-ups
    mask[:int(h * 0.22), int(w * 0.78):] = 0                                   # the player list
    return mask


def _features(frame: np.ndarray, orb):
    small = cv2.resize(frame[:, :, :3], None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    return orb.detectAndCompute(gray, _mask(*gray.shape))


def find_transform(reference: np.ndarray, live: np.ndarray) -> tuple[np.ndarray | None, int]:
    """(3x3 map from reference fractions to live fractions, inliers) or (None, inliers)."""
    orb = cv2.ORB_create(3000)
    kr, dr = _features(reference, orb)
    kl, dl = _features(live, orb)
    if dr is None or dl is None or len(kr) < MIN_INLIERS or len(kl) < MIN_INLIERS:
        return None, 0
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(dr, dl, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    if len(good) < MIN_INLIERS:
        return None, len(good)
    rh, rw = reference.shape[:2]
    lh, lw = live.shape[:2]
    src = np.float32([kr[m.queryIdx].pt for m in good]) / SCALE / [rw, rh]
    dst = np.float32([kl[m.trainIdx].pt for m in good]) / SCALE / [lw, lh]
    matrix, inliers = cv2.findHomography(src, dst, cv2.RANSAC, 0.01)
    count = int(inliers.sum()) if inliers is not None else 0
    if matrix is None or count < MIN_INLIERS or not _sane(matrix):
        return None, count
    return matrix, count


def _sane(matrix: np.ndarray) -> bool:
    """A small change only: no flips, no big zoom or skew."""
    a = matrix[:2, :2] / matrix[2, 2]
    det = float(np.linalg.det(a))
    return 0.6 < det < 1.6 and abs(matrix[2, 0]) < 1.5 and abs(matrix[2, 1]) < 1.5


def move(matrix: np.ndarray | None, x: float, y: float) -> tuple[float, float]:
    if matrix is None:
        return x, y
    p = matrix @ np.array([x, y, 1.0])
    return float(p[0] / p[2]), float(p[1] / p[2])
