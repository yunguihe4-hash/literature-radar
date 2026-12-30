# Obsidian 阅读与反馈

Literature Radar Bridge 0.2.6 是第一方插件，最低要求 Obsidian desktop 1.13.1。它读取由 Literature Radar 管理的 Bootstrap 和 Weekly 卡片，在 `literature-radar-feedback` 代码块中提供四个按钮，并根据卡片的 YAML Properties 更新 Dashboard。无需安装 Meta Bind、Metadata Visuals 或 Dataview；如果用户自行安装这些插件，它们也不是 Core 或 Bridge 的依赖。

**按日期或主题打开同一张卡片。** Weekly 按交付日期排列，Topics 按主题和等级汇总。点击带 ↗ 的引用会打开对应的 Weekly 原卡片，评价和笔记只保留一份。未启用 Bridge 时也可使用 `Topics/<topic>/index.md`。交付时自动刷新索引，标注此前撤回的推荐和历史重复版本。升级会保留旧路径，不会自动搬动历史卡片。

**目录折叠可选。** Bridge 按日期和发表时间倒序排列，兼容旧卡片。完成 [Folder Limit 1.0.7 适配](#目录折叠设置)后，每个受管目录默认显示最新 **8 项**。点击右侧按钮或右键选择 Show all files、Show less files 即可独立展开和收起。搜索覆盖折叠项。不安装 Folder Limit 时显示全部条目。

先使用 `literature-radar obsidian setup` 绑定自己的 Vault，并将绑定文件放在 Topic 配置根目录的 `obsidian.json`。已有 Vault 只使用 `Literature-Radar/` 命名空间。安装脚本只写所选 Vault 的 `.obsidian/plugins/literature-radar-bridge/`：

```sh
python3 deploy/obsidian-bridge/install.py --vault /path/to/MyVault
```

已有 Bridge 的升级使用 `--upgrade`，脚本先备份旧插件目录，并保留插件自己的 `data.json` 和 `outbox.json`。它不修改其他插件，也不会替用户在 Obsidian 中启用插件；安装后请在 **设置 → Community plugins** 中手动启用。

Bootstrap 种子卡片使用 `Bootstrap/<topic>/BOOTSTRAP_SEED/`；新 Weekly 卡片使用 `Weekly/YYYY-MM-DD/<topic>/<HIGH|MEDIUM|LOW>/`。Bridge 继续识别旧的 `Weekly/<topic>/<tier>/` 路径。首次生成的卡片可用 `obsidian deliver --binding-file BINDING.json --cards-dir CARDS目录 --section Bootstrap` 复制到 Vault。程序保留人工评价和笔记区，对已有卡片更新前创建备份；没有所有权标记的冲突文件不会被覆盖。

按钮选择“很重要 / 有用 / 一般 / 没用”后，Bridge 设置 `feedback_decision`、`review_status` 和待同步状态，并向隐藏 Outbox 追加事件。正式反馈导入：

```sh
literature-radar feedback sync-outbox \
  --binding-file /path/to/private/config/obsidian.json \
  --config-dir /path/to/private/config/topic-a \
  --config-dir /path/to/private/config/topic-b \
  --database /path/to/private/radar.sqlite3
```

同步核对 Topic、论文 ID、DOI、paper key 和卡片路径。重复事件幂等，改变评价会写入历史。未评价卡片仍为 PENDING；有问题的卡片会显示异常状态。用户可用 `feedback summary --config-dir TOPIC_DIR` 和 `attention training-status --config-dir TOPIC_DIR` 查看各 Topic 的状态。种子只有经过人工评价才进入反馈；每 30 篇不同论文的真实反馈形成一个训练批次，模型激活仍有质量门槛。

## 目录折叠设置

原版 Folder Limit 会在整个 Vault 中限制显示数量，加载顺序还可能影响日期排序。以下适配仅适用于希望把 Folder Limit 限制在 Literature Radar 受管目录中的用户。若其他目录也需要原版功能，建议使用独立 Vault。

1. 在社区插件中安装 [Folder Limit 1.0.7](https://github.com/Naggischnulu/obsidian-folder-limit/releases/tag/1.0.7)，暂不启用，关闭目标 Vault。
2. 在源码的 `deploy/obsidian-bridge/` 或单独下载的发行脚本所在目录执行以下命令。

```sh
python3 adapt_folder_limit.py --vault "/path/to/MyVault" --check
python3 adapt_folder_limit.py --vault "/path/to/MyVault"
```

3. 重新打开 Vault 并启用 Bridge 和 Folder Limit。已有数量设置会保留，可在 Folder Limit 设置的 File limit 中修改。

工具只接受校验通过的两个 1.0.7 原始构建。它会备份 Folder Limit 的 main.js 并打印备份路径，随后原子替换该文件。恢复时关闭 Vault，把备份文件复制回 `.obsidian/plugins/folder-limit/main.js`。更新 Folder Limit 可能覆盖适配，重新验证兼容性前请先停用。
