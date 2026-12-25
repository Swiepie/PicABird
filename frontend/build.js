// Every page in ts/pages becomes its own file in pickabird/static/gen. Those are
// kept in git, so you do not need Node to start the app.
import { readdirSync } from "node:fs";
import { rm } from "node:fs/promises";
import * as esbuild from "esbuild";

const outdir = "../pickabird/static/gen";
await rm(outdir, { recursive: true, force: true });
await esbuild.build({
    entryPoints: [...readdirSync("ts/pages").map((name) => `ts/pages/${name}`), "map.css"],
    bundle: true,
    // Leaflet refers to small images in its CSS.
    loader: { ".png": "dataurl" },
    minify: true,
    format: "esm",
    outdir,
    entryNames: "[name]",
    logLevel: "info",
});
