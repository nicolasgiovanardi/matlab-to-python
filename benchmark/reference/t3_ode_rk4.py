import numpy as np

m = 1.0
c = 0.4
k = 4.0
dt = 0.01
t_end = 5
nsteps = round(t_end / dt)
t = np.arange(nsteps + 1) * dt
f = lambda s: np.array([s[1], -(c * s[1] + k * s[0]) / m])
state = np.zeros((2, nsteps + 1))
state[:, 0] = [1, 0]
for i in range(1, nsteps + 1):
    s = state[:, i - 1].copy()
    k1 = f(s)
    k2 = f(s + dt / 2 * k1)
    k3 = f(s + dt / 2 * k2)
    k4 = f(s + dt * k3)
    state[:, i] = s + dt / 6 * (k1 + 2 * k2 + 2 * k3 + k4)
pos = state[0, :].copy()
euler = np.zeros((2, nsteps + 1))
euler[:, 0] = [1, 0]
for i in range(1, nsteps + 1):
    euler[:, i] = euler[:, i - 1] + dt * f(euler[:, i - 1])
energy = 0.5 * m * state[1, :] ** 2 + 0.5 * k * state[0, :] ** 2
max_diff = np.max(np.abs(euler[0, :] - pos))
zero_cross = np.flatnonzero((pos[:-1] > 0) & (pos[1:] <= 0)) + 1
