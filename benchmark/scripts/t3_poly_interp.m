% Tier 3 - sensor calibration curve: polynomial fit, linear interpolation, numerical integration.
% Voltage v (V) against measured temperature T (degC).
% Traps: polyfit/polyval coefficient order, interp1 -> np.interp, trapz(x, y) argument order.
v = [0.0 0.5 1.0 1.5 2.0 2.5 3.0 3.5 4.0];
T = [20.1 24.9 31.2 38.8 47.9 58.1 70.2 83.8 99.1];
p1 = polyfit(v, T, 1);
p2 = polyfit(v, T, 2);
vq = 0:0.25:4;
T_fit = polyval(p2, vq);
T_lin = interp1(v, T, vq);
T_at = interp1(v, T, [0.75 2.2 3.9]);
resid = T - polyval(p2, v);
sse = sum(resid.^2);
area = trapz(v, T);
area_fit = trapz(vq, T_fit);
dTdv = diff(T) ./ diff(v);
ppd = polyder(p2);
roots_q = roots([1 -3 2]);
