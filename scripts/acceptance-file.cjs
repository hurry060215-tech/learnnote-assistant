const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

function assertFileIdentity(file, stat, io) {
  const named = io.lstatSync(file, { bigint: true });
  assert(named.isFile() && named.dev === stat.dev && named.ino === stat.ino,
    'Acceptance file path changed or is not a regular file');
  const canonical = io.realpathSync(file);
  const samePath = process.platform === 'win32'
    ? canonical.toLowerCase() === file.toLowerCase()
    : canonical === file;
  assert(samePath, 'Acceptance file path must not traverse links');
}

function withAcceptanceFile(file, use, io = fs) {
  file = path.resolve(file);
  const { O_RDONLY, O_NOFOLLOW = 0, O_NONBLOCK = 0 } = fs.constants;
  const fd = io.openSync(file, O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
  try {
    const stat = io.fstatSync(fd, { bigint: true });
    if (stat.isDirectory()) return undefined;
    assert(stat.isFile() && stat.nlink === 1n, 'Expected a regular, single-link acceptance file');
    assertFileIdentity(file, stat, io);
    const result = use(fd, stat);
    const after = io.fstatSync(fd, { bigint: true });
    assert(after.nlink === 1n, 'Expected a single-link acceptance file');
    if (after.size !== stat.size || after.mtimeNs !== stat.mtimeNs || after.ctimeNs !== stat.ctimeNs) {
      throw Object.assign(new Error('Acceptance file changed while reading'), { code: 'EAGAIN' });
    }
    assertFileIdentity(file, after, io);
    return result;
  } finally {
    io.closeSync(fd);
  }
}

function readExpectedBytes(fd, size) {
  const buffer = Buffer.alloc(size + 1);
  let length = 0;
  while (length < buffer.length) {
    const count = fs.readSync(fd, buffer, length, buffer.length - length, null);
    if (!count) break;
    length += count;
  }
  assert.equal(length, size, 'Saved file changed byte length during verification');
  return buffer.subarray(0, size);
}

module.exports = { withAcceptanceFile, readExpectedBytes };
