# Source this file before running WorldMax when the `copilot` CLI is the world
# coder. It points copilot's BYOK OpenAI-compatible provider at the geekai.co
# gateway, so no GitHub Copilot subscription or `gh auth login` is needed.
#
#   source env.sh
#   python -m agents.pipeline "一艘星际飞船在太空中漂流，发现了一颗未知星球"

# The gateway key is also read by WorldMax itself (WORLDMAX_API_KEY); copy the
# same value into configs/worldmax.local.yaml or export it here.
export WORLDMAX_BASE_URL=https://geekai.co/api/v1
export WORLDMAX_TEXT_MODEL=deepseek-flash
export WORLDMAX_CODER_MODEL=deepseek-flash
export WORLDMAX_IMAGE_MODEL=doubao-seedream-5.0-pro
export WORLDMAX_VIDEO_MODEL=minimax-h3
# export WORLDMAX_API_KEY=sk-...

# copilot BYOK: the coding agent runs as a headless `copilot` session with these.
export COPILOT_PROVIDER_TYPE=openai
export COPILOT_PROVIDER_BASE_URL=https://geekai.co/api/v1
export COPILOT_PROVIDER_WIRE_API=responses
# export COPILOT_PROVIDER_API_KEY=sk-...
# export COPILOT_PROVIDER_MODEL_ID=deepseek-flash
# export COPILOT_PROVIDER_WIRE_MODEL=deepseek-flash

# geekai.co is reachable directly; a local proxy only stalls the requests.
unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY
