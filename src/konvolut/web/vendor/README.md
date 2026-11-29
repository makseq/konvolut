# Vendored libraries

The page has no build step and loads nothing from the network: these files are served by the map
server as they are. The page imports them only through `js/lib.js`.

| File | Package | Version | Taken from the npm tarball | Licence |
|---|---|---|---|---|
| `preact.js` | preact | 11.2.0 | `dist/preact.mjs` | MIT, `LICENSE-preact` |
| `preact-hooks.js` | preact | 11.2.0 | `hooks/dist/hooks.mjs` | MIT, `LICENSE-preact` |
| `htm.js` | htm | 3.1.1 | `dist/htm.mjs` | Apache 2.0, `LICENSE-htm` |

The files are unchanged except for two edits: the `sourceMappingURL` comments are removed (the source
maps are not vendored), and in `preact-hooks.js` the import `from"preact"` is changed to
`from"./preact.js"`, so that the browser resolves it without an import map.

Integrity of the tarballs as published on the npm registry:

- preact-11.2.0.tgz `sha512-/HfHI/7N84e6GrWBJ3J280z3mLaRJiDcSvj/A+y/4AbLnND/1UlGHe1sR6oYuTGwId0nP7dqDU9OnLxMPZ7xBg==`
- htm-3.1.1.tgz `sha512-983Vyg8NwUE7JkZ6NmOqpCZ+sh1bKv2iYTlUkzlWmA5JD2acKoxd4KVxbMmxX/85mtfdnDmTFoNKcg5DGAvxNQ==`

To update: download the new tarball, check its integrity against the registry, copy the same three
files and the licences, and update this table.
