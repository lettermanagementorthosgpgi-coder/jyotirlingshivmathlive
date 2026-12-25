"""Reusable Hindi-to-English dubbing engine for every English Short.

Inputs are per-short JSON configuration plus a release containing source.mp4 and
shorts_manifest.json. Piper may use a modest, bounded slowdown before translation
wording is selected to fit each Hindi speech window.
"""
import csv
import itertools
import hashlib
import json
import os
import pathlib
import re
import subprocess
import urllib.parse
import urllib.request

API = "https://api.github.com"
ROOT = pathlib.Path("work")
ROOT.mkdir(exist_ok=True)
REPO = os.environ["GITHUB_REPOSITORY"]
TOKEN = os.environ["GITHUB_TOKEN"]
TAG = os.environ.get("RELEASE_TAG", "Friday")
SHORT_ID = os.environ.get("SHORT_ID", "short-01")
SHORT_INDEX = int(os.environ.get("SHORT_INDEX", "0"))
CONFIG_PATH = pathlib.Path(os.environ.get("SHORT_CONFIG", f"english_dub/configs/{SHORT_ID}.json"))
VOICE_ID = os.environ.get("PIPER_VOICE", "en_US-john-medium")
MAX_OVERFLOW = float(os.environ.get("MAX_WINDOW_OVERFLOW", "1.08"))
# Piper length_scale 1.10 makes speech about 10% longer (roughly 9% slower).
# Keep this modest; do not stretch the voice beyond this shared-engine limit.
PIPER_LENGTH_SCALE = float(os.environ.get("PIPER_LENGTH_SCALE", "1.10"))


def api_get(url, accept="application/vnd.github+json"):
    headers = {"Authorization": f"Bearer {TOKEN}", "Accept": accept,
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "Jyotirling-Shared-Dubbing-Engine"}
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=300) as response:
        return response.read()


def download_release_asset(name, destination):
    owner, repo = REPO.split("/", 1)
    release = json.loads(api_get(f"{API}/repos/{owner}/{repo}/releases/tags/{urllib.parse.quote(TAG)}"))
    asset = next((item for item in release.get("assets", []) if item["name"] == name), None)
    if not asset:
        raise RuntimeError(f"Release {TAG!r} does not contain required asset {name!r}.")
    data = api_get(asset["url"], "application/octet-stream")
    pathlib.Path(destination).write_bytes(data)
    print(f"Downloaded {name}: {len(data)} bytes", flush=True)


def run(command):
    print("+", " ".join(map(str, command)), flush=True)
    subprocess.run(list(map(str, command)), check=True)


def media_duration(path):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)], text=True).strip())


def parse_sbv(path):
    """Parse YouTube SBV cues; timestamps become seconds and cue text is retained."""
    content = pathlib.Path(path).read_text(encoding="utf-8-sig")
    blocks = re.split(r"\r?\n\s*\r?\n", content.strip())
    cues = []
    pattern = re.compile(r"(\d+):(\d{2}):(\d{2})\.(\d{3}),(\d+):(\d{2}):(\d{2})\.(\d{3})")
    for block in blocks:
        lines = block.splitlines()
        if not lines:
            continue
        match = pattern.fullmatch(lines[0].strip())
        if not match:
            continue
        v = [int(x) for x in match.groups()]
        start = v[0]*3600 + v[1]*60 + v[2] + v[3]/1000
        end = v[4]*3600 + v[5]*60 + v[6] + v[7]/1000
        text = " ".join(x.strip() for x in lines[1:] if x.strip())
        if text:
            cues.append({"start_seconds": start, "end_seconds": end, "text": text})
    if not cues:
        raise RuntimeError(f"No SBV subtitle cues could be parsed from {path}.")
    return cues


def load_cues(clip):
    cues = clip.get("subtitles")
    if isinstance(cues, list) and cues:
        return cues
    sbv_path = clip.get("sbv_path")
    if sbv_path and pathlib.Path(sbv_path).exists():
        return parse_sbv(sbv_path)
    raise RuntimeError("Short has no subtitle cues and no accessible sbv_path in its config.")


def is_sentence_end(text):
    return bool(re.search(r"(?:[.!?।॥]+|…|…[\"'”’)]*)[\"'”’)]*\s*$", text.strip()))


def group_complete_sentences(cues):
    """Join cue fragments until a real sentence-ending mark; never split at cue boundaries."""
    groups, pending = [], []
    for cue in cues:
        pending.append(cue)
        if is_sentence_end(str(cue.get("text", ""))):
            groups.append(pending)
            pending = []
    if pending:
        if groups:
            groups[-1].extend(pending)
        else:
            groups.append(pending)
    return groups


