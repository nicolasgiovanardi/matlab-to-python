import numpy as np

A = np.reshape(np.arange(1, 13), (3, 4), order='F').astype(float)
B = np.reshape(A, (2, 6), order='F').copy()  # copy: a reshape view would see the edit to A below
a_col = A.flatten(order='F')
a_row = A.flatten(order='F')
lin7 = A.flatten(order='F')[6]
A[np.unravel_index(4, A.shape, order='F')] = -1
C = np.reshape(A.T, (1, -1), order='F')
D = np.transpose(np.reshape(np.arange(1, 25), (2, 3, 4), order='F'), (1, 0, 2))
d_slice = D[:, :, 1]
S = np.reshape(np.arange(1, 13), (4, 3), order='F').sum(axis=0)
blocks = np.reshape(np.arange(1, 17), (4, 4), order='F')
block_means = np.reshape(blocks, (2, -1), order='F').mean(axis=0)
