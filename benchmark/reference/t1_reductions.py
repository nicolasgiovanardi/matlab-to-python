import numpy as np

T = np.array([[21.5, 19.8, 22.1],
              [22.0, 20.1, 22.9],
              [23.4, 21.0, 23.5],
              [22.8, 20.7, 23.0],
              [21.9, 19.9, 22.4],
              [20.5, 19.0, 21.6]])
col_mean = T.mean(axis=0)
row_mean = T.mean(axis=1)
total = T.flatten(order='F').sum()
running = np.cumsum(T, axis=0)
day_prod = np.prod(T[0:2, :], axis=1)
peak, peak_day = T.max(axis=0), T.argmax(axis=0) + 1
low, low_sensor = T.min(axis=1), T.argmin(axis=1) + 1
overall_max = T.max()
spread = T.max(axis=0) - T.min(axis=0)
sd = T.std(axis=0, ddof=1)
med = np.median(T, axis=0)
anomaly = T - np.tile(col_mean, (T.shape[0], 1))
