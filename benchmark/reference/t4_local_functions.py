import numpy as np


def mean_std(x):
    return np.mean(x), np.std(x, ddof=1)


def range_info(x):
    lo = np.min(x)
    hi = np.max(x)
    return lo, hi, hi - lo


def zscore_local(x):
    m, s = mean_std(x)
    return (x - m) / s


def c_to_f(c):
    return c * 9 / 5 + 32


def f_to_c(f):
    return (f - 32) * 5 / 9


def fib(n):
    if n <= 2:
        return 1
    return fib(n - 1) + fib(n - 2)


data = np.array([12.5, 15.1, 9.8, 22.4, 18.0, 13.3, 16.7])
mu, sigma = mean_std(data)
lo, hi, width = range_info(data)
z = zscore_local(data)
temps_c = np.array([-40, 0, 37, 100])
temps_f = c_to_f(temps_c)
back = f_to_c(temps_f)
fib10 = fib(10)
fib_seq = np.array([fib(i) for i in range(1, 11)])
