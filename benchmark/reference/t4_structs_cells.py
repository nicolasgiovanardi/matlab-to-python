import numpy as np

sensor = {'name': 'thermo_A'}
sensor['unit'] = 'degC'
sensor['readings'] = np.array([21.3, 21.7, 22.1])
sensor['meta'] = {'site': 'lab1'}
sensor['meta']['channel'] = 3
fleet = [{'id': 101}]
fleet[0]['gain'] = 1.02
fleet.append({'id': 102, 'gain': []})  # MATLAB fills the new element's other fields with []
fleet[1]['gain'] = 0.98
fleet.append({'id': 103, 'gain': []})
fleet[2]['gain'] = 1.10
gains = np.array([e['gain'] for e in fleet])
ids = np.array([e['id'] for e in fleet])
labels = ['alpha', 'beta', 'gamma']
lens = np.array([len(s) for s in labels])
upper_labels = [s.upper() for s in labels]
mixed = [1, 'two', np.array([3, 4, 5])]
n_mixed = len(mixed)
third = mixed[2]
sensor['mean_reading'] = np.mean(sensor['readings'])
fn = list(sensor.keys())
has_unit = 'unit' in sensor
