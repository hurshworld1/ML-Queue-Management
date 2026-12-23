"""
Filters for smoothing noisy real-time measurements.

- KalmanFilter1D / AdaptiveKalmanFilter smooth the people count from the camera,
  which flickers when someone is missed for a frame or two.
- ExponentialMovingAverage tracks how long serving one person takes.

The Kalman filter uses a constant-velocity model:
  state(t)       = state(t-1) + velocity(t-1) * dt + noise
  measurement(t) = state(t) + noise
"""

import math
import time
from collections import deque
from dataclasses import dataclass
from typing import Optional


@dataclass
class KalmanState:
    """Internal state of a 1D Kalman filter."""
    x: float = 0.0          # estimated value
    v: float = 0.0          # estimated velocity (change per second)
    P_x: float = 100.0      # value uncertainty
    P_v: float = 100.0      # velocity uncertainty
    P_xv: float = 0.0       # cross-covariance
    initialized: bool = False
    last_time: float = 0.0


class KalmanFilter1D:
    """
    1D Kalman filter with a constant-velocity model.

    process_noise:     how quickly the real value can change. Higher reacts faster.
    measurement_noise: how unreliable one reading is. Higher smooths more.
    """

    def __init__(self, process_noise: float = 0.5, measurement_noise: float = 2.0, dt: float = 0.2):
        self.Q = process_noise
        self.R = measurement_noise
        self.dt = dt
        self.state = KalmanState()

    def update(self, measurement: float, timestamp: float = None) -> float:
        """Feed one reading, get the smoothed estimate back."""
        now = time.time() if timestamp is None else timestamp
        s = self.state

        if not s.initialized:
            self.state = KalmanState(x=float(measurement), P_x=self.R, P_v=1.0,
                                     initialized=True, last_time=now)
            return self.state.x

        dt = min(max(now - s.last_time, 0.01), 5.0)
        s.last_time = now

        # Predict (white-noise acceleration model)
        x_pred = s.x + s.v * dt
        P_x = s.P_x + 2 * dt * s.P_xv + dt * dt * s.P_v + self.Q * dt ** 3 / 3
        P_xv = s.P_xv + dt * s.P_v + self.Q * dt ** 2 / 2
        P_v = s.P_v + self.Q * dt

        # Update
        residual = measurement - x_pred
        S = P_x + self.R
        K_x, K_v = P_x / S, P_xv / S
        s.x = x_pred + K_x * residual
        s.v += K_v * residual
        s.P_x = (1 - K_x) * P_x
        s.P_v = P_v - K_v * P_xv
        s.P_xv = (1 - K_x) * P_xv
        return s.x

    @property
    def estimate(self) -> float:
        return self.state.x

    @property
    def velocity(self) -> float:
        """Estimated change per second."""
        return self.state.v

    @property
    def uncertainty(self) -> float:
        """Standard deviation of the estimate."""
        return math.sqrt(max(0.0, self.state.P_x))

    def reset(self, value: float = None, timestamp: float = None):
        """Forget the past. With a value, restart from that exact value."""
        self.state = KalmanState()
        if value is not None:
            self.update(value, timestamp)

    def predict_ahead(self, seconds: float) -> float:
        return self.state.x + self.state.v * seconds


class AdaptiveKalmanFilter(KalmanFilter1D):
    """Kalman filter that learns how noisy the camera is from its own errors."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._innovations = deque(maxlen=50)
        self._adaptation_rate = 0.02

    def update(self, measurement: float, timestamp: float = None) -> float:
        now = time.time() if timestamp is None else timestamp
        s = self.state
        if s.initialized:
            dt = min(max(now - s.last_time, 0.01), 5.0)
            self._innovations.append(measurement - (s.x + s.v * dt))
            if len(self._innovations) >= 10:
                variance = sum(i * i for i in self._innovations) / len(self._innovations)
                blended = self.R * (1 - self._adaptation_rate) + variance * self._adaptation_rate
                self.R = min(4.0, max(0.2, blended))
        return super().update(measurement, now)


class ExponentialMovingAverage:
    """Average where a reading loses half its influence every `half_life` seconds."""

    def __init__(self, half_life: float = 5.0):
        self.half_life = half_life
        self._value: Optional[float] = None
        self._last_time: Optional[float] = None

    def update(self, value: float, timestamp: float = None) -> float:
        now = time.time() if timestamp is None else timestamp
        if self._value is None:
            self._value = float(value)
        else:
            dt = max(now - self._last_time, 0.01)
            alpha = 1.0 - math.exp(-math.log(2) * dt / self.half_life)
            self._value = alpha * value + (1 - alpha) * self._value
        self._last_time = now
        return self._value

    @property
    def value(self) -> float:
        return 0.0 if self._value is None else self._value

    @property
    def has_value(self) -> bool:
        return self._value is not None

    def reset(self):
        self._value = None
        self._last_time = None
