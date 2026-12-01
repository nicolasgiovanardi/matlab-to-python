import numpy as np

fs = 1000
N = 256
t = np.arange(N) / fs
x = 1.5 * np.sin(2 * np.pi * 125 * t) + 0.5 * np.sin(2 * np.pi * 250 * t + np.pi / 4)
X = np.fft.fft(x)
mag = np.abs(X) / N
half = mag[0:N // 2 + 1].copy()  # copy: editing a slice view would also change mag
half[1:-1] = 2 * half[1:-1]
f = fs * np.arange(N // 2 + 1) / N
pk, pk_bin = half.max(), half.argmax() + 1
f_peak = f[pk_bin - 1]
sorted_half = np.sort(half)[::-1]
second_amp = sorted_half[1]
x_rec = np.real(np.fft.ifft(X))
recon_err = np.max(np.abs(x_rec - x))
X2 = np.fft.fft(x, 512)
power_total = np.sum(np.abs(X) ** 2) / N
