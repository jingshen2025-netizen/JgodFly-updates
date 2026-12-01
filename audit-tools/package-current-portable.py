"""Snapshot a local installation for another PC, excluding identities and sessions."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'safety-monitor'))
from update_engine import read_manifest, program_path


START = r'''param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
function Has-WebView2 {
    $id = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    $paths = @("HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\$id",
               "HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\$id",
               "HKCU:\SOFTWARE\Microsoft\EdgeUpdate\Clients\$id")
    foreach ($path in $paths) {
        $value = (Get-ItemProperty -LiteralPath $path -ErrorAction SilentlyContinue).pv
        if ($value -and $value -ne '0.0.0.0') { return $true }
    }
    return $false
}
try {
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'This package requires 64-bit Windows.' }
    $root = Split-Path -Parent $PSScriptRoot
    $app = Join-Path $root 'JgodFly.exe'
    if (-not (Test-Path -LiteralPath $app)) { throw 'Extract the whole ZIP before starting.' }
    $available = Has-WebView2
    if ($CheckOnly) {
        Write-Host "Package check OK. WebView2 installed: $available. No installation or launch performed."
        exit 0
    }
    if (-not $available) {
        Write-Host 'Installing the bundled Microsoft WebView2 Runtime. Please wait...'
        $installer = Join-Path $PSScriptRoot 'MicrosoftEdgeWebView2RuntimeInstallerX64.exe'
        $signature = Get-AuthenticodeSignature -LiteralPath $installer
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') {
            throw 'Microsoft runtime signature check failed.'
        }
        $process = Start-Process -FilePath $installer -ArgumentList '/silent','/install' -Wait -PassThru
        if (-not (Has-WebView2)) {
            throw "WebView2 installation was not confirmed (exit code $($process.ExitCode)). Run the installer manually and retry."
        }
    }
    Start-Process -FilePath $app -WorkingDirectory $root
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
'''

CMD = r'''@echo off
cd /d "%~dp0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0runtime\Start-JgodFly.ps1"
if errorlevel 1 pause
'''

NOTE = r'''JgodFly 当前修改版便携包 · 2026-11-29

使用方法
1. 适用于 Windows 10/11 64 位电脑。把整个文件夹解压到可写目录，例如 D:\Game\JgodFly。
2. 第一次双击“首次启动.cmd”。缺少 WebView2 时，会使用随包附带的微软官方离线安装程序补齐。
3. 已有 WebView2 的电脑也可直接双击 JgodFly.exe。不要单独移动 EXE，必须保留整个目录。
4. 在新电脑重新激活工具、添加角色并登录游戏。此包不迁移原电脑的登录状态或激活授权。

包含内容
当前安装目录中的程序与前端修改，包括国内服/国际服分开的验证监测、验证报警截图、
相关暂停/关闭逻辑、空血监测、总控操作修复、怪物模板预处理界面。
保留当前怪物库、怪物分类、模板处理规则及原图备份；新电脑可继续使用或重新截图。
怪物选取仍受原生核心限制。“只检查红名 BOSS”的加速功能尚未实现。

隐私与个人设置
不包含浏览器缓存/Cookie、账号密码、角色配置、运行日志、验证报警截图、
原电脑窗口/进程绑定、本地桥接令牌、个人自动关闭计时。
新电脑首次运行会生成自己的配置和本地桥接连接。

版本与更新
公开版本基线为 2.0.5.2；本包是截至打包时的本地修改快照，不是新的 GitHub Release。
未来公共更新可能替换本地修改，请先保留这个压缩包。

微软组件
runtime/MicrosoftEdgeWebView2RuntimeInstallerX64.exe 为微软官方 Evergreen 离线安装程序。
下载入口：https://go.microsoft.com/fwlink/?LinkId=2124701
组件说明：https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution
无须另装 Python。游戏联网、账号授权与服务器可用性仍取决于新电脑环境。
'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build(root, installer, output):
    if output.exists():
        raise FileExistsError(output)
    files = {}
    for item in root.iterdir():
        if item.is_file() and (item.suffix.lower() == '.dll' or item.name in
                              {'JgodFly.exe', 'JgodFly.Core.exe', 'FlyffCaptureWorker.exe'}):
            files[item.name] = item.read_bytes()
    for directory in ('web', 'assets', 'licenses', '怪物库'):
        for item in (root/directory).rglob('*'):
            if item.is_file() and not item.is_symlink():
                name = item.relative_to(root).as_posix()
                if name != 'web/safety-bridge-config.js' and not any(
                        part.startswith('.') or part == '__pycache__' for part in item.relative_to(root).parts):
                    files[name] = item.read_bytes()
    for name in ('JgodFly.VisualMonitor.exe', 'pause-role.ps1', 'j-brand.ico',
                 'enable-monitor.cmd', 'disable-monitor.cmd', 'monitor-switch.ps1'):
        files['safety-monitor/'+name] = (root/'safety-monitor'/name).read_bytes()
    for item in (root/'safety-monitor'/'templates').rglob('*'):
        if item.is_file() and not item.is_symlink():
            files[item.relative_to(root).as_posix()] = item.read_bytes()
    for name in ('monster-library.json', 'monster-template-rules.json'):
        if (root/'配置'/name).is_file():
            files['配置/'+name] = (root/'配置'/name).read_bytes()
    for item in (root/'配置'/'monster-template-originals').glob('*.png'):
        files[item.relative_to(root).as_posix()] = item.read_bytes()
    files['updater/source.json'] = (root/'updater'/'source.json').read_bytes()
    baseline = json.loads((root/'updater'/'installed-manifest.json').read_bytes())['version']
    program_files = {}
    for name, data in files.items():
        try:
            program_path(name)
        except ValueError:
            continue
        program_files[name] = sha(data)
    manifest = {'schema': 1, 'version': baseline, 'files': program_files}
    manifest_data = (json.dumps(manifest, ensure_ascii=False, indent=2)+'\n').encode()
    read_manifest(manifest_data)
    files['update-manifest.json'] = manifest_data
    files['updater/installed-manifest.json'] = manifest_data
    files['runtime/MicrosoftEdgeWebView2RuntimeInstallerX64.exe'] = installer.read_bytes()
    files['runtime/Start-JgodFly.ps1'] = b'\xef\xbb\xbf'+START.replace('\n','\r\n').encode()
    files['首次启动.cmd'] = CMD.replace('\n','\r\n').encode('ascii')
    files['使用说明.txt'] = b'\xef\xbb\xbf'+NOTE.replace('\n','\r\n').encode()
    required = {'JgodFly.exe', 'JgodFly.Core.exe', 'FlyffCaptureWorker.exe',
                'safety-monitor/JgodFly.VisualMonitor.exe', 'web/monster-templates.js'}
    assert required <= files.keys()
    forbidden = ('profiles/', 'logs/', 'safety-monitor/verification-screenshots/', '配置/web/')
    assert not any(name.startswith(forbidden) for name in files)
    assert 'web/safety-bridge-config.js' not in files
    assert not any(name.startswith('配置/roles') for name in files)
    checksum = {name: sha(data) for name, data in files.items()}
    files['PACKAGE_MANIFEST.json'] = (json.dumps({
        'label': 'JgodFly local portable snapshot 2026-11-29',
        'baseVersion': baseline, 'files': checksum,
    }, ensure_ascii=False, indent=2)+'\n').encode()
    prefix = 'JgodFly_便携版_20261129'
    temporary = output.with_suffix('.zip.part')
    with ZipFile(temporary, 'w', ZIP_DEFLATED, compresslevel=6, allowZip64=True) as archive:
        for directory in ('profiles/', 'logs/', '配置/web/', 'safety-monitor/templates/'):
            archive.writestr(prefix+'/'+directory, b'')
        for name, data in sorted(files.items()):
            archive.writestr(prefix+'/'+name, data)
    with ZipFile(temporary) as archive:
        assert archive.testzip() is None
        for name, digest in checksum.items():
            assert sha(archive.read(prefix+'/'+name)) == digest, name
    os.replace(temporary, output)
    digest = sha(output.read_bytes())
    output.with_suffix('.zip.sha256.txt').write_text(digest+'  '+output.name+'\n', encoding='utf-8')
    print(json.dumps({'archive': str(output), 'files': len(files),
                      'bytes': output.stat().st_size, 'sha256': digest}, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--installer', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    build(args.root, args.installer, args.output)
