% Tier 2 - column-major memory layout: reshape, (:), linear indexing, permute.
% Traps: every one of these silently gives different numbers with row-major (C-order) numpy.
A = reshape(1:12, 3, 4);
B = reshape(A, 2, 6);
a_col = A(:);
a_row = A(:)';
lin7 = A(7);
A(5) = -1;
C = reshape(A', 1, []);
D = permute(reshape(1:24, 2, 3, 4), [2 1 3]);
d_slice = D(:, :, 2);
S = sum(reshape(1:12, 4, 3));
blocks = reshape(1:16, 4, 4);
block_means = mean(reshape(blocks, 2, []), 1);
