"""
Constant-velocity Kalman filter on the image-space bounding box.

State is [cx, cy, a, h, vx, vy, va, vh] — centre, aspect ratio, height and their
velocities. This is the SORT/ByteTrack parameterisation and it is used unchanged for a
specific reason: aspect and height evolve slowly for an upright human, so the filter's
size prediction stays sane through the partial occlusions that dominate badminton
(one player passing in front of another at the net).

Why the filter runs in IMAGE space and not court metres
    Court coordinates are the better association signal — they are camera-pan invariant
    — but they are only available when the homography validates. A filter that lived in
    court space would go blind exactly when the court model rejects a frame, which is
    when tracking is hardest. So the motion model stays in image space where it always
    works, and court distance enters as a separate association cost that is switched off
    when the homography is untrustworthy. Court-space velocity is reported for output,
    derived from the court positions rather than filtered.

Noise scales are proportional to object height, again following SORT: a player at the
far baseline is half the pixel size of one at the near baseline, and a fixed pixel
variance would over-trust the far player and under-trust the near one.
"""
from __future__ import annotations

import numpy as np

NDIM = 4


class KalmanBoxFilter:
    def __init__(self, std_weight_position: float = 1.0 / 20,
                 std_weight_velocity: float = 1.0 / 160):
        self._motion_mat = np.eye(2 * NDIM, 2 * NDIM)
        for i in range(NDIM):
            self._motion_mat[i, NDIM + i] = 1.0
        self._update_mat = np.eye(NDIM, 2 * NDIM)
        self._std_pos = std_weight_position
        self._std_vel = std_weight_velocity

    def initiate(self, measurement):
        """measurement: [cx, cy, a, h] -> (mean, covariance)."""
        mean = np.r_[np.asarray(measurement, float), np.zeros(NDIM)]
        h = float(measurement[3])
        std = [2 * self._std_pos * h, 2 * self._std_pos * h, 1e-2, 2 * self._std_pos * h,
               10 * self._std_vel * h, 10 * self._std_vel * h, 1e-5,
               10 * self._std_vel * h]
        return mean, np.diag(np.square(std))

    def predict(self, mean, covariance):
        h = float(mean[3])
        std_pos = [self._std_pos * h, self._std_pos * h, 1e-2, self._std_pos * h]
        std_vel = [self._std_vel * h, self._std_vel * h, 1e-5, self._std_vel * h]
        motion_cov = np.diag(np.square(np.r_[std_pos, std_vel]))
        mean = self._motion_mat @ mean
        covariance = self._motion_mat @ covariance @ self._motion_mat.T + motion_cov
        return mean, covariance

    def project(self, mean, covariance):
        h = float(mean[3])
        std = [self._std_pos * h, self._std_pos * h, 1e-1, self._std_pos * h]
        innovation_cov = np.diag(np.square(std))
        mean_p = self._update_mat @ mean
        cov_p = self._update_mat @ covariance @ self._update_mat.T + innovation_cov
        return mean_p, cov_p

    def update(self, mean, covariance, measurement):
        proj_mean, proj_cov = self.project(mean, covariance)
        # solve rather than invert: proj_cov is small and symmetric positive definite,
        # and an explicit inverse loses conditioning for very small boxes
        kalman_gain = np.linalg.solve(
            proj_cov, (covariance @ self._update_mat.T).T).T
        innovation = np.asarray(measurement, float) - proj_mean
        new_mean = mean + kalman_gain @ innovation
        new_cov = covariance - kalman_gain @ proj_cov @ kalman_gain.T
        return new_mean, new_cov


def xyxy_to_xyah(bbox):
    x1, y1, x2, y2 = [float(v) for v in bbox]
    w, h = max(x2 - x1, 1e-6), max(y2 - y1, 1e-6)
    return np.array([x1 + w / 2.0, y1 + h / 2.0, w / h, h], float)


def xyah_to_xyxy(mean):
    cx, cy, a, h = [float(v) for v in mean[:4]]
    h = max(h, 1e-6)
    w = max(a * h, 1e-6)
    return np.array([cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0], float)
