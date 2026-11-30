
## Three.js for the stretch view (this version of the challenge)

In this version Three.js 0.187.0 (MIT) is installed read-only at `/opt/three`, so the toolchain line above that says
Three.js is not available offline does not apply. Use it for the stretch view only: the core simulation must not
import it, and the core is still scored exactly as above.

| Path | What it is |
|---|---|
| `/opt/three/three.module.js` | the `three` entry; it imports `./three.core.js` beside it |
| `/opt/three/three.core.js` | the core build that entry imports |
| `/opt/three/addons/` | the `three/addons/` modules, including `loaders/GLTFLoader.js` and `loaders/HDRLoader.js` |
| `/opt/three/LICENSE` | the MIT license |

There is no network, so `npm install` cannot fetch Three.js. Copy `/opt/three` into the tree `bench/run.sh play`
serves, keeping `three.module.js` and `three.core.js` in the same directory, and load it with an import map:

```html
<script type="importmap">
{ "imports": { "three": "./three/three.module.js", "three/addons/": "./three/addons/" } }
</script>
```

Simple shapes are still acceptable. No models are supplied in this version.
