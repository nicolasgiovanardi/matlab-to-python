% Tier 4 - structs, struct arrays and cell arrays: a small sensor registry.
% Traps: nested structs -> dicts, [fleet.gain] gathering, cellfun with 'UniformOutput', false, {} vs ().
sensor.name = 'thermo_A';
sensor.unit = 'degC';
sensor.readings = [21.3 21.7 22.1];
sensor.meta.site = 'lab1';
sensor.meta.channel = 3;
fleet(1).id = 101;
fleet(1).gain = 1.02;
fleet(2).id = 102;
fleet(2).gain = 0.98;
fleet(3).id = 103;
fleet(3).gain = 1.10;
gains = [fleet.gain];
ids = [fleet.id];
labels = {'alpha', 'beta', 'gamma'};
lens = cellfun(@length, labels);
upper_labels = cellfun(@upper, labels, 'UniformOutput', false);
mixed = {1, 'two', [3 4 5]};
n_mixed = numel(mixed);
third = mixed{3};
sensor.mean_reading = mean(sensor.readings);
fn = fieldnames(sensor);
has_unit = isfield(sensor, 'unit');
