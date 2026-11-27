# 统计域名隔离启动

双击 `JgodFly.exe` 启动本目录隐私副本。请先退出本目录中已经运行的助手；旧 WebView2 进程不会自动采用新规则。

此入口只给本助手创建的 WebView2 进程设置域名解析规则，不修改系统 hosts、防火墙或其他游戏客户端。它阻断：`api-receiver.detailroi.com`、`rule.detailroi.com`、`h5data.3edc.cn`、`s4.cnzz.com`、`z3.cnzz.com`、`c.cnzz.com`、`jic.talkingdata.com`。

2026-11-20 冷启动检查确认 WebView2 已加载规则，向统计域名的测试请求得到 `ERR_NAME_NOT_RESOLVED`；临时拦截时控制台的绿色三角也能启动。用户在最终普通启动方式下确认绿色三角与基本操作正常；详细战斗效果仍需游戏内观察。若页面某项功能异常，请记录发生步骤并检查本地日志；保持使用 `JgodFly.exe` 启动，以继续应用域名隔离和安全监测。

本入口仍允许连接 `ruiwoo.cn` 的游戏登录和玩法服务。在线游戏运营方仍能收到账号标识与游戏操作；它不保证所有第三方统计接口均已被发现。
