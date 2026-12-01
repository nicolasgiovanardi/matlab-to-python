% Tier 2 - logical indexing and find: thresholding a measurement series.
% Traps: find returns 1-based indices, find(...,n,'last'), [r,c]=find and A(mask) use column-major order.
v = [3 -1 4 1 -5 9 2 -6 5 3 5 -8];
pos_mask = v > 0;
pos = v(pos_mask);
n_neg = sum(v < 0);
idx_big = find(v > 4);
first_neg = find(v < 0, 1);
last_two_neg = find(v < 0, 2, 'last');
clipped = v;
clipped(clipped < -2) = -2;
A = [1 0 3; 0 5 0; 7 0 9];
[r, c] = find(A);
lin = find(A > 2);
vals = A(A > 2);
any_neg = any(v < 0);
all_small = all(abs(v) < 10);
count_between = nnz(v >= 2 & v <= 5);
