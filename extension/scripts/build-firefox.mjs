import { cp, mkdir, copyFile } from "node:fs/promises";
import { basename, dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const extensionDirectory = resolve(scriptDirectory, "..");
const outputDirectory = resolve(extensionDirectory, "../build/nepform-firefox");
const excluded = new Set(["manifest.json", "manifest.firefox.json", "scripts", "tests"]);

await mkdir(outputDirectory, { recursive: true });
await cp(extensionDirectory, outputDirectory, {
  recursive: true,
  filter: (source) => !excluded.has(basename(source)),
});
await copyFile(resolve(extensionDirectory, "manifest.firefox.json"), resolve(outputDirectory, "manifest.json"));
process.stdout.write(`Firefox add-on package ready at ${outputDirectory}\n`);
