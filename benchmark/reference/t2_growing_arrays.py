import numpy as np

s = np.array([1, 3, 2, 5, 4, 6, 2, 8, 7, 3, 9, 1])
peaks = []
peak_idx = []
for k in range(2, s.size):  # MATLAB k = 2:numel(s)-1, 1-based
    if s[k - 1] > s[k - 2] and s[k - 1] > s[k]:
        peaks.append(s[k - 1])
        peak_idx = peak_idx + [k]
filtered = s.copy()
k2 = 1
while k2 <= filtered.size:
    if filtered[k2 - 1] % 3 == 0:
        filtered = np.delete(filtered, k2 - 1)
    else:
        k2 = k2 + 1
squares = np.zeros(0)
for n in range(1, 7):
    squares = np.append(squares, n**2)
M = []
for r in range(1, 4):
    M.append([r, r**2, r**3])
n_peaks = len(peaks)
