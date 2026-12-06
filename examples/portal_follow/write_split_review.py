"""Create a lossless close-up of the two portal cuts and their reference, at each sampled time."""
import argparse
import base64
import io
import json
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFont


def create(root):
    meta=json.loads((root/"trajectory.json").read_text(encoding="utf-8"))
    report=json.loads((root/"split-silhouette.json").read_text(encoding="utf-8"))
    if not report["passed"]:
        raise ValueError("The split silhouette checks must pass before publishing the review")
    measurements={r["key"]:r for r in report["samples"]}
    ordered=sorted(meta["splitControls"],key=lambda s:s["t"])
    boxes=[]
    for s in ordered:
        with Image.open(root/s["images"]["referenceFull"]) as f, Image.open(root/s["images"]["referenceEmpty"]) as b:
            bounds=ImageChops.difference(f.convert("RGB"),b.convert("RGB")).getbbox()
            if not bounds: raise ValueError("Missing reference silhouette")
            boxes.append(bounds)
    # A single crop is essential: refitting each tile would hide a center shift.
    crop=(min(b[0] for b in boxes)-8,min(b[1] for b in boxes)-8,
          max(b[2] for b in boxes)+8,max(b[3] for b in boxes)+8)
    rows=[]
    poster_index=next(i for i,s in enumerate(ordered) if s["kind"]=="center" and s["shipSide"]=="B")
    names=("Entrance half","Exit half","Chase-camera image","Uncut reference")
    for idx,s in enumerate(ordered):
        tiles=[]
        for k in ("isolatedA","isolatedB","beauty","referenceFull"):
            with Image.open(root/s["images"][k]) as img:
                tiles.append(img.crop(crop).convert("RGB"))
        label=("Frame "+str(s["index"])) if s["kind"]=="frame" else "Sub-frame sample"
        if idx==poster_index:
            cw,ch=tiles[0].size
            tilew,tileh=2*cw,2*ch
            poster=Image.new("RGB",(4*(tilew+12)+12,tileh+68),"#172432")
            draw=ImageDraw.Draw(poster)
            try:
                font=ImageFont.truetype("segoeui.ttf",14)
                bold=ImageFont.truetype("segoeuib.ttf",16)
            except OSError:
                font=bold=ImageFont.load_default()
            draw.text((12,7),f"Ship center at the exit   |   {s['t']:.3f} s",font=bold,fill="#e8f1f6")
            for i,(name,tile) in enumerate(zip(names,tiles)):
                x=12+i*(tilew+12)
                poster.paste(tile.resize((tilew,tileh),Image.Resampling.NEAREST),(x,33))
                draw.text((x,37+tileh),name,font=font,fill="#e8f1f6")
            poster.save(root/"split-hull-parts.png")
        imgs=[]
        for tile in tiles:
            buf=io.BytesIO()
            tile.save(buf,format="PNG")
            imgs.append(base64.b64encode(buf.getvalue()).decode("ascii"))
        rows.append(dict(label=label,t=s["t"],side=s["shipSide"],images=imgs,
                         iou=measurements[s["key"]]["beauty"]["iou"]))
    template=Path(__file__).with_name("split-review-template.html").read_text(encoding="utf-8")
    (root/"split-review.html").write_text(template.replace("/*SAMPLES*/null",json.dumps(rows))
        .replace("/*CENTER*/0",str(poster_index)),encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("capture",type=Path)
    create(p.parse_args().capture)
