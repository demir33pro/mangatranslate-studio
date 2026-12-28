import io, os, re, zipfile, uuid
from typing import List
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageDraw, ImageFont
import numpy as np
import cv2
from openai import OpenAI

APP_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(APP_DIR)
STATIC_DIR = os.path.join(BASE_DIR, "static")

app = FastAPI(title="MangaTranslate Studio")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

MAX_FILES = 10
MAX_BYTES = 12 * 1024 * 1024
ALLOWED = {"image/png", "image/jpeg", "image/webp"}

@app.get("/", response_class=HTMLResponse)
def home():
    with open(os.path.join(STATIC_DIR, "index.html"), encoding="utf-8") as f:
        return f.read()

def get_font(size: int):
    candidates = [
        os.getenv("FONT_PATH", ""),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return ImageFont.truetype(path, max(10, size))
    return ImageFont.load_default()

def wrap_text(draw, text, font, max_width):
    words = str(text).replace("\n", " ").split()
    lines, current = [], ""
    for word in words:
        trial = word if not current else current + " " + word
        if draw.textbbox((0, 0), trial, font=font)[2] <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]

def translate_texts(texts: List[str]) -> List[str]:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise HTTPException(503, "Sunucu OPENAI_API_KEY ayarlanmamış. Render Environment bölümüne API anahtarını ekleyin.")
    client = OpenAI(api_key=api_key)
    numbered = "\n".join(f"{i+1}. {t}" for i, t in enumerate(texts))
    prompt = (
        "Aşağıdaki çizgi roman/webtoon metinlerini doğal, kısa ve bağlama uygun Türkçeye çevir. "
        "Numaralandırmayı ve sırayı koru. Açıklama ekleme. Her çeviriyi ayrı satırda ver.\n\n" + numbered
    )
    try:
        response = client.chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            temperature=0.2,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.choices[0].message.content or ""
        out = []
        for line in raw.splitlines():
            line = re.sub(r"^\s*\d+[\.\):\-]\s*", "", line).strip()
            if line:
                out.append(line)
        if len(out) != len(texts):
            # Safer fallback: one request per string, avoiding shifted translations.
            out = []
            for t in texts:
                r = client.chat.completions.create(
                    model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                    temperature=0.2,
                    messages=[{"role": "user", "content": "Bunu doğal ve kısa Türkçeye çevir. Yalnızca çeviriyi yaz:\n" + t}],
                )
                out.append((r.choices[0].message.content or t).strip())
        return out
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"Çeviri servisi hata verdi: {str(e)[:220]}")

def detect_text(image: Image.Image):
    # Tesseract is used for this starter release. Install language packs in Dockerfile.
    import pytesseract
    arr = cv2.cvtColor(np.array(image.convert("RGB")), cv2.COLOR_RGB2BGR)
    data = pytesseract.image_to_data(
        arr, lang=os.getenv("OCR_LANG", "eng+jpn+kor+chi_sim"),
        config="--psm 11", output_type=pytesseract.Output.DICT
    )
    grouped = {}
    for i, word in enumerate(data["text"]):
        word = (word or "").strip()
        try:
            conf = float(data["conf"][i])
        except Exception:
            conf = -1
        if not word or conf < 25:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        if key not in grouped:
            grouped[key] = {"text": word, "box": [x, y, x+w, y+h]}
        else:
            grouped[key]["text"] += " " + word
            b = grouped[key]["box"]
            grouped[key]["box"] = [min(b[0],x), min(b[1],y), max(b[2],x+w), max(b[3],y+h)]
    return [v for v in grouped.values() if len(v["text"]) > 1]

