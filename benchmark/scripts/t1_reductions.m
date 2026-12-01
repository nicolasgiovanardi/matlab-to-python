% Tier 1 - reductions along dimensions: daily readings of three temperature sensors.
% Rows are days, columns are sensors.
% Traps: default dimension of mean/sum/max, index outputs of max/min (1-based), std uses N-1.
T = [21.5 19.8 22.1;
     22.0 20.1 22.9;
     23.4 21.0 23.5;
     22.8 20.7 23.0;
     21.9 19.9 22.4;
     20.5 19.0 21.6];
col_mean = mean(T);
row_mean = mean(T, 2);
total = sum(T(:));
running = cumsum(T);
day_prod = prod(T(1:2, :), 2);
[peak, peak_day] = max(T);
[low, low_sensor] = min(T, [], 2);
overall_max = max(T(:));
spread = max(T) - min(T);
sd = std(T);
med = median(T);
anomaly = T - repmat(col_mean, size(T, 1), 1);
