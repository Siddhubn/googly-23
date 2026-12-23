# GitHub Pages deployment

The static site lives in `docs/`. It uses local CSS, JavaScript and SVG assets
and needs no build step or external fonts.

1. In the GitHub repository, open Settings → Pages → Build and deployment.
2. Select **GitHub Actions** as the source.
3. Push the workflow and docs to the repository's default branch.
4. Open Actions → Deploy documentation and inspect the deployment URL.
   The workflow can also be run manually on the default branch.

The workflow deploys only from the default branch. The `github-pages`
environment can be protected with repository deployment rules. The expected
project URL for the proposed repository is
`https://siddhubn.github.io/googly-23/`. Confirm the actual URL in the
deployment output.

For local preview, run `python3 -m http.server --directory docs 8000` and open
`http://127.0.0.1:8000/`. Clipboard access requires a secure context such as
localhost or HTTPS.
