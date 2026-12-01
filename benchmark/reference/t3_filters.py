import numpy as np
from scipy.signal import lfilter

fs = 100
n = np.arange(100)
clean = (n >= 20).astype(float)
noise = 0.2 * np.sin(2 * np.pi * 13 * n / fs) + 0.1 * np.cos(2 * np.pi * 37 * n / fs)
x = clean + noise
N = 5
b_ma = np.ones(N) / N
y_ma = lfilter(b_ma, 1, x)
alpha = 0.15
y_lp = lfilter([alpha], [1, -(1 - alpha)], x)
b2 = np.array([0.0675, 0.1349, 0.0675])
a2 = np.array([1, -1.1430, 0.4128])
y_bw = lfilter(b2, a2, x)
settle_idx = np.flatnonzero((np.abs(y_lp - 1) < 0.05) & (n >= 20))[0] + 1
rms_err = np.sqrt(np.mean((y_bw[39:] - 1) ** 2))
dc_gain = b2.sum() / a2.sum()
