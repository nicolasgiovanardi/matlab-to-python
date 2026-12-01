% Tier 3 - spectrum of a two-tone signal: FFT, one-sided magnitude, peak detection, inverse FFT.
% Traps: N/2+1 bins, doubling all but DC and Nyquist, 1-based peak bin, zero-padded fft(x, 512).
fs = 1000;
N = 256;
t = (0:N-1) / fs;
x = 1.5*sin(2*pi*125*t) + 0.5*sin(2*pi*250*t + pi/4);
X = fft(x);
mag = abs(X) / N;
half = mag(1:N/2+1);
half(2:end-1) = 2*half(2:end-1);
f = fs * (0:N/2) / N;
[pk, pk_bin] = max(half);
f_peak = f(pk_bin);
sorted_half = sort(half, 'descend');
second_amp = sorted_half(2);
x_rec = real(ifft(X));
recon_err = max(abs(x_rec - x));
X2 = fft(x, 512);
power_total = sum(abs(X).^2) / N;
