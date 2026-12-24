## Workflow: File I/O

- Export scene: `export --out diagram.excalidraw` (no `--out` → JSON to stdout)
- Import scene: `import diagram.excalidraw` (append) or `import diagram.excalidraw --replace`
- Image: `screenshot --out diagram.png` / `screenshot --format svg --out diagram.svg` (headless; SVGs embed their fonts)
- Editable PNG: `screenshot --out diagram.excalidraw.png --embed-scene` (PNG only, off by default; MCP: `embedScene: true`). `import diagram.excalidraw.png` or `render diagram.excalidraw.png --out preview.png` reads the embedded scene.
- Offline: `render diagram.excalidraw --out diagram.png` renders a saved file without the canvas server (CI-friendly, same flags as `screenshot`)
- Share link, only on the user's word: `share` encrypts the scene and returns a shareable excalidraw.com URL (or a self-hosted instance when `EXCALIDRAW_SHARE_UPLOAD_URL` / `EXCALIDRAW_SHARE_BASE_URL` are set)

MCP file paths are restricted to `EXCALIDRAW_EXPORT_DIR`, with symlinks resolved and broken symlinks refused. Scene export accepts `.excalidraw`, `.json` and `.md`; import also accepts embedded-scene `.png`; image export accepts `.png` or `.svg` matching the format. CLI file I/O is unrestricted by this setting.

This is how diagrams live in a repo: commit the `.excalidraw` file, and re-`import` + edit + `export` it when the architecture changes.

### Obsidian vaults: use `.excalidraw.md`

Check the destination before writing: if any ancestor directory contains `.obsidian/`, it is an Obsidian vault. A raw `.excalidraw` file there opens in the Excalidraw plugin only in **compatibility mode** ("Convert to new format" warning), gets no block references or vault-wide search, and default Obsidian Sync skips non-`.md` files. Give the export a `.excalidraw.md` extension and the CLI writes the plugin's native format automatically:

```bash
excalidraw-canvas export --out "$VAULT/diagrams/system-map.excalidraw.md"   # .md → Obsidian format (or force with --format obsidian)
excalidraw-canvas import "$VAULT/diagrams/system-map.excalidraw.md" --replace  # reads both plain and compressed Drawing blocks
```

Round-trips are safe: text-element block references follow the plugin's own id rules, so re-importing, editing, and re-exporting the same file keeps links from other notes intact.
