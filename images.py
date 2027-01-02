import io, modal
app = modal.App("reel-images")
FASTER = True            # prepares the picture AI for this card at the start, then every picture is quicker. False = the plain way
image = (modal.Image.debian_slim(python_version="3.12")
    .pip_install("torch", "torchvision", "diffusers>=0.37", "transformers", "accelerate", "sentencepiece", "protobuf", "pillow", "ftfy", "imageio", "imageio-ffmpeg", "numpy")
    .env({"HF_HOME": "/cache"}))
cache = modal.Volume.from_name("reel-models", create_if_missing=True)

@app.cls(image=image, gpu="L40S", volumes={"/cache": cache}, max_containers=1, timeout=1200, scaledown_window=60)
@modal.concurrent(max_inputs=3)          # one picture is drawn while the one before it is saved and sent, so the graphics card never waits
class Flux:
    @modal.enter()
    def load(self):
        import threading, torch
        self.drawing, self.measuring = threading.Lock(), threading.Lock()      # each model still works on one picture at a time
        from diffusers import Flux2KleinPipeline
        self.pipe = Flux2KleinPipeline.from_pretrained("black-forest-labs/FLUX.2-klein-4B", torch_dtype=torch.bfloat16).to("cuda")
        self.faster, self.note = False, "plain"
        if FASTER:
            try: self.pipe.transformer.compile_repeated_blocks(fullgraph=True, dynamic=False); self.faster, self.note = True, "faster"
            except Exception as e: self.note = "plain, could not prepare: " + repr(e)[:200]
        self.depth = None                    # loaded only if GitHub cannot measure the depth itself (depth.py)

    def near_far(self, img):
        """A small grey picture: white is near, black is far. None if it cannot be made (the picture is then shown flat)."""
        try:
            from PIL import ImageFilter, ImageOps
            with self.measuring:
                if self.depth is None:
                    from transformers import pipeline
                    self.depth = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device=0)
                grey = self.depth(img)["depth"]
            d = ImageOps.autocontrast(grey.convert("L"), cutoff=1).resize((img.width // 4, img.height // 4))
            out = io.BytesIO(); d.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(2)).save(out, "JPEG", quality=85)
            return out.getvalue()
        except Exception as e: print("no depth:", repr(e)[:200]); return None

    def draw(self, **how):
        """One picture. If the faster way ever fails, this and all later pictures are drawn the plain way."""
        try: return self.pipe(**how).images[0]
        except Exception as e:
            if not self.faster: raise
            self.faster, self.note = False, "plain, the faster way failed: " + repr(e)[:300]
            print(self.note)
            for m in self.pipe.transformer.modules(): m._compiled_call_impl = None        # forget the prepared version
        import torch
        torch.cuda.empty_cache()                 # outside the except, so the failed picture's memory is free again
        return self.pipe(**how).images[0]

    @modal.method()
    def how(self):
        """For the log: faster or plain."""
        return self.note

    @modal.method()
    def make(self, prompt: str, ref: bytes = None, size: tuple = (1920, 1088), depth: bool = False, other_age: bool = False):
        """ref: a portrait of the main person. When given, the picture shows that same face.
        Returns the picture, or (picture, depth map) when depth is asked for."""
        extra = {}
        if ref:
            from PIL import Image
            extra["image"] = Image.open(io.BytesIO(ref)).convert("RGB")
            prompt = ("The same person as in the reference image at a different age: same eyes, nose, face shape and skin, but the age, hair and clothes described here. " if other_age else
                      "A new scene with a new camera angle. The main person is the same person as in the reference image (same face, same age, same hair and beard colour, same clothes). ") + prompt
        with self.drawing: img = self.draw(prompt=prompt, width=size[0], height=size[1], num_inference_steps=4, guidance_scale=1.0, **extra)
        out = io.BytesIO(); img.save(out, "JPEG", quality=90)
        return (out.getvalue(), self.near_far(img)) if depth else out.getvalue()
