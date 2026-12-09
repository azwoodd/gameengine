# BobbinMill V1.5 — tonight’s test drive

Start with **Start Studio.cmd** in this folder. These shortcuts use the built V1.5 worktree and the disposable Castlefield test copy. Keep both folders in place. Original Castlefield and V1.4 are untouched.

Close Studio before starting Explorer, Game or Blender: the resource guard allows one heavy job, protects the 4 GiB free-memory floor and closes a session after one hour. Save authoring work before that limit. A busy/blocked message means close heavy applications and retry; do not bypass it.

## First ten minutes

1. Open Studio. The wider Manchester terrain and building blocks are a reference layer, with source colours and estimated heights; only the published detailed world has collision.
2. Hold a mouse button and drag to look; WASD moves, Q/E lowers/raises, Shift speeds up. Wheel adjusts navigation. Enable Selection mode, right-click an object, and press F to frame it.
3. Try Move/Rotate/Scale and undo/redo. Studio edits are staged previews. Publishing remains an explicit WorldBuilder operation.
4. Close Studio, then open Explorer. Search readable model names, select a model, orbit by dragging, Shift-drag to pan, wheel to zoom. Try Shaded + wire and the orange collision overlay. Select a material to inspect actual DDS pixels and mip levels.
5. Close Explorer and try Game. Use the existing game controls/help; this is the detailed Castlefield world, not a playable 16 km reference mesh.

## Blender

Install WorldBuilder_V1.5.zip through Blender Preferences > Get Extensions > menu > Install from Disk. This replaces the same-ID older add-on; keep your V1.4 package if you want to switch back. The archive was built from this tested branch.
Open the COPY at:
C:\Users\Work\Documents\Codex\2026-12-09\referenced-chatgpt-conversation-this-is-an\work\Castlefield-V15-Test/Castlefield_V14_LAG_Review.blend
Use the WorldBuilder sidebar. Select this copied world as the world folder and the V1.5 worktree as the engine/tools location if prompted. Refresh Explorer Names updates labels without publishing.

For learning, inspect the road audit, building guides and source-status tools first. The copied scene contains 356 unpublished LAG material edits: do not Publish All or revert these casually. Use a new disposable world for first publishing experiments. Save new practice files under new names.

## Limits and next work

Explorer is an orthographic inspection preview with flat lighting/base texture, not the full engine material renderer. Window parallax is an engine feature. Its Open in Blender button writes a selection packet for WorldBuilder; it does not launch Blender. Locate requires an already running opted-in Studio; these simple launchers deliberately run one application at a time.

Lua, combined Studio/Explorer launcher, further GUI polish and vault housekeeping are deferred. The existing engine MCP write workflow is available via tools/studio_mcp/README.md, off by default. The road audit’s two Duke Street clearance findings use gameplay defaults, not certified engineering limits.

Read the detailed guides in the worktree: docs/v1.5/STUDIO.md, EXPLORER.md, BUILDING_WORKFLOW.md, ROAD_ENGINEERING.md, GEOGRAPHIC_PREVIEW.md and ENGINE_MCP.md.
