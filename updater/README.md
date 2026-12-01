# JgodFly 程序更新

主界面右上角按钮只更新程序文件。`source.json` 指向公开仓库 `jingshen2025-netizen/JgodFly-updates`。按钮通过 GitHub Releases API 检查 `latest`，下载附件 `JgodFly-update.zip`。版本标签用 `v2.0.5.2` 这类纯数字点分格式。要求 GitHub 附件提供 `sha256:` digest，下载后逐文件核对清单哈希。

程序发布脚本：`python audit-tools/build-update-release.py --version 2.0.5.3 --runtime-root D:\Game\FF`。`--runtime-root` 指向已准备好新程序文件的运行目录；省略时沿用仓库根目录。首次建立当前安装基线时加 `--install-baseline`；以后制作新版本时不加。产物位于 `updater/build/JgodFly-update.zip`，发布时把它作为同版本 Release 附件上传。每版发布的是约 70 MB 的程序快照，不包含缓存、登录状态、角色配置或本机维护说明 `README_LOCAL.md`。新电脑首次安装还需运行 `python audit-tools/build-first-install.py`，并把生成的 `JgodFly-first-install.zip` 作为同版本的第二个附件发布。该包补有 `updater/installed-manifest.json` 版本基线；首次安装用这个包，以后由首页“更新”按钮下载 `JgodFly-update.zip`。

安装器只处理旧版 `installed-manifest.json` 登记的文件与新版清单中的程序文件；删除只针对旧版登记而新版缺失的程序文件。`profiles`、`logs`、`配置`、`怪物库`、`audit-tools`、`safety-monitor/templates`、`safety-monitor/auto-close-settings.json`、`web/safety-bridge-config.js` 和 `updater/status.json` 都是受保护的本地内容。根目录的 `JgodFly.exe` 文件名应保持稳定，以免桌面快捷方式失效。

更新时先下载并校验 ZIP，之后关闭助手、等待监测器退出、备份旧程序文件、安装新文件。失败时恢复备份并重新启动旧程序。`v2.0.5.2` 已在线发布；本地模拟已测试文件新增、删除、目录调整、失败回退和本地数据保留。
