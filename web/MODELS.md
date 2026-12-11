# Aircraft models in `web/public/models/`

Group 5 chose the models; origins below were read from each file's glTF `asset` metadata
on 2026-12-10. Only models whose license allows redistribution are committed.

| File | Used for | Origin | License | In repo |
|------|----------|--------|---------|---------|
| `heavy.glb` | Large Jet | "Boeing 747-400" by Jonne Okkonen, https://sketchfab.com/3d-models/boeing-747-400-4c0c7664e4ea4e248311c8ba93fe3b20 | CC BY-SA 4.0 | yes |
| `light.glb` | Light Aircraft | "FREE Cessna 172SP" by NLM, https://sketchfab.com/3d-models/free-cessna-172sp-c9cadc2f026946da8cf9715a683739e9 | CC BY 4.0 | yes |
| `helicopter.glb` | Rotary Wing | Fab marketplace (`fab-model-conversion`), author not recorded | Fab license, no redistribution | no |
| `helo2.glb` | unused | Fab marketplace (`fab-model-conversion`), author not recorded | Fab license, no redistribution | no |
| `military.glb` | Military | Fab marketplace (`fab-model-conversion`), author not recorded | Fab license, no redistribution | no |
| `small_plane.glb` | Small Jet | Blender export, origin unknown | unknown | no |
| `cargo.glb` | fallback for unknown types | Blender export, origin unknown | unknown | no |
| `models/small_plane.gltf` (top level) | not referenced | Aspose.3D export, origin unknown | unknown | no |

`public/atc_collision_tracker.js` still points at the missing files, so those aircraft types
will not render until Phase 4 swaps in redistributable models or a fallback. To run Group 5's
app as it was, copy the missing files from the original folder into `web/public/models/`
locally; the root `.gitignore` keeps them out of commits. If Group 5 can name the origin
of the unknown ones, update this table.
