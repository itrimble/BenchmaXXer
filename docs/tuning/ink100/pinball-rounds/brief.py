"""Step 1: a style-only brief from the reference picture (29 Nov night). python3 brief.py MODEL IMAGE OUT"""
import base64, json, sys, time, urllib.request
model, img, out = sys.argv[1:4]
url = "data:image/png;base64," + base64.b64encode(open(img, "rb").read()).decode()
q = ("Study this pinball playfield artwork only for its visual style. Write a style brief of at most 180 words covering: "
     "the colour palette (give hex values), lighting and glow, materials and surfaces (metal, translucent plastic and so on), "
     "the background, and the overall mood. Style only: do not mention the table's name or any text in the image, "
     "its characters or portraits, its specific features, its layout, missions, ranks or rules.")
body = {"model": model, "temperature": 0.3, "max_tokens": 2000, "reasoning_effort": "low",
        "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": q}]}]}
t = time.time()
r = json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:18150/v1/chat/completions",
      json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=900))
c = r["choices"][0]["message"]["content"].strip()
open(out, "w").write(c)
print(json.dumps({"model": model, "s": round(time.time() - t, 1), "usage": r["usage"]}))
print(c)
