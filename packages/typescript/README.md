# googly-23 (alpha)
Local, mutually authenticated TLS messaging for Node. This alpha supports explicit
invitation pairing, manual endpoints, message acknowledgements and request/reply.
See the repository for current security limitations and interoperability tests.
No external services are contacted by the runtime.

```js
import { Mesh } from "googly-23";
const mesh = await Mesh.create({ directory: "./private-profile" });
await mesh.start();
console.log(mesh.exportInvitation(), mesh.port);
await mesh.close();
```

Pair only after independently verifying the full certificate fingerprint.
Use `googly-23 --help` for local profile commands. Profiles must be private.

The published package prerelease predates the source-only DNS-SD implementation.
Check the repository status before relying on discovery.
