% Tier 4 - control flow: Newton's method with while/break, switch on strings, Collatz iteration.
% Traps: while true + break, switch with a cell-array case, otherwise -> NaN, logical || short-circuit.
f = @(x) x.^3 - 2*x - 5;
df = @(x) 3*x.^2 - 2;
x = 2;
iter = 0;
tol = 1e-12;
while true
  step = f(x) / df(x);
  x = x - step;
  iter = iter + 1;
  if abs(step) < tol || iter >= 50
    break;
  end
end
root = x;
units = {'mm', 'cm', 'm', 'km', 'in'};
lengths_m = zeros(1, numel(units));
for i = 1:numel(units)
  switch units{i}
    case 'mm'
      scale = 1e-3;
    case 'cm'
      scale = 1e-2;
    case {'m', 'meter'}
      scale = 1;
    case 'km'
      scale = 1e3;
    otherwise
      scale = NaN;
  end
  lengths_m(i) = 5 * scale;
end
collatz = 27;
steps = 0;
while collatz ~= 1
  if mod(collatz, 2) == 0
    collatz = collatz / 2;
  else
    collatz = 3*collatz + 1;
  end
  steps = steps + 1;
end
