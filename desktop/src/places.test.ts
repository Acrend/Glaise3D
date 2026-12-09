import assert from 'node:assert/strict';
import { test } from 'node:test';
import { demoLibrary, programName, type System } from './places.js';

const linux: System = { platform: 'linux', env: {}, home: '/home/ada', cwd: '/tmp' };
const windows: System = {
  platform: 'win32',
  env: { LOCALAPPDATA: 'C:\\Users\\Ada L\\AppData\\Local' },
  home: 'C:\\Users\\Ada L',
  cwd: 'C:\\Windows'
};

test('the demo keeps a library of its own in the data folder of the user', () => {
  assert.equal(demoLibrary(linux), '/home/ada/.local/share/glaise3d-demo');
  assert.equal(demoLibrary({ ...linux, env: { XDG_DATA_HOME: '/data' } }), '/data/glaise3d-demo');
  assert.equal(demoLibrary(windows), 'C:\\Users\\Ada L\\AppData\\Local\\Glaise3D-demo');
  assert.equal(
    demoLibrary({ ...windows, env: {} }),
    'C:\\Users\\Ada L\\AppData\\Local\\Glaise3D-demo'
  );
});

test('GLAISE_DATA_DIR chooses the library, from the folder the application started in', () => {
  assert.equal(demoLibrary({ ...linux, env: { GLAISE_DATA_DIR: '/mnt/big' } }), '/mnt/big');
  assert.equal(demoLibrary({ ...linux, env: { GLAISE_DATA_DIR: 'here' } }), '/tmp/here');
  assert.equal(demoLibrary({ ...windows, env: { GLAISE_DATA_DIR: 'D:\\g' } }), 'D:\\g');
});

test('a program is an .exe on Windows only', () => {
  assert.equal(programName('glaise', 'win32'), 'glaise.exe');
  assert.equal(programName('glaise', 'linux'), 'glaise');
});
