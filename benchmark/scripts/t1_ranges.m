% Tier 1 - building vectors and matrices: linspace, colon ranges, zeros/ones/eye, repmat.
% Traps: inclusive end of a:s:b, negative steps, empty ranges, size outputs.
t = linspace(0, 1, 11);
k = 0:0.25:2;
n_down = 10:-3:-5;
Z = zeros(2, 3);
O = ones(3, 2) * 7;
I = eye(4);
R = repmat([1 2; 3 4], 2, 3);
grid_x = repmat(t(1:4), 3, 1);
lenk = length(k);
numel_R = numel(R);
[nr, nc] = size(R);
empty_range = 5:1;
y = 3*t.^2 - 2*t + 1;
