import numpy as np

t = np.linspace(0, 1, 11)
k = np.arange(0, 2 + 0.125, 0.25)
n_down = np.arange(10, -6, -3)
Z = np.zeros((2, 3))
O = np.ones((3, 2)) * 7
I = np.eye(4)
R = np.tile(np.array([[1, 2], [3, 4]]), (2, 3))
grid_x = np.tile(t[0:4], (3, 1))
lenk = len(k)
numel_R = R.size
nr, nc = R.shape
empty_range = np.arange(5, 2)
y = 3 * t**2 - 2 * t + 1
