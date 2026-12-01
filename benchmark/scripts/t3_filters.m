% Tier 3 - IIR/FIR filtering of a noisy step (deterministic "noise" from two tones).
% Moving average, one-pole low-pass, and a 2nd-order Butterworth given by its coefficients.
% Traps: filter(b, a, x) -> scipy.signal.lfilter, 1-based find, logical masks on n.
fs = 100;
n = 0:99;
clean = double(n >= 20);
noise = 0.2*sin(2*pi*13*n/fs) + 0.1*cos(2*pi*37*n/fs);
x = clean + noise;
N = 5;
b_ma = ones(1, N) / N;
y_ma = filter(b_ma, 1, x);
alpha = 0.15;
y_lp = filter(alpha, [1, -(1 - alpha)], x);
b2 = [0.0675 0.1349 0.0675];
a2 = [1 -1.1430 0.4128];
y_bw = filter(b2, a2, x);
settle_idx = find(abs(y_lp - 1) < 0.05 & n >= 20, 1);
rms_err = sqrt(mean((y_bw(40:end) - 1).^2));
dc_gain = sum(b2) / sum(a2);
