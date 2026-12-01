import numpy as np

v = np.array([3, -1, 4, 1, -5, 9, 2, -6, 5, 3, 5, -8])
pos_mask = v > 0
pos = v[pos_mask]
n_neg = np.sum(v < 0)
idx_big = np.flatnonzero(v > 4) + 1
first_neg = np.flatnonzero(v < 0)[0] + 1
last_two_neg = np.flatnonzero(v < 0)[-2:] + 1
clipped = v.copy()
clipped[clipped < -2] = -2
A = np.array([[1, 0, 3], [0, 5, 0], [7, 0, 9]])
_nz = np.flatnonzero(A.ravel(order='F'))  # find() scans column by column
r, c = _nz % A.shape[0] + 1, _nz // A.shape[0] + 1
lin = np.flatnonzero((A > 2).ravel(order='F')) + 1
vals = A.ravel(order='F')[(A > 2).ravel(order='F')]
any_neg = bool(np.any(v < 0))
all_small = bool(np.all(np.abs(v) < 10))
count_between = np.count_nonzero((v >= 2) & (v <= 5))
