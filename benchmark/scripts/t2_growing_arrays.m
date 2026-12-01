% Tier 2 - arrays that grow and shrink inside loops: collecting local peaks of a sequence.
% Traps: x(end+1) = ..., [x k], deleting elements while iterating, loop variable values after the loop.
s = [1 3 2 5 4 6 2 8 7 3 9 1];
peaks = [];
peak_idx = [];
for k = 2:numel(s)-1
  if s(k) > s(k-1) && s(k) > s(k+1)
    peaks(end+1) = s(k);
    peak_idx = [peak_idx k];
  end
end
filtered = s;
k2 = 1;
while k2 <= numel(filtered)
  if mod(filtered(k2), 3) == 0
    filtered(k2) = [];
  else
    k2 = k2 + 1;
  end
end
squares = zeros(1, 0);
for n = 1:6
  squares = [squares, n^2];
end
M = [];
for r = 1:3
  M = [M; r, r^2, r^3];
end
n_peaks = numel(peaks);
