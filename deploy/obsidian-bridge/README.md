# Literature Radar Bridge

This is the first-party Obsidian desktop plugin (version 0.2.6, Obsidian
1.13.1 or newer). From the source checkout, install it into a Vault that
already contains a `.obsidian` directory:

```sh
python3 deploy/obsidian-bridge/install.py --vault /path/to/MyVault
```

Enable **Literature Radar Bridge** in Obsidian Community plugins. The
installer does not change the enabled-plugins list, other plugins, or user
notes. If the Bridge already exists, pass `--upgrade`; the installer first
backs up its directory under `.obsidian/literature-radar-backups/` and
preserves private `data.json` and `outbox.json`. The release ZIP contains `manifest.json`, `main.js` and `styles.css`. For manual installation, extract them to `.obsidian/plugins/literature-radar-bridge/` in the selected Vault and keep your existing settings and outbox.

## Topics and Weekly

Weekly stores one editable card per delivery identity. Topics groups shortcuts by research topic and priority. Open a ↗ entry to read or review the Weekly original. A `.lrref` file contains the target path, ID and display title. The Bridge validates the destination before opening it. The Markdown topic index also works without the Bridge. Bootstrap stays separate.

The next delivery refreshes the topic indexes, shortcuts and Dashboard links. Legacy cards remain readable at their original paths. The upgrade does not move or reconstruct older cards. Keep the delivery manifest with the Vault when backing up.

## Optional Folder Limit

Use this integration in a Vault where you want Folder Limit to apply **only** to the Literature Radar delivery tree. The stock plugin filters the entire Vault before Bridge sorting in some load orders. The adapter changes that plugin's behavior for this Vault. If you need its original behavior elsewhere in the same Vault, leave it disabled here or use a dedicated Vault.

1. Install [Folder Limit 1.0.7](https://github.com/Naggischnulu/obsidian-folder-limit/releases/tag/1.0.7) from Community plugins. Leave it disabled and close the selected Vault.
2. From this directory, or beside the separately downloaded release script, run the compatibility check and then apply it.

```sh
python3 adapt_folder_limit.py --vault "/path/to/MyVault" --check
python3 adapt_folder_limit.py --vault "/path/to/MyVault"
```

3. Reopen the Vault and enable Literature Radar Bridge and Folder Limit. Use the folder button or **Show all files** and **Show less files** in the context menu. The default is **8**. Existing limits are preserved. Change **File limit** in Folder Limit settings.

Only the two verified upstream 1.0.7 builds are accepted. The script backs up the original `main.js`, prints the backup path and replaces this file atomically. Your settings and other plugins are untouched. To undo, close the Vault and copy that backup back to `.obsidian/plugins/folder-limit/main.js`. Updating Folder Limit can overwrite the integration. Disable it until compatibility is verified again. Without Folder Limit, date sorting and Topics remain available, with all items visible.

The folder controls use the desktop file explorer’s internal sorting hook, verified with Obsidian 1.16.2. The Bridge keeps the native view if the hook or the delivery marker is absent. Disabling it restores the original list.

This first-party Obsidian plugin listens only to Literature Radar cards under
`Bootstrap/<topic>/<BOOTSTRAP_SEED|HIGH|MEDIUM|LOW>/`, historical
`Weekly/<topic>/<HIGH|MEDIUM|LOW>/`, and dated
`Weekly/<delivery-date>/<topic>/<HIGH|MEDIUM|LOW>/`.
It writes an append-only event list to its hidden `outbox.json`. The private
`literature-radar feedback sync-outbox` CLI validates paper identity and imports
events into Topic-scoped Feedback JSON. The plugin never accesses the database,
API credentials, or Attention Memory.

Set the local Topic configuration folder in the plugin settings after selecting
the Vault in Obsidian. The optional `LITERATURE_RADAR_CONFIG_ROOT` environment
variable provides an initial value. No machine path is bundled into the plugin.
The plugin renders its own four feedback buttons; Meta Bind and other
third-party Obsidian plugins are not required.
On Literature Radar cards, the Bridge shows the six reading Properties by
default. Use the **Toggle full card Properties** command to inspect every
internal YAML field. Other notes and the global Obsidian setting are unaffected.
