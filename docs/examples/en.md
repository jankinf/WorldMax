# Film examples and settings

[简体中文](zh-CN.md) · [Project home](../../README.md)

The films use the same pipeline. DeepSeek V4.1 Flash (`deepseek-flash`) writes the script, storyboard and coding-agent work, `doubao-seedream-5.0-pro` renders the reference images and each shot's first frame, and MiniMax-H3 renders the video clips through the gateway API. The two runs use `WORLDMAX_VIDEO_BACKEND=api`, `WORLDMAX_VIDEO_REFERENCE=reference` (the whole proxy clip carries motion), `WORLDMAX_VIDEO_RESOLUTION=768P`, 10 s per shot (242 frames, 960×544, 24 fps), `WORLDMAX_CODER_BACKEND=copilot` and `WORLDMAX_CODER_AUTH=api` (gateway key), up to 2 review/repair rounds per world or shot (`WORLDMAX_CODER_REPAIRS=2`), `WORLDMAX_IMAGE_WORKERS=4`, and `WORLDMAX_SEED=42`.

**Relive** is a 6-shot, 60.5 s revenge-drama short generated from one idea.

- Idea: `帮我制作一个爽剧类型的短片，标题是：重活一世`
- Flags: `--plots 5 --shots 6 --shot-seconds 10 --genre modern_urban --style cinematic_realism`

**Linear Equations in Two Unknowns** is a 5-shot, 50.4 s math lesson in which a teacher derives `x = 2, y = 3` on a chalkboard with substitution with the writing visible across cuts.

- Idea: `一节初中数学课堂：女老师在黑板前用代入消元法讲解二元一次方程组 x + y = 5 与 2x − y = 1，逐步板书推导，最后得出 x = 2、y = 3，镜头始终正对黑板，板书清晰可读。`
- Extra constraint (`--extra`): `全片是一支面向初中生的数学教学演示短片，没有剧情冲突。核心要求：黑板上用清晰的白色粉笔字写出并逐步讲解二元一次方程组 x + y = 5 与 2x − y = 1 的代入消元法。黑板在每个镜头中都占据画面大部分，机位稳定正对黑板，粉笔字端正清晰、易于辨认。板书内容必须严格为：x + y = 5；2x − y = 1；由 x + y = 5 得 x = 5 − y；代入 2x − y = 1 得 2(5 − y) − y = 1；化简得 10 − 3y = 1，3y = 9，y = 3；所以 x = 5 − 3 = 2；最终答案 x = 2，y = 3。画面需要清晰可读的黑板文字（这是教学重点），不要字幕、水印、台标或其它多余文字。镜头之间换行干净有序，新板书逐步出现，已写内容保持不动。`
- Flags: `--plots 5 --shots 5 --shot-seconds 10 --genre modern_urban --style cinematic_realism`
