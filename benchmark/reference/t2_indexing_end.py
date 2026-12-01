import numpy as np

x = np.arange(10, 201, 10)
first = x[0]
last = x[-1]
second_last = x[-2]
middle = x[4:9]
evens = x[1::2]
reversed_m = x[::-1]  # `reversed` is a Python built-in
tail3 = x[-3:]
M = np.array([[17, 24, 1, 8, 15],   # MATLAB magic(5)
              [23, 5, 7, 14, 16],
              [4, 6, 13, 20, 22],
              [10, 12, 19, 21, 3],
              [11, 18, 25, 2, 9]])
corner = M[0:2, -2:]
row3 = M[2, :]
col_last = M[:, -1]
diag_vals = M.flatten(order='F')[np.ravel_multi_index((np.arange(5), np.arange(5)), M.shape, order='F')]
M2 = M.copy()
M2[1, :] = 0
M2 = np.delete(M2, 0, axis=1)
idx = x.size - 3
