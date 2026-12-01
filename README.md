# JgodFly 开发资料

这里保存 JgodFly 当前可编辑的界面、本地监测、更新器、资源和构建/补丁脚本。运行程序和完整首次安装包在 [Releases](https://github.com/jingshen2025-netizen/JgodFly-updates/releases)。仓库根目录不保存账号、角色配置、浏览器缓存、日志、怪物截图或用户验证模板。

## 在另一台电脑继续开发

1. 下载最新 Release 中的 `JgodFly-first-install.zip`，校验该 Release 标出的 SHA-256，解压到一个全新运行目录，运行 `JgodFly.exe` 确认能打开。
2. 另外克隆本仓库的 **`main` 分支**到独立的源码目录：`git clone https://github.com/jingshen2025-netizen/JgodFly-updates.git`。不要把 `.git` 目录直接放进运行目录。
3. 将源码目录中的 `web/`、`assets/`、`licenses/` 及需修改的监测脚本与运行目录对应文件进行比较后同步。调试时不要覆盖运行目录的 `profiles/`、`logs/`、`配置/`、`怪物库/`、`safety-monitor/templates/`、`web/safety-bridge-config.js` 或 `updater/installed-manifest.json`。
4. 改 `web/` 可在运行目录替换对应静态资源并重启相关窗口。改 `safety-monitor/*.py` 后，须重新构建 `JgodFly.VisualMonitor.exe` 才会影响普通启动；运行版的 EXE 不会自动执行源码目录中的 Python。改 `JgodFlyLauncher.cs` 或原生内嵌内容，需要单独重新构建/核验对应 EXE。
5. 测试通过后提交源码到 `main`。要让已有用户点击“更新”得到变化，还要从**已放入所有新构建文件的运行目录**生成更高版本的 `JgodFly-update.zip`，发布一个新 GitHub Release。单纯 `git push` 不会触发软件内更新。

`v2.0.5.3` 汇总了国内服/国际服验证监测、报警截图、空血保护、多角色总控操作修复，以及怪物模板自动裁边和区别字设置。完整的 AI 更新步骤及校验值见 [`docs/AI更新指南_2.0.5.3.txt`](docs/AI更新指南_2.0.5.3.txt)。已有安装优先使用首页右上角“更新”。

旧 `v2.0.5.2` 标签的 `Source code (zip)` 不包含后来提交的开发资料。继续开发请克隆 `main`，或使用新版本标签的源码；首次安装仍需 Release 中的 EXE 安装包。

## 目录

| 路径 | 内容 |
| --- | --- |
| `web/` | 首页、角色控制台、多角色总控、主题与更新按钮的界面文件 |
| `safety-monitor/` | 本地视觉监测、窗口配对、定时关闭、怪物库元数据、更新器及测试 |
| `audit-tools/` | 启动器源码、原生补丁及发布包生成脚本；部分一次性诊断脚本仅供参考 |
| `assets/`、`licenses/` | 运行资源与许可证文本 |
| `updater/` | 发布仓库配置与更新说明 |

## 核心限制

原工具核心 `JgodFly.Core.exe` 的完整原始工程**不在本仓库，也未在本机找到**。这里有围绕已编译 EXE 的修改脚本和当前可编辑界面，但不能把它当成完整原生源码。`audit-tools/brand-native.py` 等脚本依赖特定旧版二进制或固定哈希，不应未经核对就对新版本运行。`README_LOCAL.md` 和本地审计报告刻意不公开。

## 测试与发布

Python 监测源码的常见依赖见 `requirements-dev.txt`。在 Windows 开发环境中可运行：

```powershell
python -m pip install -r requirements-dev.txt
python -m unittest discover -s safety-monitor -p 'test_*.py'
```

发布流程见 [`updater/README.md`](updater/README.md)。`audit-tools/build-update-release.py --runtime-root <运行目录> --version <版本号>` 从独立运行目录生成程序更新快照，`audit-tools/build-first-install.py` 在快照上补首次安装基线。生成前应确认运行目录里已放入刚构建的新 EXE 与网页资源，并对产物检查路径、SHA-256、隐私排除项和版本号。原有本地数据不会通过更新包同步。
