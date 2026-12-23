"""python -m aurashorts.main [--no-upload] [--local-clips DIR] [--topic 'Funniest|Tattoo|Fails|search hint']"""
import argparse, os, random, shutil, sys, time
from pathlib import Path
from . import analyze, config, director, render, review, sources, state, topics


GENERAL = dict(adj="Funniest", topic="Random", noun="Moments",
               queries=["funny fails", "funny cats", "funny dogs"])


def screen(cands, topic, good, spare, seen):
    """Sort candidates into on-topic (good) and usable-but-off-topic (spare)."""
    for c in cands:
        if len(good) == config.N_CLIPS:
            break
        if c.source_id in seen:
            continue
        seen.add(c.source_id)
        try:
            dur, w, h, _ = sources.probe(c.path)
            if min(w, h) < 360 or dur < 3:
                continue
            if analyze.already_ranked(c.path, c.title):
                print(f"[main] skip {c.source_id}: already has a ranking title")
                continue
            verdict = review.review(c.path, topic, c.title)
            if not verdict:
                if c.source_id.startswith("archive_"):
                    print(f"[main] skip {c.source_id}: archive clip and Gemini could not check it")
                    continue
                c.start, c.dur = analyze.best_window(c.path)
                good.append(c)
                continue
            if not verdict["safe"]:
                print(f"[main] skip {c.source_id}: unsafe to post")
                continue
            c.start, c.dur = verdict["start"], verdict["dur"]
            if verdict["relevant"] and verdict["usable"]:
                good.append(c)
            else:   # weak clips (adverts, templates...) are only a last resort
                spare.append((verdict["score"] - (0 if verdict["usable"] else 100), c))
        except Exception as e:  # noqa: BLE001
            print(f"[main] skip {c.source_id}: {e}")


def run(args):
    random.seed()
    hist = state.load()
    topic = topics.parse_manual(args.topic) if args.topic else topics.pick(hist)
    print(f"[main] topic: {topics.title_text(topic)}")
    used = set(hist["sources"])
    shutil.rmtree(config.WORK, ignore_errors=True)
    config.WORK.mkdir(parents=True, exist_ok=True)

    want = min(4, config.N_CLIPS)   # fill up to this many; MIN_CLIPS is only the hard floor
    good, spare, seen = [], [], set()   # spare: off topic, but complete and worth watching
    screen(sources.gather(topic, config.N_CLIPS + 4, used, args.local_clips), topic, good, spare, seen)
    if len(good) + len(spare) < want and not args.local_clips:
        print("[main] not enough usable clips - searching for general funny ones")
        screen(sources.gather(GENERAL, config.N_CLIPS + 4, used | seen), topic, good, spare, seen)
    if len(good) < want and spare:
        spare.sort(key=lambda x: -x[0])
        extra = [c for _, c in spare[: config.N_CLIPS - len(good)]]
        print(f"[main] only {len(good)} on topic - adding {len(extra)} of the closest/funniest clips and retitling")
        good += extra
        topic = GENERAL   # the title must not promise a topic the clips don't show
    if len(good) < min(config.MIN_CLIPS, config.N_CLIPS):
        sys.exit(f"[main] only {len(good)} usable clips (need {config.MIN_CLIPS}) - aborting without upload")
    elif len(good) < config.N_CLIPS:
        print(f"[main] only {len(good)} usable clips (requested {config.N_CLIPS}) - rendering with what we have")

    ordered, meta = director.direct(topic, good)
    for c in ordered:
        try:
            print(f"   #{c.rank} {c.label} {c.emoji} (score {c.score:.1f}) src={c.source_id} @ {c.start:.1f}s for {c.dur:.1f}s")
        except UnicodeEncodeError:
            print(f"   #{c.rank} {c.label} (score {c.score:.1f}) src={c.source_id} @ {c.start:.1f}s")
    config.OUT.mkdir(exist_ok=True)
    out = config.OUT / f"{time.strftime('%Y%m%d-%H%M%S')}-{topic['topic'].replace(' ', '_')}.mp4"
    render.render(topic, ordered, out)
    print(f"[main] rendered {out} ({out.stat().st_size/1e6:.1f} MB)")

    if not args.no_upload:
        from . import uploader
        uploader.upload(out, meta["title"], meta["description"], meta["tags"])
    hist["topics"].append(topics.title_text(topic))
    hist["sources"] += [c.source_id for c in good]
    state.save(hist)
    return out


def cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--local-clips")
    ap.add_argument("--topic")
    run(ap.parse_args())


if __name__ == "__main__":
    cli()
