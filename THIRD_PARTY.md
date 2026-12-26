# Input sources

Rally Lite is an independent experiment. NVIDIA has not endorsed this package.

| Input | Where it comes from | How it is used |
|---|---|---|
| Code2Video Rally | [NVlabs/nanolize, code2video-rally snapshot](https://github.com/NVlabs/nanolize/tree/ca020d34cd4eb42bf7c956b8b2e1a465afeca25d) | Simulation, rig, cabin, rain, camera, lighting and procedural audio |
| Inter 4.1 | [rsms/inter release](https://github.com/rsms/inter/releases/tag/v4.1) | Dashboard text. The download includes the SIL Open Font License in `scene/assets/fonts/Inter/LICENSE.txt` |
| JetBrains Mono 2.304 | [JetBrains/JetBrainsMono release](https://github.com/JetBrains/JetBrainsMono/releases/tag/v2.304) | Instrument labels. The download includes `OFL.txt` and `AUTHORS.txt` in `scene/assets/fonts/JetBrainsMono/` |

The pipeline fetches these inputs into the user's local run directory. Blender and FFmpeg are installed separately. This repository contains no upstream source files, fonts, media or generated scene files.

The [main project](https://github.com/NVlabs/nanolize#license) describes the licensing of nanolize and its harness. The separate Rally snapshot does not include a standalone license file. Review the upstream terms before using or redistributing third-party material. This repository makes no grant of rights to that material.
