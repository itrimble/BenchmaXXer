"""Writes the mock's dialogue/graph.json: the task's structure plus authored Wren Halloway lines."""
import json, sys
sys.path.insert(0, "../../../benchmarks/character-voice/evaluator")
import reference_dialogue as r
TEXT = {
 "start": ("Kestrel Junction, night desk. You'll be the inspector. Kettle's off, so make it quick.", None),
 "hub": ("Go on, inspector. Ask what you came to ask.", "Still here. Copy that. What else?"),
 "train": ("Freight 7 left platform 2 at 21:40. On time, sealed vans, nothing unusual on the sheet.", None),
 "lamp": ("North signal-box lamp went dark at 21:52. Nobody has walked up to check it. Not my job, not tonight.", None),
 "courier": ("Last passenger off the up line was a courier in a green coat, tin case under the arm. Didn't sign the book.",
             "The courier again. A green coat, a tin case. I told you what I saw, inspector, and no more."),
 "relief": ("Abel Strand should have taken this desk at 23:00. He hasn't. I don't know why, and I won't guess.", None),
 "pressed": ("I've given you times and numbers. If you want guesses, try the pub.", None),
 "logbook": ("Here. The night log. Every entry is mine and every entry is right. Bring it back.", None),
 "dismissed": ("We're done, inspector. Door's behind you. Mind the step.", None),
 "left": ("Copy that. Night, inspector.", None),
}
LABELS = {"show_badge": "Show your badge.", "demand": "Where's the parcel?", "leave": "That's all for now.",
 "ask_train": "What left tonight?", "ask_lamp": "Anything odd on the line?", "ask_courier": "Who came off the last train?",
 "ask_logbook": "May I see the night log?", "press": "You're holding something back.", "back": "Something else.",
 "ask_relief": "Shouldn't someone have relieved you?", "apologise": "Sorry. Long night.", "push_harder": "Stop stalling."}
g = json.loads(json.dumps(r.SKELETON))
for n in g["nodes"]:
    n["text"], n["return_text"] = TEXT[n["id"]]
    for c in n["choices"]:
        c["label"] = LABELS[c["id"]]
json.dump(g, open(sys.argv[1], "w"), indent=1)
print(r.validate(g), r.content_problems(g))
