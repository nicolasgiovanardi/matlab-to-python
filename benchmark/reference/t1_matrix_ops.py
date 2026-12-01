import numpy as np

A = np.array([[4.0, -2, 1], [-2, 4, -2], [1, -2, 4]])
b = np.array([[11.0], [-16], [17]])
x = np.linalg.solve(A, b)
r = A @ x - b
res_norm = np.linalg.norm(r)
Ainv = np.linalg.inv(A)
I3 = A @ Ainv
B = A.conj().T
C = A * B
D = A @ B
E = A**2 / (1 + np.abs(A))
d = np.linalg.det(A)
tr = np.trace(A)
lambda_m = np.sort(np.linalg.eigvalsh(A))  # A is symmetric; `lambda` is a Python keyword
cond_A = lambda_m.max() / lambda_m.min()
