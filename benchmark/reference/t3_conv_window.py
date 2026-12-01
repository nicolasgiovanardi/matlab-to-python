import numpy as np
from scipy.signal import convolve2d

M = 21
m = np.arange(M)
w_hann = 0.5 - 0.5 * np.cos(2 * np.pi * m / (M - 1))
w_hamm = 0.54 - 0.46 * np.cos(2 * np.pi * m / (M - 1))
fc = 0.2
mc = m - (M - 1) / 2
h_ideal = 2 * fc * np.ones(M)
nz = mc != 0
h_ideal[nz] = np.sin(2 * np.pi * fc * mc[nz]) / (np.pi * mc[nz])
h = h_ideal * w_hamm
h = h / h.sum()
x = np.concatenate([np.zeros(10), np.ones(30), np.zeros(10)])
y_full = np.convolve(x, h)
y_same = np.convolve(x, h, mode='same')  # same as MATLAB 'same' for an odd-length kernel
energy = np.sum(h**2)
kern = np.array([[1, 2, 1], [2, 4, 2], [1, 2, 1]]) / 16
img = np.array([[35, 1, 6, 26, 19, 24],   # MATLAB magic(6)
                [3, 32, 7, 21, 23, 25],
                [31, 9, 2, 22, 27, 20],
                [8, 28, 33, 17, 10, 15],
                [30, 5, 34, 12, 14, 16],
                [4, 36, 29, 13, 18, 11]])
smoothed = convolve2d(img, kern, mode='same')
