# MSU2 Desktop Mirror

Windows 工具：把桌面缩略图实时推送到 **MSU2_MINI** USB 串口 LCD（MSN 协议）。

## 下载

仓库根目录提供可执行文件：

- [`MSU2_DesktopMirror.exe`](./MSU2_DesktopMirror.exe)

## 使用

1. 用 USB 连接 MSU2_MINI（常见为 COM 口，如 COM7）。
2. 双击运行 `MSU2_DesktopMirror.exe`（无物理显示器时，首次启用虚拟屏可能需要管理员权限）。
3. 托盘图标可开关：开机自启、显示/隐藏控制台。

配置文件位置（不会写到桌面）：

```text
%LOCALAPPDATA%\MSU2_DesktopMirror\config.json
```

## 功能概要

- 桌面捕获 → RLE 编码 → 串口推屏（尽量高帧率）
- 多机横向拼屏与断线重连
- 鼠标十字线（水平/垂直反色细线）
- 无真面板时自动维护 1920×1080 虚拟桌面（Amyuni usbmmidd）；若已有远程软虚拟屏则就地采用，避免双屏

## 说明

- MSU2 不是 Windows 第二块显示器，而是串口 LCD。
- 本仓库目前仅发布 README 与 EXE；完整源码不在此仓库。

## License

以你本地项目约定为准；内嵌 Amyuni usbmmidd 驱动请遵循其 `License.txt`。
