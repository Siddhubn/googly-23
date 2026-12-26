import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {SourceRateLimiter} from '../dist/admission.js';

test('source admission follows shared defaults and bounds memory',()=>{
  const defaults=JSON.parse(readFileSync(new URL('../../../protocol/test-vectors/config-defaults.json',import.meta.url)));
  const limiter=new SourceRateLimiter(defaults.source_connections_per_second,
    defaults.source_connection_burst,defaults.max_tracked_sources);
  for(let i=0;i<128;i++)assert.equal(limiter.allow('10.0.0.1',0),true);
  assert.equal(limiter.allow('10.0.0.1',0),false);
  assert.equal(limiter.allow('10.0.0.2',0),true);
  assert.equal(limiter.allow('10.0.0.1',1/64),true);
  assert.equal(limiter.allow('10.0.0.1',1/64),false);
  for(let i=0;i<300;i++)limiter.allow(`10.0.1.${i}`,1);
  assert.equal(limiter.sources.size,256);
  limiter.clear();
  assert.equal(limiter.sources.size,0);
});
