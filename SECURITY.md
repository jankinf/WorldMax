# Security

Report suspected vulnerabilities privately to the maintainer at the contact address in the latest maintainer commit. Include the commit ID, affected component and redacted reproduction steps. Do not post credentials, raw logs, prompts, signed URLs or job archives in a public issue.

## Local execution

- Use a dedicated account, container or VM for trusted inputs. WorldMax runs generated JavaScript and uses a non-interactive coding CLI. Copilot enables automatic tool approval during scene creation and code review.
- Codex uses workspace-write for editing and read-only for reviews. The host pipeline runs Chromium after delivery. Claude Code allows edits and project rendering and probe commands for staging. Its source review is read-only and image review has no tools. These limits do not isolate the entire pipeline. A job directory and file checks do not isolate an operating system.
- Start the web workspace on loopback. It can write settings and start jobs without user authentication. Do not expose it to a network or use an untrusted reverse proxy.
- Keep `.env`, `outputs/` and model weights private. Check staged files before committing. Grant only required model permissions. Revoke exposed credentials at the provider.
- Text, media and generated code can be sent to configured services. Check the gateway, upload retention and model terms before processing third-party content.

## 中文

请通过最近维护者提交中的联系邮箱私下报告安全问题，附上提交号、受影响组件和脱敏后的复现步骤。请勿在公开 Issue 中粘贴密钥、完整日志、签名链接、剧本或任务目录。

编程智能体会执行工具，工作目录无法提供系统级隔离。默认 Copilot 自动批准构建与代码审查工具。Codex 在工作区写入，审查时只读，浏览器渲染交给主流程。Claude Code 在编写阶段使用限定工具，代码审查只读，画面审查禁用工具。请使用独立账户或隔离环境，工作台仅供本机使用。配置和产物请保留在本机，运行前确认服务商的数据处理方式和素材授权。
