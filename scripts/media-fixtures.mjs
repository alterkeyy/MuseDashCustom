// Synthetic dual-stream Matroska for both single and batch retries.
import { execFileSync } from "node:child_process";
import { join } from "node:path";

export function multiTrack(folder, cli) {
  const demo = join(folder, "base.mdc");
  const orbit = join(folder, "orbit.ogg");
  const movie = join(folder, "Two audio tracks.mkv");
  execFileSync(cli, ["demo", "-o", demo]);
  execFileSync("python3", [
    "-c",
    "import pathlib,sys,zipfile;pathlib.Path(sys.argv[2]).write_bytes(zipfile.ZipFile(sys.argv[1]).read('music.ogg'))",
    demo,
    orbit,
  ]);
  execFileSync("ffmpeg", [
    "-nostdin",
    "-v",
    "error",
    "-f",
    "lavfi",
    "-i",
    "anullsrc=r=44100:cl=stereo",
    "-i",
    orbit,
    "-map",
    "0:a",
    "-map",
    "1:a",
    "-t",
    "12",
    "-c:a",
    "flac",
    "-metadata",
    "artist=Studio",
    "-metadata:s:a:0",
    "title=Silent",
    "-metadata:s:a:1",
    "title=Orbit Two",
    "-metadata:s:a:1",
    "language=zho",
    movie,
  ]);
  return { movie, demo };
}
