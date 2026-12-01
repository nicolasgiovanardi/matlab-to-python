% Tier 1 - matrix arithmetic: solve a small linear system and check the result.
% Traps: \ (solve), ' (transpose), * vs .*, a variable named like a Python keyword.
A = [4 -2 1; -2 4 -2; 1 -2 4];
b = [11; -16; 17];
x = A \ b;
r = A*x - b;
res_norm = norm(r);
Ainv = inv(A);
I3 = A * Ainv;
B = A';
C = A .* B;
D = A * B;
E = A.^2 ./ (1 + abs(A));
d = det(A);
tr = trace(A);
lambda = sort(eig(A));
cond_A = max(lambda) / min(lambda);
