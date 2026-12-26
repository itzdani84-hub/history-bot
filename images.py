import io, modal
app = modal.App("reel-images")
image = (modal.Image.debian_slim(python_version="3.12")
    .pip_install("torch", "torchvision", "diffusers>=0.37", "transformers", "accelerate", "sentencepiece", "protobuf", "pillow", "ftfy", "imageio", "imageio-ffmpeg", "numpy")
    .env({"HF_HOME": "/cache"}))
cache = modal.Volume.from_name("reel-models", create_if_missing=True)

@app.cls(image=image, gpu="L40S", volumes={"/cache": cache}, max_containers=1, timeout=1200, scaledown_window=60)
class Flux:
    @modal.enter()
    def load(self):
        import torch
        from diffusers import Flux2KleinPipeline
        self.pipe = Flux2KleinPipeline.from_pretrained("black-forest-labs/FLUX.2-klein-4B", torch_dtype=torch.bfloat16).to("cuda")
        try:
            from transformers import pipeline
            self.depth = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device=0)
        except Exception as e: self.depth = None; print("depth model not loaded:", repr(e)[:300])

    def near_far(self, img):
        """A small grey picture: white is near, black is far. None if it cannot be made (the picture is then shown flat)."""
        try:
            from PIL import ImageFilter, ImageOps
            d = ImageOps.autocontrast(self.depth(img)["depth"].convert("L"), cutoff=1).resize((img.width // 4, img.height // 4))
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
        img = self.pipe(prompt=prompt, width=size[0], height=size[1], num_inference_steps=4, guidance_scale=1.0, **extra).images[0]
        out = io.BytesIO(); img.save(out, "JPEG", quality=90)
        return (out.getvalue(), self.near_far(img)) if depth else out.getvalue()


CLIP_SECONDS = 4
# Several kinds of GPU are allowed, so the clips wait less for a free one.
@app.cls(image=image, gpu=["H100", "A100-80GB", "L40S"], volumes={"/cache": cache}, max_containers=1, timeout=1200, scaledown_window=20)
class Motion:
    """Turns a still picture into a short moving shot that starts from exactly that picture."""
    @modal.enter()
    def load(self):
        import torch
        from diffusers import AutoencoderKLWan, WanImageToVideoPipeline
        name = "Wan-AI/Wan2.2-TI2V-5B-Diffusers"
        vae = AutoencoderKLWan.from_pretrained(name, subfolder="vae", torch_dtype=torch.float32)
        self.pipe = WanImageToVideoPipeline.from_pretrained(name, vae=vae, torch_dtype=torch.bfloat16).to("cuda")

    @modal.method()
    def make(self, picture: bytes, prompt: str) -> bytes:
        import os, tempfile, time
        from PIL import Image, ImageOps
        from diffusers.utils import export_to_video
        t = time.time()
        img = ImageOps.fit(Image.open(io.BytesIO(picture)).convert("RGB"), (1280, 704), Image.LANCZOS)
        frames = self.pipe(image=img, prompt=prompt, height=704, width=1280, num_frames=CLIP_SECONDS * 24 + 1, num_inference_steps=30, guidance_scale=5.0,
                           negative_prompt="static, blurry, low quality, deformed, extra fingers, distorted face, morphing, text, subtitles, watermark, fast cuts, cartoon").frames[0]
        path = os.path.join(tempfile.mkdtemp(), "clip.mp4")
        export_to_video(frames, path, fps=24, quality=9)
        print(f"clip made in {time.time() - t:.0f}s")
        return open(path, "rb").read()
