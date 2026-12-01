% Tier 4 - local functions with several outputs: statistics, unit conversion, recursion.
% Traps: functions defined at the end of the script, [a, b] = f(x) -> tuples, std with N-1.
data = [12.5 15.1 9.8 22.4 18.0 13.3 16.7];
[mu, sigma] = mean_std(data);
[lo, hi, width] = range_info(data);
z = zscore_local(data);
temps_c = [-40 0 37 100];
temps_f = c_to_f(temps_c);
back = f_to_c(temps_f);
fib10 = fib(10);
fib_seq = arrayfun(@fib, 1:10);

function [m, s] = mean_std(x)
  m = mean(x);
  s = std(x);
end

function [lo, hi, w] = range_info(x)
  lo = min(x);
  hi = max(x);
  w = hi - lo;
end

function z = zscore_local(x)
  [m, s] = mean_std(x);
  z = (x - m) / s;
end

function f = c_to_f(c)
  f = c * 9/5 + 32;
end

function c = f_to_c(f)
  c = (f - 32) * 5/9;
end

function y = fib(n)
  if n <= 2
    y = 1;
  else
    y = fib(n-1) + fib(n-2);
  end
end
