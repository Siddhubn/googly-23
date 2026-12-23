import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile, symlink } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { readFile } from 'node:fs/promises';
import { buildManifest, canonicalJson, manifestDigest, validateManifest, validatePath } from '../dist/index.js';

const root = new URL('../../../', import.meta.url);
const fixture = JSON.parse(await readFile(new URL('protocol/test-vectors/files.json', root), 'utf8'));
test('shared manifest canonicalization vector', () => {
  assert.equal(canonicalJson(fixture.manifest).toString('hex'), fixture.canonical_hex);
  assert.equal(manifestDigest(fixture.manifest), fixture.sha256);
  validateManifest(fixture.manifest);
});
test('builds zero, unicode and chunked files', async () => {
  const dir=await mkdtemp(join(tmpdir(),'g23-files-'));
  await mkdir(join(dir,'folder')); await writeFile(join(dir,'zero.txt'),Buffer.alloc(0));
  await writeFile(join(dir,'folder','ನಮಸ್ಕಾರ.txt'),Buffer.concat([Buffer.alloc(65536,120),Buffer.from('y')]));
  const manifest=await buildManifest(dir);
  assert.deepEqual(manifest.entries.map(e=>e.path),['folder','folder/ನಮಸ್ಕಾರ.txt','zero.txt']);
  assert.equal(manifest.entries[1].chunks.length,2); assert.deepEqual(manifest.entries[2].chunks,[]);
  validateManifest(manifest);
});
test('rejects unsafe paths, collisions and symlinks', async () => {
  for(const p of ['../x','/tmp/x','C:/x','a:b','a\\b','a//b','a/./b','a/CON.txt','bad. ','bad\u0085','bad\ud800','e\u0301.txt']) assert.throws(()=>validatePath(p));
  const dir=await mkdtemp(join(tmpdir(),'g23-files-'));
  await writeFile(join(dir,'Readme'),'a'); await writeFile(join(dir,'README'),'b');
  await assert.rejects(buildManifest(dir));
  const links=await mkdtemp(join(tmpdir(),'g23-links-')); await writeFile(join(links,'target'),'x');
  await symlink(join(links,'target'),join(links,'link')); await assert.rejects(buildManifest(links));
});
test('rejects malformed chunk geometry', () => {
  assert.throws(()=>validateManifest({version:1,entries:[{kind:'file',path:'x',size:1,sha256:'0'.repeat(64),chunks:[]}]}));
});
