# MSU2 Desktop Mirror

Windows 工具：把桌面缩略图实时推送到 **MSU2_MINI** USB 串口 LCD（MSN 协议）。

## 下载

- [`MSU2_DesktopMirror.exe`](./MSU2_DesktopMirror.exe)

## 使用

1. USB 连接 MSU2_MINI（如 COM3 / COM7）。
2. 运行 `MSU2_DesktopMirror.exe`（无物理屏时首次启用虚拟显示可能需要管理员权限）。
3. 托盘右键：
   - 开机自启动
   - 显示 CMD
   - **主动息屏(弹球)**：强制进入弹球待机；再点一次恢复镜像
   - 退出

配置与日志（不在桌面）：

```text
%LOCALAPPDATA%\MSU2_DesktopMirror\config.json
%LOCALAPPDATA%\MSU2_DesktopMirror\app.log
```

`config.json` 示例字段：`autostart`、`show_console`、`idle_blank_seconds`（默认 300；`0` 关闭自动息屏）。

## 功能概要

- 桌面捕获 → RLE → 串口推屏（高帧率）
- 多机横向拼屏、断线重连
- 鼠标反色十字线
- 无真面板时维护虚拟桌面（Amyuni）；避免与远程软虚拟屏叠成双屏
- 防烧屏：鼠标静止约 5 分钟后自动进入弹球待机（仅球 + 上下两横杠亮）

## 说明

- MSU2 是串口 LCD，不是 Windows 第二块显示器。
- 本仓库仅发布 README 与 EXE。

## License

以本地项目约定为准；Amyuni usbmmidd 见其 `License.txt`。
