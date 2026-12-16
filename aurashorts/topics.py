"""Topic engine: 'Ranking [Funniest/Best] <topic> [Fails/Moments/Items]'."""
import random
from . import gemini

# adj (red) | topic (cyan) | noun (white) | search hint
SEED = """Funniest|Tattoo|Fails|tattoo fails funny
Funniest|Blanket Dance|Fails|blanket dance fails
Best|Exploding Basketball|Moments|basketball ball explodes
Best|3-D Printed|Items|3d printed satisfying
Funniest|Trampoline|Fails|trampoline fails funny
Funniest|Gender Reveal|Fails|gender reveal fails
Best|Satisfying Cutting|Moments|satisfying cutting asmr
Funniest|Skateboard|Fails|skateboard fails
Funniest|Wedding|Fails|wedding fails funny
Best|Parkour|Moments|parkour insane moments
Funniest|Cooking|Fails|cooking fails funny
Funniest|Pool Jump|Fails|pool jump fails
Best|Hidden Camera|Pranks|hidden camera prank funny
Funniest|Dog|Fails|dog fails funny
Funniest|Cat|Fails|cat fails funny
Best|Trick Shot|Moments|trick shots insane
Funniest|Gym|Fails|gym fails funny
Funniest|Bike|Fails|bike fails funny
Best|Domino|Setups|domino chain reaction
Funniest|Drift|Fails|drift fails
Funniest|Karaoke|Fails|karaoke fails funny
Best|Magic|Tricks|street magic reactions
Funniest|Prank|Fails|prank fails funny
Funniest|Snow|Fails|snow fails funny
Best|Slime|Moments|satisfying slime asmr
Funniest|Football|Fails|football funny fails
Funniest|Dance|Fails|dance fails funny
Best|Hydraulic Press|Moments|hydraulic press crushing
Funniest|Fishing|Fails|fishing fails funny
Funniest|Scooter|Fails|scooter fails funny
Best|Marble Run|Builds|marble run satisfying
Funniest|Water Slide|Fails|water slide fails""".splitlines()


def _parse(line):
    adj, topic, noun, q = line.split("|")
    return dict(adj=adj, topic=topic, noun=noun, queries=[q, f"{topic} {noun} shorts"])


def pick(history):
    used = {t.lower() for t in history["topics"]}
    prompt = f"""You run a viral YouTube Shorts channel of fast "Ranking ..." videos made of short found clips
(fails, wins, weird/satisfying internet moments). Title format: "Ranking <ADJ> <TOPIC> <NOUN>"
e.g. "Ranking Funniest Tattoo Fails", "Ranking Best Exploding Basketball Moments", "Ranking Best 3-D Printed Items".
Suggest 8 NEW topics with lots of short clips available online and strong visual payoffs.
Do NOT repeat any of these already used: {sorted(used)[-60:]}.
Return JSON list of objects: {{"adj":"Funniest|Best|Craziest|Most Satisfying|Wildest","topic":"2-3 words","noun":"Fails|Moments|Items|Pranks|Tricks","queries":["3 youtube search queries that find short clips of this"]}}"""
    ideas = gemini.generate_json(prompt)
    if isinstance(ideas, list):
        random.shuffle(ideas)
        for i in ideas:
            try:
                key = f"{i['adj']} {i['topic']} {i['noun']}".lower()
                if key not in used and i["queries"]:
                    return dict(adj=i["adj"], topic=i["topic"], noun=i["noun"], queries=list(i["queries"])[:3])
            except Exception:  # noqa: BLE001
                continue
    pool = [_parse(l) for l in SEED if f"{l.split('|')[0]} {l.split('|')[1]} {l.split('|')[2]}".lower() not in used]
    return random.choice(pool or [_parse(l) for l in SEED])


def parse_manual(s):
    """--topic 'Funniest|Tattoo|Fails|tattoo fails funny'"""
    return _parse(s if s.count("|") == 3 else s + "|" + s.split("|")[1] + " " + s.split("|")[2])


def title_text(t):
    return f"Ranking {t['adj']} {t['topic']} {t['noun']}"
