# WorldMax 使用指南

[English](../en/README.md) · [项目首页](../../README.zh-CN.md)

第一次使用，先按[快速开始](../../README.zh-CN.md#快速开始)安装。想先看效果，可以直接打开仓库里的[示例对比页](../demo/index.html)。

| 你要做什么 | 从这里开始 |
|---|---|
| 复现实例 | [查看示例的完整提示词、模型与参数](../examples/zh-CN.md) |
| 连接网关、让 Codex 使用订阅 | [配置示例](../gateway.md#configuration-examples) · [编程后端](../gateway.md#coding-agents) |
| 先试一镜、补全或重新拼接 | [命令行生成与续跑](cli.md) |
| 导入剧本、改镜头、替换图片 | [工作台与重建范围](workspace.md) |
| 查失败原因、判断能否重试 | [运行日志与恢复](diagnostics.md) |
| 用 H3 ref2va 服务生成视频 | [服务化 H3 ref2va](../h3-ref2va.md#配置) |
| 用自己的显卡生成视频 | [本地 MiniMax-H3](../local-video.md#本地推理) |
| 了解文件流向、修改代码 | [架构与开发](architecture.md) · [提交检查](../../.github/CONTRIBUTING.md#local-checks) |

**如何选择执行方式**　命令行与工作台共用根目录的 `.env` 和任务目录。可以在终端生成，再用工作台查看、编辑。一个任务同一时间只允许一个写入进程。只在本机使用工作台，先阅读[安全说明](../../.github/SECURITY.md)。
