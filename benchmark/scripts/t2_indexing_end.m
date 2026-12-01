% Tier 2 - 1-based indexing, end, ranges and strides on a signal buffer.
% Traps: x(end-1), x(2:2:end), x(end:-1:1), deleting a column, sub2ind, magic().
x = 10:10:200;
first = x(1);
last = x(end);
second_last = x(end-1);
middle = x(5:9);
evens = x(2:2:end);
reversed = x(end:-1:1);
tail3 = x(end-2:end);
M = magic(5);
corner = M(1:2, end-1:end);
row3 = M(3, :);
col_last = M(:, end);
diag_vals = M(sub2ind(size(M), 1:5, 1:5));
M2 = M;
M2(2, :) = 0;
M2(:, 1) = [];
idx = numel(x) - 3;
