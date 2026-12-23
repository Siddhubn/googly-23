# googly-23 Python (alpha)

Local mutually authenticated TLS messaging with explicit pairing and manual
endpoints. This development alpha is not ready for production deployment.

```python
from googly_23 import Mesh

async def run():
    async with Mesh("./private-profile") as mesh:
        print(mesh.export_invitation(), mesh.port)
        # After bilateral pairing and grants:
        # await mesh.send(peer_id, {"hello": "world"}, endpoint=("127.0.0.1", port))
```

Use `googly-23 --help` for local profile commands. Verify the full fingerprint
out of band before pairing. Stop running peers before editing their profiles.
See the repository status and limitations for incomplete features.

The published package prerelease predates the source-only DNS-SD implementation.
Check the repository status before relying on discovery.
