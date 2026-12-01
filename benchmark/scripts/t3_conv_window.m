% Tier 3 - windowed-sinc FIR low-pass designed by formula, then applied by convolution.
% Also a 3x3 smoothing kernel on a small "image".
% Traps: conv 'full' vs 'same', conv2 'same', windows written as formulas, logical masks.
M = 21;
m = 0:M-1;
w_hann = 0.5 - 0.5*cos(2*pi*m/(M-1));
w_hamm = 0.54 - 0.46*cos(2*pi*m/(M-1));
fc = 0.2;
mc = m - (M-1)/2;
h_ideal = 2*fc*ones(1, M);
nz = mc ~= 0;
h_ideal(nz) = sin(2*pi*fc*mc(nz)) ./ (pi*mc(nz));
h = h_ideal .* w_hamm;
h = h / sum(h);
x = [zeros(1, 10) ones(1, 30) zeros(1, 10)];
y_full = conv(x, h);
y_same = conv(x, h, 'same');
energy = sum(h.^2);
kern = [1 2 1; 2 4 2; 1 2 1] / 16;
img = magic(6);
smoothed = conv2(img, kern, 'same');
