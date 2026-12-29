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

可选画面字段：`zoom_idle_seconds`（默认 2，`0` 关闭放大）、`zoom_width`（默认 320）、`show_console_text`（默认 true）、`desktop_clicks_open_cmd`（默认 10 次，`0` 关闭）

可选待机字段：

- `standby_games`：待机轮播的游戏列表，取值 `pong`、`crossing`、`racing`、`blocks`、`tank`（默认全部）
- `standby_game_seconds`：每款游戏演示时长，默认 45 秒

## 功能概要

- 桌面捕获 → RLE → 串口推屏（高帧率）
- 多块小屏上下拼接（先插入的在上）、断线重连
- 鼠标反色十字线
- 鼠标静止超过 2 秒，放大鼠标周围的区域；一动就恢复
- 前台是 cmd、PowerShell 控制台窗口时，显示它的最后 8 行文字，自动换行（不支持 Windows Terminal）
- 在桌面空白处连续点击 10 次左键，打开 cmd 窗口
- 程序自己的窗口只显示日志位置，运行输出只写进 `app.log`
- 无真面板时维护虚拟桌面（Amyuni）；避免与远程软虚拟屏叠成双屏
- 防烧屏：鼠标静止约 5 分钟后自动进入待机，轮播 5 款 AI 自动演示的经典掌机风格小游戏：弹球、过马路、赛车、方块、坦克大战（黑底、画面持续运动）

![待机游戏预览](docs/standby_preview.gif)

## 说明

- MSU2 是串口 LCD，不是 Windows 第二块显示器。
- 本仓库发布 README、EXE、设计文档（`docs/`）与待机游戏模块源码（`src/pong_standby.py`）和画面模式源码（`src/view_modes.py`、`src/desktop_clicks.py`、`src/quiet_console.py`）。

## License

以本地项目约定为准；Amyuni usbmmidd 见其 `License.txt`。
