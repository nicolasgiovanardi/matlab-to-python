import numpy as np

f = lambda x: x**3 - 2 * x - 5
df = lambda x: 3 * x**2 - 2
x = 2.0
iter_m = 0  # `iter` is a Python built-in
tol = 1e-12
while True:
    step = f(x) / df(x)
    x = x - step
    iter_m = iter_m + 1
    if abs(step) < tol or iter_m >= 50:
        break
root = x
units = ['mm', 'cm', 'm', 'km', 'in']
lengths_m = np.zeros(len(units))
for i in range(1, len(units) + 1):
    u = units[i - 1]
    if u == 'mm':
        scale = 1e-3
    elif u == 'cm':
        scale = 1e-2
    elif u in ('m', 'meter'):
        scale = 1
    elif u == 'km':
        scale = 1e3
    else:
        scale = np.nan
    lengths_m[i - 1] = 5 * scale
collatz = 27
steps = 0
while collatz != 1:
    if collatz % 2 == 0:
        collatz = collatz // 2
    else:
        collatz = 3 * collatz + 1
    steps += 1
