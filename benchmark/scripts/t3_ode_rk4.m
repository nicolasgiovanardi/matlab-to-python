% Tier 3 - mass-spring-damper integrated with fixed-step RK4, compared against explicit Euler.
% Traps: column state vectors, anonymous function handles, state(:, i+1) indexing, zero crossings.
m = 1.0;
c = 0.4;
k = 4.0;
dt = 0.01;
t_end = 5;
nsteps = round(t_end / dt);
t = (0:nsteps) * dt;
f = @(s) [s(2); -(c*s(2) + k*s(1))/m];
state = zeros(2, nsteps+1);
state(:, 1) = [1; 0];
for i = 1:nsteps
  s = state(:, i);
  k1 = f(s);
  k2 = f(s + dt/2*k1);
  k3 = f(s + dt/2*k2);
  k4 = f(s + dt*k3);
  state(:, i+1) = s + dt/6*(k1 + 2*k2 + 2*k3 + k4);
end
pos = state(1, :);
euler = zeros(2, nsteps+1);
euler(:, 1) = [1; 0];
for i = 1:nsteps
  euler(:, i+1) = euler(:, i) + dt * f(euler(:, i));
end
energy = 0.5*m*state(2, :).^2 + 0.5*k*state(1, :).^2;
max_diff = max(abs(euler(1, :) - pos));
zero_cross = find(pos(1:end-1) > 0 & pos(2:end) <= 0);
