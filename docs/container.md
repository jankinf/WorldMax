# API CLI container

Build from the repository root with Docker. Only application code, the production lockfile, the launcher and license notices enter the build context. Credentials, project history, outputs and GPU weights stay on the host.

```bash
docker build -t worldmax-cli .
mkdir -p outputs
docker run --rm --init --shm-size=1g \
  --user "$(id -u):$(id -g)" -e HOME=/tmp \
  --mount "type=bind,src=$PWD/.env,dst=/app/.env,readonly" \
  --mount "type=bind,src=$PWD/outputs,dst=/app/outputs" \
  worldmax-cli "A gardener revives a seedling" --plots 3 --shots 3 --shot-seconds 5 --shots-limit 1 --dry-run
```

Check the `problems` array first. Remove `--dry-run` to generate. To resume, keep both mounts and replace the idea and flags with `--job outputs/JOB --all-shots`.

This image runs only the API CLI. The browser, FFmpeg and Copilot run inside the container. The coding agent can access the mounted settings and outputs and can make network requests. Use a dedicated gateway key and a separate output directory. Do not mount your home directory or the Docker socket.

## 中文

在仓库根目录执行上面的命令构建并自检。检查 `problems` 为空后，去掉 `--dry-run` 才会生成。续跑时保留挂载参数，把创意及其后的参数替换为 `--job outputs/任务目录 --all-shots`。

此镜像仅运行 API 命令行。它以当前用户的身份读取挂载的 `.env` 并写入 `outputs/`。请使用独立密钥和专用输出目录，避免挂载主目录或 Docker 套接字。容器内的智能体仍可读取挂载内容和访问网络。
