# Free World wardrobe

Double-click **D:\WorldForge\Free World Wardrobe.cmd**. It waits for the game and other builds, runs the two local stages under the project guard, then exits. It needs no network, account or credits. It may finish in seconds. There is no benefit to leaving it running after completion.

In the game use **P**, **W**, then **Outfit** and the left or right arrow. The number shows your position in the collection. A generated look sets the two dyes, cloth and hat. You can change them before pressing Enter. Esc cancels. Saved appearances keep their existing slot numbers.

## Separate stages

- **D:\WorldForge\Factory\1 Draft patterns.cmd** writes JSON and SVG panel guides to **D:\WorldForge\Factory\Patterns-1900**. Each row records distance from the reference seam, template half width and the change to that edge in millimetres.
- **D:\WorldForge\Factory\2 Make and install outfits.cmd** transfers the pattern adjustments to the sewn templates, checks the meshes and updates **D:\WorldForge\assets\wardrobe-v1\collection.json**. Files are addressed by content. A new family only appears when every required piece is present.
- **D:\WorldForge\Factory\Stop wardrobe.cmd** requests a stop. Starting the same task again verifies published looks and resumes. The log is **D:\WorldForge\Factory\wardrobe.log**.

The full set contains four pattern variations for each of six base outfits, each with three colour and fabric combinations. The 72 generated looks include the six installed for testing. The original six remain available. Period-inspired clothing is grouped by activity and occasion, with no geographic filter. The program uses local resources only. The diagrams describe game mesh grading, not paper sewing patterns or cloth simulation.

For developers, run scripts/worldforge/check_people.py through the project's guarded run.ps1 with separate modes materials, patterns, --sample and --fit. The patterns test uses a temporary full catalogue and installs only the first family for each body into the live catalogue. Run the character factory or its materials step first if people-materials-v1 is missing.