def speech_intervals(audio):
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(audio), "-af", "silencedetect=noise=-32dB:d=0.22",
         "-f", "null", "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    total = media_duration(audio)
    raw, cursor, in_silence = [], 0.0, False
    for match in re.finditer(r"silence_start:\s*([0-9.]+)|silence_end:\s*([0-9.]+)", proc.stderr):
        if match.group(1) is not None:
            start = float(match.group(1))
            if start - cursor >= 0.16:
                raw.append((cursor, start))
            in_silence = True
        else:
            cursor = float(match.group(2))
            in_silence = False
    if not in_silence and total - cursor >= 0.16:
        raw.append((cursor, total))
    merged = []
    for start, end in raw:
        if merged and start - merged[-1][1] < 0.42:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def overlap(a, b, c, d):
    return max(0.0, min(b, d) - max(a, c))


def piper_duration(text, voice, cache):
    key = re.sub(r"\s+", " ", text.strip())
    if key not in cache:
        path = ROOT / f"probe-{len(cache):04}.wav"
        run(["python", "-m", "piper", "-m", str(voice), "-f", path,
             "--length_scale", str(PIPER_LENGTH_SCALE), "--", key])
        cache[key] = media_duration(path)
    return cache[key]


def partition_candidates(words, slots, voice, cache, limit=32):
    """Allocate complete English phrases proportionally across speech windows.

    Prefix sums keep every boundary target in the same global coordinate system.
    One-word windows are allowed because some genuine Hindi speech fragments are
    very short; those fragments must not force a long phrase into a tiny slot.
    """
    count, k = len(words), len(slots)
    if k == 1:
        return [([" ".join(words)], [0.0])]
    if count < k:
        return []
    weights = [max(1.0, len(re.sub(r"[^A-Za-z0-9']", "", w))) for w in words]
    prefix = [0.0]
    for weight in weights:
        prefix.append(prefix[-1] + weight)
    total_weight = prefix[-1]
    total_time = sum(b-a for a,b in slots)
    target_cum, running = [], 0.0
    for slot in slots[:-1]:
        running += slot[1] - slot[0]
        target_cum.append(running / max(total_time, 0.001) * total_weight)

    beam = [(0.0, 0, [])]
    short_spoken_words = {"and", "or", "but", "so", "yet", "to", "of", "in", "a", "an", "the",
                          "yes", "no", "okay", "ok", "o"}
    for boundary_index, target in enumerate(target_cum):
        next_beam = []
        remaining_slots = k - boundary_index - 1
        slot_duration = slots[boundary_index][1] - slots[boundary_index][0]
        for score, previous, cuts in beam:
            low = previous + 1
            high = count - remaining_slots
            for boundary in range(low, high + 1):
                word = words[boundary - 1]
                punctuation_bonus = -0.30 if re.search(r"""[,;:.!?।॥]+["'”’)]*$""", word) else 0.0
                candidate_score = score + abs(prefix[boundary] - target) / max(total_weight, 1) + punctuation_bonus
                # Prefer one brief word in a sub-second window, when that word
                # already occurs at this position in the reviewed translation.
                # Never insert "OK" or "and" when the translation does not say it.
                if slot_duration < 1.0:
                    chunk_words = words[previous:boundary]
                    if len(chunk_words) > 1:
                        candidate_score += 2.5 + 0.5 * (len(chunk_words) - 2)
                    elif re.sub(r"[^a-z]", "", chunk_words[0].lower()) in short_spoken_words:
                        candidate_score -= 0.65
                    else:
                        candidate_score += 0.20
                next_beam.append((candidate_score, boundary, cuts + [boundary]))
        beam = sorted(next_beam, key=lambda item: item[0])[:limit]
        if not beam:
            return []

    results = []
    for _, _, cuts in beam:
        bounds = [0] + cuts + [count]
        chunks = [" ".join(words[bounds[i]:bounds[i+1]]) for i in range(k)]
        for i in range(len(chunks)-1):
            if not re.search(r"[,;:.!?।॥][\"'”’)]*$", chunks[i]):
                chunks[i] += ","
        results.append((chunks, cuts))
    return results


