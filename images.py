import io, modal
app = modal.App("reel-images")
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

    @modal.method()
    def make(self, prompt: str, ref: bytes = None, size: tuple = (1920, 1088), depth: bool = False):
        """ref: a portrait of the main person. When given, the picture shows that same face.
        Returns the picture, or (picture, depth map) when depth is asked for."""
        extra = {}
        if ref:
            from PIL import Image
            extra["image"] = Image.open(io.BytesIO(ref)).convert("RGB")
            prompt = "A new scene with a new camera angle. The main person is the same person as in the reference image (same face, hair and clothes). " + prompt
        with self.drawing: img = self.pipe(prompt=prompt, width=size[0], height=size[1], num_inference_steps=4, guidance_scale=1.0, **extra).images[0]
        out = io.BytesIO(); img.save(out, "JPEG", quality=90)
        return (out.getvalue(), self.near_far(img)) if depth else out.getvalue()
