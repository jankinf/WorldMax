# Third-party notices

WorldMax code is licensed under [Apache-2.0](LICENSE). Portions derived from the
projects below retain their applicable upstream terms and notices.

## CodeVideoModel

`src/worldmax/backends/video/backbone.py` and the local inference code in `src/worldmax/backends/video/local.py` adapt the
CodeVideoModel H3 Ref2VA runtime. `src/worldmax/core/render.py` adapts its Playwright renderer.
WorldMax modified these files to integrate local inference and rendering with
its shared-world pipeline. The Apache-2.0 license text at the root of this
repository also covers these CodeVideoModel portions.

- [CodeVideoModel repository](https://github.com/code-video-model/CodeVideoModel)
- [Upstream Apache-2.0 license](https://github.com/code-video-model/CodeVideoModel/blob/404e03d67c2977b441622ce94411470bb84984a8/LICENSE)

## ViMax

The plot-chain implementation in `src/worldmax/agents/script_writer/plot_models.py` was
adapted from ViMax. ViMax also informed the script-generation and reference-image
workflows. The upstream MIT license and copyright notice are reproduced in full.

- [ViMax repository](https://github.com/HKUDS/ViMax)
- [ViMax MIT license](LICENSES/ViMax-MIT.txt)

## Three.js

`vendor/three.module.js` is distributed under the MIT license with the original
copyright notice.

- [Three.js repository](https://github.com/mrdoob/three.js)
- [Three.js MIT license](LICENSES/ThreeJS-MIT.txt)

## MiniMax-H3 model weights

MiniMax distributes the optional model weights under the MiniMax H3 Community
License Agreement. Download and use the weights under those terms.

- [MiniMax H3 Community License Agreement](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/LICENSE)

## Workspace bundle

The release bundle includes a built interface in `web/dist` with code from
[React, React DOM and Scheduler](LICENSES/React-MIT.txt),
[Lucide React](LICENSES/Lucide.txt), [i18next](LICENSES/i18next-MIT.txt),
[react-i18next](LICENSES/react-i18next-MIT.txt),
[html-parse-stringify](LICENSES/html-parse-stringify-MIT.txt) and [Vite](LICENSES/Vite-MIT.txt).
See `web/package-lock.json` for exact versions.