def render_translation(image: Image.Image, regions, translations):
    rgb = np.array(image.convert("RGB"))
    h, w = rgb.shape[:2]
    mask = np.zeros((h, w), dtype=np.uint8)
    for region in regions:
        x1,y1,x2,y2 = region["box"]
        # Expand the OCR bounds a little to cover the original glyphs.
        pad = max(3, int((y2-y1)*0.22))
        cv2.rectangle(mask, (max(0,x1-pad),max(0,y1-pad)), (min(w-1,x2+pad),min(h-1,y2+pad)), 255, -1)
    # Inpainting works best on flat/light bubble backgrounds; complex art may need manual cleanup.
    cleaned = cv2.inpaint(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), mask, 5, cv2.INPAINT_TELEA)
    result = Image.fromarray(cv2.cvtColor(cleaned, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(result)
    for region, translated in zip(regions, translations):
        x1,y1,x2,y2 = region["box"]
        bw, bh = max(24,x2-x1), max(20,y2-y1)
        max_size = max(11, min(34, int(bh*0.85)))
        chosen = None
        lines = []
        for size in range(max_size, 8, -1):
            font = get_font(size)
            lines = wrap_text(draw, translated, font, max(20, int(bw*1.18)))
            line_h = int(size*1.25)
            if len(lines)*line_h <= max(bh*1.8, size*2):
                chosen = font
                break
        if chosen is None:
            chosen = get_font(10)
            lines = wrap_text(draw, translated, chosen, max(20,bw))
        line_h = int(getattr(chosen, "size", 12)*1.25)
        total_h = len(lines)*line_h
        yy = max(0, int((y1+y2-total_h)/2))
        for line in lines:
            box = draw.textbbox((0,0), line, font=chosen, stroke_width=0)
            tw = box[2]-box[0]
            xx = max(0, int((x1+x2-tw)/2))
            draw.text((xx, yy), line, font=chosen, fill=(20,20,20), align="center")
            yy += line_h
    return result

@app.post("/api/translate")
async def translate(files: List[UploadFile] = File(...)):
    if not files or len(files) > MAX_FILES:
        raise HTTPException(400, f"1 ile {MAX_FILES} arasında görsel seçmelisiniz.")
    results = []
    for uploaded in files:
        if uploaded.content_type not in ALLOWED:
            raise HTTPException(415, f"Desteklenmeyen dosya türü: {uploaded.filename}")
        raw = await uploaded.read()
        if len(raw) > MAX_BYTES:
            raise HTTPException(413, f"{uploaded.filename} 12 MB sınırını aşıyor.")
        try:
            image = Image.open(io.BytesIO(raw)).convert("RGB")
            if image.width > 5000 or image.height > 12000:
                raise HTTPException(413, "Görsel boyutu çok büyük (en fazla 5000×12000).")
            regions = detect_text(image)
            if not regions:
                results.append({"filename": uploaded.filename, "warning": "Metin bulunamadı.", "image": None})
                continue
            translations = translate_texts([r["text"] for r in regions])
            rendered = render_translation(image, regions, translations)
            buf = io.BytesIO()
            rendered.save(buf, format="PNG")
            results.append({
                "filename": uploaded.filename,
                "image": "data:image/png;base64," + __import__("base64").b64encode(buf.getvalue()).decode(),
                "regions": len(regions),
                "warning": None
            })
        except HTTPException:
            raise
        except Exception as e:
            results.append({"filename": uploaded.filename, "warning": f"İşlenemedi: {str(e)[:160]}", "image": None})
    return {"results": results}

@app.post("/api/download-zip")
async def download_zip(payload: dict):
    items = payload.get("items", [])
    if not items or len(items) > MAX_FILES:
        raise HTTPException(400, "ZIP için 1-10 sonuç gerekli.")
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, "w", zipfile.ZIP_DEFLATED) as z:
        for i, item in enumerate(items):
            data_url = item.get("image", "")
            if not data_url.startswith("data:image/png;base64,"):
                continue
            import base64
            data = base64.b64decode(data_url.split(",",1)[1])
            name = re.sub(r"[^a-zA-Z0-9._-]", "_", item.get("filename", f"page_{i+1}.png"))
            z.writestr(f"{i+1:02d}_{os.path.splitext(name)[0]}.png", data)
    memory.seek(0)
    return StreamingResponse(memory, media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="translated-webtoon.zip"'})