def main():
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    if config.get("short_id") != SHORT_ID:
        raise RuntimeError("SHORT_ID does not match the selected per-short configuration.")
    download_release_asset(config.get("video_asset", "source.mp4"), ROOT / "source.mp4")
    download_release_asset(config.get("manifest_asset", "shorts_manifest.json"), ROOT / "shorts_manifest.json")
    manifest = json.loads((ROOT / "shorts_manifest.json").read_text(encoding="utf-8-sig"))
    shorts = manifest.get("shorts", [])
    if SHORT_INDEX < 0 or SHORT_INDEX >= len(shorts):
        raise RuntimeError(f"SHORT_INDEX {SHORT_INDEX} is outside manifest shorts list ({len(shorts)}).")
    clip = shorts[SHORT_INDEX]
    start, end = float(clip["start_seconds"]), float(clip["end_seconds"])
    clip_duration = end - start
    if not 0 < clip_duration <= 180:
        raise RuntimeError(f"Invalid clip duration: {clip_duration:.2f}s")
    cues = load_cues(clip)
    groups = group_complete_sentences(cues)
    translations = config.get("translations", [])
    if len(translations) != len(groups):
        raise RuntimeError(
            f"{SHORT_ID}: detected {len(groups)} complete sentence groups but config has "
            f"{len(translations)} translation groups. Review the SBV punctuation and config before running.")
    if any(not candidates for candidates in translations):
        raise RuntimeError("Every sentence group must have at least one reviewed English translation candidate.")

    audio = ROOT / "source-speech-detect.wav"
    run(["ffmpeg", "-y", "-loglevel", "error", "-ss", start, "-i", ROOT/"source.mp4",
         "-t", clip_duration, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", audio])
    intervals = speech_intervals(audio)
    # SBV/manifest timestamps may be clip-relative or source-video absolute.
    offset_scores = []
    for offset in (0.0, -start):
        score = sum(overlap(a,b,float(c["start_seconds"])+offset,float(c["end_seconds"])+offset)
                    for group in groups for c in group for a,b in intervals)
        offset_scores.append((score, offset))
    _, offset = max(offset_scores)
    print(f"Subtitle timestamp offset: {offset:.3f}s", flush=True)

    run(["python", "-m", "piper.download_voices", "--data-dir", str(ROOT/"voices"), VOICE_ID])
    voice = ROOT / "voices" / f"{VOICE_ID}.onnx"
    if not voice.exists():
        raise RuntimeError(f"Piper voice model missing: {VOICE_ID}")
    duration_cache, selected, review = {}, [], []
    checkpoint_dir = ROOT / "checkpoints" / SHORT_ID
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = checkpoint_dir / "checkpoint.json"

    def sha256_file(path):
        digest = hashlib.sha256()
        with pathlib.Path(path).open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    identity_inputs = {
        "schema": 1, "short_id": SHORT_ID, "short_index": SHORT_INDEX, "release_tag": TAG,
        "config_sha256": sha256_file(CONFIG_PATH),
        "manifest_sha256": sha256_file(ROOT / "shorts_manifest.json"),
        "source_sha256": sha256_file(ROOT / "source.mp4"),
        "voice_id": VOICE_ID, "piper_length_scale": PIPER_LENGTH_SCALE,
        "max_overflow": MAX_OVERFLOW,
    }
    identity = hashlib.sha256(json.dumps(identity_inputs, sort_keys=True).encode("utf-8")).hexdigest()
    completed, selected_by_group = {}, {}
    if checkpoint_path.exists():
        try:
            saved = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            if saved.get("identity") == identity:
                for item in saved.get("completed", []):
                    group_no = int(item["sentence_group"])
                    entries = item["selected"]
                    if all(pathlib.Path(wav).exists() for wav, _ in entries):
                        completed[group_no] = item["review"]
                        selected_by_group[group_no] = entries
            else:
                print("Checkpoint identity changed; starting a clean sentence sequence.", flush=True)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"Checkpoint unreadable ({exc}); starting a clean sentence sequence.", flush=True)

    for group_no in sorted(completed):
        selected.extend((pathlib.Path(wav), int(delay)) for wav, delay in selected_by_group[group_no])
        review.append(completed[group_no])
    if completed:
        print(f"Resuming: reusing {len(completed)} completed sentence(s); next sentence is "
              f"{max(completed) + 1}.", flush=True)

    def save_checkpoint():
        payload = {
            "identity": identity, "identity_inputs": identity_inputs,
            "completed": [
                {"sentence_group": row["sentence_group"],
                 "selected": selected_by_group[row["sentence_group"]], "review": row}
                for row in review
            ],
        }
        temporary = checkpoint_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(checkpoint_path)

    for group_no, (group, candidates) in enumerate(zip(groups, translations), start=1):
        if group_no in completed:
            print(f"{SHORT_ID} sentence {group_no}: checkpoint reused; skipping synthesis.", flush=True)
            continue
        cue_start = max(0.0, min(float(c["start_seconds"])+offset for c in group))
        cue_end = min(clip_duration, max(float(c["end_seconds"])+offset for c in group))
        slots = [(max(a,cue_start), min(b,cue_end)) for a,b in intervals
                 if b > cue_start and a < cue_end and min(b,cue_end)-max(a,cue_start) >= 0.30]
        if not slots:
            raise RuntimeError(f"{SHORT_ID} sentence {group_no}: no detected Hindi speech windows.")
        best = None
        diagnostics = []
        for candidate_no, candidate in enumerate(candidates, start=1):
            words = candidate.split()
            partitions = partition_candidates(words, slots, voice, duration_cache, limit=64)
            for partition_no, (chunks, cuts) in enumerate(partitions, start=1):
                wavs, durations, fits = [], [], True
                for part_no, (chunk, (a,b)) in enumerate(zip(chunks, slots), start=1):
                    wav = ROOT / f"{SHORT_ID}-sentence-{group_no:02}-part-{part_no:02}-candidate-{candidate_no}-partition-{partition_no:02}.wav"
                    run(["python", "-m", "piper", "-m", str(voice), "-f", wav,
                         "--length_scale", str(PIPER_LENGTH_SCALE), "--", chunk])
                    spoken = media_duration(wav)
                    available = b-a
                    diagnostics.append((candidate_no, part_no, available, spoken))
                    if spoken > available * MAX_OVERFLOW:
                        fits = False
                    wavs.append((wav, round(a*1000)))
                    durations.append(spoken)
                if fits:
                    active = sum(b-a for a,b in slots)
                    score = abs(active-sum(durations)) + sum(max(0.0, d-(b-a)) for d, (a,b) in zip(durations, slots))*4
                    if best is None or score < best[0]:
                        best = (score, candidate, chunks, wavs, durations, candidate_no)
        if best is None:
            detail = " | ".join(f"candidate {c} part {p}: Hindi {a:.2f}s / English {d:.2f}s"
                                for c,p,a,d in diagnostics[-min(24,len(diagnostics)):])
            raise RuntimeError(
                f"{SHORT_ID} sentence {group_no}: no natural-speed partition fits the Hindi speech windows. "
                f"Piper length_scale={PIPER_LENGTH_SCALE:.2f} was allowed (about {((1-1/PIPER_LENGTH_SCALE)*100):.1f}% slower). No fit found within the permitted slowdown. Last measurements: {detail}")
        _, chosen, chunks, wavs, durations, candidate_no = best
        selected.extend(wavs)
        hindi = " ".join(str(c.get("text", "")).strip() for c in group)
        timing = " | ".join(
            f"{a:.2f}-{b:.2f}s: {chunk} ({spoken:.2f}s)"
            for (a,b), chunk, spoken in zip(slots, chunks, durations))
        review_row = {
            "short_id": SHORT_ID, "sentence_group": group_no,
            "hindi_source_full_sentence": hindi, "english_translation": chosen,
            "hindi_active_seconds": round(sum(b-a for a,b in slots), 3),
            "speech_windows": len(slots), "john_window_timing": timing,
            "candidate_number": candidate_no,
            "timing_note": f"Shared engine; Piper length_scale={PIPER_LENGTH_SCALE:.2f} (bounded modest slowdown); real pauses retained; review only; no publishing."
        }
        review.append(review_row)
        selected_by_group[group_no] = [[str(wav), int(delay)] for wav, delay in wavs]
        save_checkpoint()
        print(f"{SHORT_ID} sentence {group_no}: {len(slots)} speech windows; "
              f"John voice {sum(durations):.2f}s; candidate {candidate_no}; checkpoint saved.", flush=True)

    silent = ROOT / "picture.mp4"
    run(["ffmpeg", "-y", "-ss", start, "-i", ROOT/"source.mp4", "-t", clip_duration,
         "-an", "-vf", "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", silent])
    inputs, filters = [], []
    for index, (wav, delay) in enumerate(selected):
        inputs += ["-i", wav]
        filters.append(f"[{index}:a]adelay={delay}|{delay},volume=1.0[a{index}]")
    labels = "".join(f"[a{index}]" for index in range(len(selected)))
    filters.append(f"{labels}amix=inputs={len(selected)}:duration=longest:normalize=0,"
                   f"apad,atrim=duration={clip_duration:.3f}[mix]")
    mix = ROOT / "english-voice.wav"
    run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(filters),
         "-map", "[mix]", "-ac", "2", "-ar", "44100", mix])
    output = pathlib.Path(f"eng-{SHORT_ID}-shared-john-review.mp4")
    run(["ffmpeg", "-y", "-i", silent, "-i", mix, "-map", "0:v:0", "-map", "1:a:0",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", output])
    if media_duration(output) < clip_duration - 1.0:
        raise RuntimeError("Output MP4 duration unexpectedly short.")
    review_path = ROOT / f"eng-{SHORT_ID}-shared-review.csv"
    with review_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(review[0].keys()))
        writer.writeheader()
        writer.writerows(review)
    print(f"SUCCESS: shared engine test for {SHORT_ID}. Review only; no release upload or publication.", flush=True)
    for row in review:
        print(f"HI {row['sentence_group']}: {row['hindi_source_full_sentence']}", flush=True)
        print(f"EN {row['sentence_group']}: {row['english_translation']}", flush=True)


if __name__ == "__main__":
    main()
