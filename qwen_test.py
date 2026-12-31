"""One test: can a free AI, run on our own Modal card, write a Hindi story? Prints the story only. Makes no video, uploads nothing."""
import json, os, re, time
import modal
app = modal.App("qwen-test")
REPO, KIND = "ggml-org/Qwen4-35B-A3B-GGUF", "Q4_K_M"
LIMIT = 540                                   # seconds: the graphics card is stopped after this, so the test can never cost much
store = modal.Volume.from_name("qwen-test", create_if_missing=True)
loader = modal.Image.debian_slim(python_version="3.12").pip_install("huggingface_hub")
engine = modal.Image.from_registry("ghcr.io/ggml-org/llama.cpp:server-cuda", add_python="3.12").entrypoint([]).pip_install("requests")

@app.function(image=loader, volumes={"/m": store}, timeout=1500, cpu=2, retries=0)
def fetch():
    """Without the graphics card, because downloading is slow and the card is expensive."""
    from huggingface_hub import snapshot_download
    snapshot_download(REPO, allow_patterns=[f"Qwen4-35B-A3B-{KIND}-0*"], local_dir="/m")
    store.commit()
    return {f: round(os.path.getsize("/m/" + f) / 1e9, 1) for f in sorted(os.listdir("/m")) if f.endswith(".gguf")}

@app.function(image=engine, timeout=300, retries=0)
def knows():
    """Does this engine know this AI? Checked before the card is rented."""
    import glob, subprocess
    v = subprocess.run(["/app/llama-server", "--version"], capture_output=True, text=True)
    return any(b"qwen4" in open(f, "rb").read() for f in glob.glob("/app/*") if os.path.isfile(f)), (v.stdout + v.stderr)[-300:]

@app.function(image=engine, gpu="L40S", volumes={"/m": store}, timeout=LIMIT + 40, retries=0, max_containers=1, scaledown_window=2)
def write(prompt):
    import glob, subprocess, requests
    t0 = time.time(); log = open("/tmp/log", "w")
    model = sorted(glob.glob(f"/m/*{KIND}-0*.gguf"))[0]
    p = subprocess.Popen(["/app/llama-server", "-m", model, "-ngl", "999", "-c", "65536", "-np", "1", "--jinja", "--port", "8080"], stdout=log, stderr=log)
    def tail(): return open("/tmp/log", errors="ignore").read()[-2500:]
    while True:
        if p.poll() is not None or time.time() - t0 > 300: p.kill(); return {"error": "did not start", "log": tail()}
        try:
            if requests.get("http://127.0.0.1:8080/health", timeout=2).ok: break
        except Exception: pass
        time.sleep(1)
    ready, out, n, why, usage = time.time() - t0, [], 0, "", {}
    try:
        with requests.post("http://127.0.0.1:8080/v1/chat/completions", stream=True, timeout=120, json={
                "messages": [{"role": "user", "content": prompt}], "stream": True, "stream_options": {"include_usage": True}, "max_tokens": 34000,
                "temperature": 0.7, "top_p": 0.8, "top_k": 20, "presence_penalty": 0.3, "chat_template_kwargs": {"enable_thinking": False}}) as r:
            if not r.ok: why = r.text[:500]
            for line in r.iter_lines():
                if time.time() - t0 > LIMIT: why = "time limit"; break
                if not line.startswith(b"data: ") or line == b"data: [DONE]": continue
                d = json.loads(line[6:]); usage = d.get("usage") or usage
                for c in d.get("choices") or []:
                    if c["delta"].get("content"): out.append(c["delta"]["content"]); n += 1
                    why = c.get("finish_reason") or why
    except Exception as e: why = repr(e)[:300]
    p.kill()
    return {"text": "".join(out), "ready": round(ready), "total": round(time.time() - t0), "pieces": n, "why": why, "usage": usage, "log": "" if out else tail()}

class Done(BaseException): pass

def the_prompt():
    """Exactly the instructions the bot gives Gemini, for a story it already told, so the two can be compared."""
    import main, topics
    got = topics.wiki_check("Commodus"); print("SOURCE:", str(got)[:150])
    text = max((x for x in (got.values() if isinstance(got, dict) else got) if isinstance(x, str)), key=len)
    topics.choose = lambda *a, **k: {"wiki": "Commodus", "source": text, "mode": "evergreen"}
    kept = []
    def catch(p, *a, **k): kept.append(p); raise Done
    main.gemini = catch
    try: main.write_script([])
    except Done: pass
    return kept[0]

def show(r):
    import main
    print("RESULT:", {k: v for k, v in r.items() if k not in ("text", "log")}); print(r.get("log", ""))
    text = re.sub(r"<think>.*?</think>", "", r.get("text", ""), flags=re.S)
    try: s = main._loads(text)
    except Exception as e: print("BROKEN JSON", repr(e)[:200]); print(text[:9000]); print("....", text[-1500:]); return
    print("WORDS", main.word_count(s), "asked", main.WORDS, "SCENES", len(s["scenes"])); print("SETTING", s.get("setting")); print("HERO", s.get("hero")); print("TITLE", s.get("title"))
    for i, x in enumerate(s["scenes"], 1): print(f"{i} SAY {x.get('say')}\n     {x.get('place')} | {(x.get('images') or [''])[0]}")

if __name__ == "__main__":
    prompt = the_prompt(); print("PROMPT", len(prompt), "letters")
    if os.getenv("DRY"): raise SystemExit
    with modal.enable_output(), app.run():
        ok, version = knows.remote(); print("ENGINE", ok, version)
        if not ok: raise SystemExit("this engine does not know the AI yet: the card was not rented")
        t = time.time(); print("FILES", fetch.remote(), round(time.time() - t), "seconds")
        show(write.remote(prompt))
